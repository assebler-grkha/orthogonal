export type ModelRef = { providerID: string; id: string; variant?: string }
// OpenCode Go DeepSeek V4.1 Flash has no "none" variant; low is the minimum reasoning effort.
const DEFAULT_MODEL: ModelRef = { providerID: "opencode-go", id: "deepseek-v4.1-flash", variant: "low" }
export const ACTION_TIMEOUT_MS = 540_000
export function selectedModel(options: Record<string, unknown>): ModelRef {
  const raw = typeof options.model === "string" ? options.model : process.env.ORTHOGONAL_MODEL
  const value = raw?.trim()
  if (!value) return DEFAULT_MODEL
  const [ref, variant] = value.split("#", 2)
  const slash = ref.indexOf("/")
  if (slash <= 0) return DEFAULT_MODEL
  return {
    providerID: ref.slice(0, slash),
    id: ref.slice(slash + 1),
    ...(variant ? { variant } : {}),
  }
}
export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
function historyLines(history: unknown): string[] {
  const lines: string[] = []
  if (!Array.isArray(history)) return lines
  for (const item of history) {
    if (isRecord(item) && typeof item.text === "string") {
      lines.push(`${item.role === "assistant" ? "Орто" : "Пользователь"}: ${item.text}`)
    }
  }
  return lines
}
export function buildPrompt(text: string, history: unknown): string {
  const lines = historyLines(history)
  return [
    "Ты — голосовой ассистент «Орто» в OpenCode. Ответь кратко: 1–3 предложения, по-русски, без markdown и списков.",
    ...(lines.length > 0 ? ["История диалога:", ...lines] : []),
    `Вопрос: ${text}`,
  ].join("\n")
}
export function buildActionPrompt(text: string, history: unknown): string {
  const lines = historyLines(history)
  return [
    "Ты — исполнитель действий голосового ассистента «Орто» в OpenCode.",
    "Выполни просьбу пользователя с помощью доступных инструментов и MCP.",
    "В конце ответь кратко по-русски, 1–3 предложениями, без markdown и списков: что сделано или что не удалось.",
    ...(lines.length > 0 ? ["История диалога:", ...lines] : []),
    `Просьба: ${text}`,
  ].join("\n")
}
export function latestAssistantReply(messages: unknown): string {
  if (!Array.isArray(messages)) return ""
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index]
    if (!isRecord(message) || message.type !== "assistant" || !Array.isArray(message.content)) continue
    const parts: string[] = []
    for (const part of message.content) {
      if (isRecord(part) && part.type === "text" && typeof part.text === "string" && part.text.trim()) {
        parts.push(part.text.trim())
      }
    }
    if (parts.length > 0) return parts.join(" ")
  }
  return ""
}