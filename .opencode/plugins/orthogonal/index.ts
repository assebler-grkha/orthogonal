import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process"
import { createInterface } from "node:readline"
import { Plugin } from "@opencode/plugin"
import { ACTION_TIMEOUT_MS, buildActionPrompt, buildPrompt, errorMessage, isRecord, latestAssistantReply, selectedModel } from "./helpers.ts"
type RpcId = string | number
type RpcMessage = {
  jsonrpc?: string
  id?: RpcId | null
  method?: string
  params?: unknown
  result?: unknown
  error?: { code?: number; message?: string }
}
type PendingRequest = { resolve: (value: unknown) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout> }
const CONFIRM_SCRIPT =
  "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class Native { [DllImport(\"user32.dll\", CharSet=CharSet.Unicode)] public static extern int MessageBoxW(IntPtr h, string t, string c, uint f); }'; " +
  "$r=[Native]::MessageBoxW([IntPtr]::Zero, $env:ORTHOGONAL_CONFIRM_TEXT, $env:ORTHOGONAL_CONFIRM_TITLE, (0x00040000 -bor 0x00010000 -bor 0x00000004 -bor 0x00000030 -bor 0x00000100)); " +
  "if ($r -eq 6) { exit 0 } else { exit 1 }"
function askConfirmation(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    const child = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", CONFIRM_SCRIPT],
      {
        env: { ...process.env, ORTHOGONAL_CONFIRM_TITLE: "Orthogonal", ORTHOGONAL_CONFIRM_TEXT: message },
        windowsHide: true,
        stdio: "ignore",
      },
    )
    child.on("error", (error) => {
      console.error(`[orthogonal] confirmation dialog failed: ${errorMessage(error)}`)
      resolve(false)
    })
    child.on("exit", (code) => resolve(code === 0))
  })
}
export default Plugin.define({
  id: "orthogonal",
  async setup(ctx) {
    let child: ChildProcessWithoutNullStreams | null = null
    let stopping = false
    let readyPromise: Promise<void> | null = null
    let resolveReady: (() => void) | null = null
    let seq = 0
    let activeSessionID: string | null = null
    const eventAbort = new AbortController()
    const pending = new Map<number, PendingRequest>()
    const write = (message: RpcMessage) => {
      if (!child || child.exitCode !== null || !child.stdin.writable) {
        throw new Error("Sidecar Orthogonal не запущен")
      }
      child.stdin.write(`${JSON.stringify(message)}\n`)
    }
    const request = async (method: string, params: unknown, timeoutMs = 30000): Promise<unknown> => {
      const proc = ensureSidecar()
      const ready = readyPromise
      if (ready) {
        let readyTimer: ReturnType<typeof setTimeout> | undefined
        try {
          await Promise.race([
            ready,
            new Promise<never>((_, reject) => {
              readyTimer = setTimeout(() => reject(new Error("Sidecar Orthogonal не ответил ready")), 15000)
            }),
          ])
        } finally {
          if (readyTimer) clearTimeout(readyTimer)
        }
      }
      if (proc.exitCode !== null) throw new Error("Sidecar Orthogonal завершился")
      const id = ++seq
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          pending.delete(id)
          reject(new Error(`Таймаут запроса ${method}`))
        }, timeoutMs)
        pending.set(id, { resolve, reject, timer })
        try {
          write({ jsonrpc: "2.0", id, method, params })
        } catch (error) {
          clearTimeout(timer)
          pending.delete(id)
          reject(error instanceof Error ? error : new Error(String(error)))
        }
      })
    }
    const discardActionSession = async (sessionID: string) => {
      try {
        await ctx.session.remove({ sessionID })
        return
      } catch (error) {
        console.warn(`[orthogonal] action session remove failed: ${errorMessage(error)}`)
      }
      try {
        await ctx.session.update({ sessionID, archived: true })
      } catch (error) {
        console.warn(`[orthogonal] action session archive failed: ${errorMessage(error)}`)
      }
    }
    const runAction = async (text: string, history: unknown): Promise<string> => {
      const directory = ctx.location.project?.canonical ?? ctx.location.project?.directory ?? ctx.location.directory
      const session = await ctx.session.create({
        title: `Орто: ${text.slice(0, 80)}`,
        location: { directory },
        model: selectedModel(ctx.options),
        metadata: { orthogonal: true },
      })
      try {
        await ctx.session.prompt({ sessionID: session.id, text: buildActionPrompt(text, history), delivery: "queue" })
        let timedOut = false
        let timer: ReturnType<typeof setTimeout> | undefined
        try {
          await Promise.race([
            ctx.session.wait({ sessionID: session.id }),
            new Promise<never>((_, reject) => {
              timer = setTimeout(() => {
                timedOut = true
                reject(new Error("Действие в OpenCode не завершилось вовремя"))
              }, ACTION_TIMEOUT_MS)
            }),
          ])
        } catch (error) {
          if (timedOut) {
            await ctx.session.interrupt({ sessionID: session.id }).catch((interruptError) => {
              console.error(`[orthogonal] action interrupt failed: ${errorMessage(interruptError)}`)
            })
          }
          throw error
        } finally {
          if (timer) clearTimeout(timer)
        }
        const reply = latestAssistantReply(await ctx.session.context({ sessionID: session.id }))
        if (!reply) throw new Error("OpenCode не вернул текст ответа")
        return reply
      } finally {
        await discardActionSession(session.id)
      }
    }
    const handleRequest = async (method: string, params: unknown): Promise<unknown> => {
      const text = isRecord(params) && typeof params.text === "string" ? params.text : ""
      if (method === "opencode.fast_answer") {
        const result = await ctx.experimental.generate.text({
          prompt: buildPrompt(text, isRecord(params) ? params.history : []),
          model: selectedModel(ctx.options),
        })
        const reply = typeof result.text === "string" ? result.text.trim() : ""
        if (!reply) throw new Error("Модель вернула пустой ответ")
        return { text: reply }
      }
      if (method === "opencode.action") {
        return { text: await runAction(text, isRecord(params) ? params.history : []) }
      }
      if (method === "ui.confirm") {
        const tool = isRecord(params) && typeof params.tool === "string" ? params.tool : "tool"
        const risk = isRecord(params) && typeof params.risk === "string" ? params.risk : ""
        const summary = text || tool
        const argsText =
          isRecord(params) && params.args !== undefined ? JSON.stringify(params.args).slice(0, 400) : ""
        const message = [
          summary,
          "",
          `Инструмент: ${tool}`,
          argsText ? `Аргументы: ${argsText}` : "",
          `Риск: ${risk || "не указан"}`,
          "",
          "Подтвердить действие?",
        ]
          .filter((line, index, lines) => line !== "" || (index > 0 && lines[index - 1] !== ""))
          .join("\n")
        return { approved: await askConfirmation(message) }
      }
      throw new Error(`Неизвестный метод ${method}`)
    }
    const handleLine = (line: string) => {
      if (!line.trim()) return
      let message: RpcMessage
      try {
        message = JSON.parse(line) as RpcMessage
      } catch {
        console.error("[orthogonal] invalid JSON from sidecar")
        return
      }
      if (message.method && message.id !== undefined && message.id !== null) {
        void handleRequest(message.method, message.params)
          .then((result) => write({ jsonrpc: "2.0", id: message.id, result }))
          .catch((error) =>
            write({
              jsonrpc: "2.0",
              id: message.id,
              error: { code: -32603, message: errorMessage(error) },
            }),
          )
        return
      }
      if (message.id !== undefined && message.id !== null && !message.method) {
        const id = Number(message.id)
        const item = pending.get(id)
        if (!item) return
        pending.delete(id)
        clearTimeout(item.timer)
        if (message.error) item.reject(new Error(message.error.message ?? "Ошибка JSON-RPC"))
        else item.resolve(message.result)
        return
      }
      if (message.method === "ready") {
        resolveReady?.()
        resolveReady = null
        readyPromise = null
      }
    }
    const ensureSidecar = (): ChildProcessWithoutNullStreams => {
      if (child && child.exitCode === null) return child
      const root =
        process.env.ORTHOGONAL_ROOT ??
        ctx.location.project?.canonical ??
        ctx.location.project?.directory ??
        ctx.location.directory
      // pythonw prevents a console window from flashing when the sidecar starts on Windows.
      const python = process.env.ORTHOGONAL_PYTHON ?? (process.platform === "win32" ? "pythonw" : "python")
      const proc = spawn(python, ["-m", "orthogonal", "serve"], {
        cwd: root,
        env: { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
        stdio: ["pipe", "pipe", "pipe"],
        windowsHide: true,
      }) as ChildProcessWithoutNullStreams
      child = proc
      stopping = false
      readyPromise = new Promise<void>((resolve) => {
        resolveReady = resolve
      })
      createInterface({ input: proc.stdout }).on("line", handleLine)
      proc.stderr.on("data", (chunk: Buffer) => {
        const text = chunk.toString("utf8").trimEnd()
        if (text) console.error(`[orthogonal] ${text}`)
      })
      proc.on("error", (error) => {
        console.error(`[orthogonal] sidecar error: ${errorMessage(error)}`)
      })
      proc.on("exit", (code, signal) => {
        if (child === proc) child = null
        readyPromise = null
        resolveReady = null
        for (const [id, item] of pending) {
          clearTimeout(item.timer)
          item.reject(new Error(`Sidecar Orthogonal завершился (${code ?? signal ?? "?"})`))
          pending.delete(id)
        }
        if (!stopping) console.error(`[orthogonal] sidecar exited (${code ?? signal ?? "?"})`)
      })
      return proc
    }
    // Start eagerly so the global hotkey works before the first slash command.
    ensureSidecar()
    void (async () => {
      try {
        for await (const event of ctx.event.subscribe({ types: ["session.viewed"], signal: eventAbort.signal })) {
          if (event.type !== "session.viewed") continue
          if (isRecord(event.data) && typeof event.data.sessionID === "string") {
            activeSessionID = event.data.sessionID
          }
        }
      } catch (error) {
        if (!eventAbort.signal.aborted) {
          console.error(`[orthogonal] event subscription failed: ${errorMessage(error)}`)
        }
      }
    })()
    const registration = await ctx.command.transform((editor) => {
      editor.add({
        name: "orto",
        description: "Спросить голосового ассистента Orthogonal",
        execute: async ({ sessionID, prompt }) => {
          activeSessionID = sessionID
          const text = String(prompt?.text ?? "").trim()
          if (!text) throw new Error("Используйте /orto <вопрос>")
          const started = await request("ask", { text, mode: "auto" }, 15000)
          if (!isRecord(started) || started.ok !== true) {
            const error = isRecord(started) && typeof started.error === "string" ? started.error : "не удалось начать запрос"
            throw new Error(error)
          }
        },
      })
      editor.add({
        name: "orto-voice",
        description: "Голосовой вопрос ассистенту Orthogonal (хоткей завершает запись)",
        execute: async ({ sessionID }) => {
          activeSessionID = sessionID
          const started = await request("start_listening", {}, 15000)
          if (!isRecord(started) || started.ok !== true) {
            const error = isRecord(started) && typeof started.error === "string" ? started.error : "не удалось начать запись"
            throw new Error(error)
          }
        },
      })
    })
    return async () => {
      eventAbort.abort()
      await registration.dispose().catch((error) => {
        console.error(`[orthogonal] command dispose failed: ${errorMessage(error)}`)
      })
      stopping = true
      const proc = child
      if (!proc) return
      try {
        await request("shutdown", {}, 1000)
      } catch (error) {
        console.error(`[orthogonal] shutdown request failed: ${errorMessage(error)}`)
      }
      await new Promise<void>((resolve) => {
        if (proc.exitCode !== null) {
          resolve()
          return
        }
        const timer = setTimeout(() => {
          try {
            proc.kill()
          } catch (error) {
            console.error(`[orthogonal] kill failed: ${errorMessage(error)}`)
          }
          resolve()
        }, 1000)
        proc.once("exit", () => {
          clearTimeout(timer)
          resolve()
        })
      })
      child = null
    }
  },
})
