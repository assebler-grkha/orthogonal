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
type AssistantState = { phase?: string; turn_id?: number; reply_text?: string; partial?: string; error?: string }
type PendingRequest = { resolve: (value: unknown) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout> }
export default Plugin.define({
  id: "orthogonal",
  async setup(ctx) {
    let child: ChildProcessWithoutNullStreams | null = null
    let stopping = false
    let readyPromise: Promise<void> | null = null
    let resolveReady: (() => void) | null = null
    let seq = 0
    let activeSessionID: string | null = null
    let lastPostedTurn = 0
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
    const runAction = async (text: string, history: unknown): Promise<string> => {
      const directory = ctx.location.project?.canonical ?? ctx.location.project?.directory ?? ctx.location.directory
      const session = await ctx.session.create({
        title: `Орто: ${text.slice(0, 80)}`,
        location: { directory },
        model: selectedModel(ctx.options),
        metadata: { orthogonal: true },
      })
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
        if (!activeSessionID) {
          console.warn("[orthogonal] ui.confirm without an active session")
          return { approved: false }
        }
        const tool = isRecord(params) && typeof params.tool === "string" ? params.tool : "tool"
        const risk = isRecord(params) && typeof params.risk === "string" ? params.risk : ""
        const summary = text || tool
        try {
          await ctx.permission.assert({
            sessionID: activeSessionID,
            action: "orthogonal",
            resources: [`${tool}: ${summary}`],
            metadata: { tool, args: isRecord(params) ? params.args : {}, risk },
          })
          return { approved: true }
        } catch (error) {
          console.warn(`[orthogonal] confirmation rejected: ${errorMessage(error)}`)
          return { approved: false }
        }
      }
      throw new Error(`Неизвестный метод ${method}`)
    }
    const postToSession = async (sessionID: string, text: string) => {
      try {
        await ctx.session.synthetic({ sessionID, text, delivery: "queue" })
      } catch (error) {
        console.error(`[orthogonal] session message failed: ${errorMessage(error)}`)
      }
    }
    const handleState = (raw: unknown) => {
      if (!isRecord(raw)) return
      const state = raw as AssistantState
      const turn = typeof state.turn_id === "number" ? state.turn_id : 0
      if (turn <= lastPostedTurn) return
      if (state.phase !== "idle" && state.phase !== "error") return
      const reply =
        (typeof state.reply_text === "string" && state.reply_text.trim()) ||
        (typeof state.error === "string" && state.error.trim()) ||
        ""
      if (!reply) return
      lastPostedTurn = turn
      if (activeSessionID) void postToSession(activeSessionID, `Орто: ${reply}`)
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
        return
      }
      if (message.method === "state.changed") handleState(message.params)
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
    const waitForTurn = async (turn: number, timeoutMs: number): Promise<AssistantState> => {
      const deadline = Date.now() + timeoutMs
      while (Date.now() < deadline) {
        const state = (await request("get_state", {}, 5000)) as AssistantState
        if (state.turn_id === turn) {
          if (state.phase === "idle" || state.phase === "error") return state
          if (typeof state.reply_text === "string" && state.reply_text.trim()) return state
        }
        await new Promise((resolve) => setTimeout(resolve, 100))
      }
      throw new Error("Таймаут ожидания ответа ассистента")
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
          if (!text) {
            await postToSession(sessionID, "Орто: используйте /orto <вопрос>")
            return
          }
          try {
            const started = await request("ask", { text, mode: "auto" }, 15000)
            if (!isRecord(started) || started.ok !== true) {
              const error = isRecord(started) && typeof started.error === "string" ? started.error : "не удалось начать запрос"
              await postToSession(sessionID, `Орто: ${error}`)
              return
            }
            const turn = typeof started.turn === "number" ? started.turn : 0
            const state = await waitForTurn(turn, 180000)
            const reply = state.reply_text || state.partial || state.error || ""
            if (reply && turn > lastPostedTurn) {
              lastPostedTurn = turn
              await postToSession(sessionID, `Орто: ${reply}`)
            }
          } catch (error) {
            await postToSession(sessionID, `Орто: ошибка — ${errorMessage(error)}`)
          }
        },
      })
      editor.add({
        name: "orto-voice",
        description: "Голосовой вопрос ассистенту Orthogonal (хоткей завершает запись)",
        execute: async ({ sessionID }) => {
          activeSessionID = sessionID
          try {
            const before = (await request("get_state", {}, 5000)) as AssistantState
            const baseTurn = typeof before.turn_id === "number" ? before.turn_id : 0
            const started = await request("start_listening", {}, 15000)
            if (!isRecord(started) || started.ok !== true) {
              const error = isRecord(started) && typeof started.error === "string" ? started.error : "не удалось начать запись"
              await postToSession(sessionID, `Орто: ${error}`)
              return
            }
            await postToSession(sessionID, "Орто: слушаю... нажмите хоткей Orthogonal, чтобы завершить.")
            const deadline = Date.now() + 180000
            while (Date.now() < deadline) {
              const state = (await request("get_state", {}, 5000)) as AssistantState
              const phase = typeof state.phase === "string" ? state.phase : ""
              if (phase === "idle" || phase === "error") {
                const reply =
                  (typeof state.reply_text === "string" && state.reply_text.trim()) ||
                  (typeof state.error === "string" && state.error.trim()) ||
                  ""
                const turn = typeof state.turn_id === "number" ? state.turn_id : 0
                if (reply) {
                  if (turn > lastPostedTurn) {
                    lastPostedTurn = turn
                    await postToSession(sessionID, `Орто: ${reply}`)
                  }
                } else if (turn <= baseTurn) {
                  await postToSession(sessionID, "Орто: речь не распознана.")
                }
                return
              }
              await new Promise((resolve) => setTimeout(resolve, 150))
            }
            await request("cancel", {}, 5000)
            await postToSession(sessionID, "Орто: время ожидания голоса истекло.")
          } catch (error) {
            await postToSession(sessionID, `Орто: ошибка — ${errorMessage(error)}`)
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
