# Протокол плагин OpenCode ↔ sidecar Orthogonal

Транспорт: **stdio**, по одному JSON-объекту на строку (UTF-8, `\n`).
Формат: **JSON-RPC 2.0**. Инициатор может быть любой стороной — сообщения двунаправленные.
Логи sidecar пишутся в stderr; stdout зарезервирован под протокол.

## Методы плагин → sidecar

| Метод | Параметры | Результат |
|---|---|---|
| `get_state` | `{}` | снимок состояния (`phase`, `turn_id`, `user_text`, `reply_text`, `partial`, `route`, `error`, `permission`) |
| `get_settings` | `{}` | `{settings}` |
| `set_settings` | `{patch: {...}}` | `{settings}` (неизвестные ключи игнорируются) |
| `settings.open` | `{}` | `{ok: bool, url: string}` — поднимает локальную страницу настроек и открывает её в браузере |
| `ask` | `{text: string, mode?: "auto"\|"fast"\|"action"}` | `{ok: bool, route?: string, turn?: int, error?: string}` |
| `start_listening` | `{}` | `{ok: bool}` — старт записи (хоткей/кнопка) |
| `stop_listening` | `{}` | `{ok: bool}` — стоп записи и отправка в пайплайн |
| `cancel` | `{}` | `{ok: bool}` — отмена текущего хода/речи/записи |
| `confirm_response` | `{request_id: string, approved: bool}` | `{ok: bool}` — ответ пользователя на запрос подтверждения |
| `tool.call` | `{name: string, args: object}` | `{ok: bool, result?: any, error?: string}` |
| `shutdown` | `{}` | `{ok: bool}` — завершение sidecar |
| `ping` | `{}` | `{pong: true, version: string}` |

## Методы sidecar → плагин

| Метод | Параметры | Результат |
|---|---|---|
| `opencode.fast_answer` | `{text: string, history: Message[]}` | `{text: string}` |
| `opencode.action` | `{text: string, history: Message[]}` | `{text: string}` |
| `ui.confirm` | `{request_id: string, text: string, tool: string, args: object, risk: string}` | `{approved: bool}` — синхронный ответ, либо `{pending: true}` и позже `confirm_response` с тем же `request_id` |

`Message = {role: "user"\|"assistant", text: string}`.

## Уведомления sidecar → плагин

| Метод | Параметры |
|---|---|
| `ready` | `{version: string}` — sidecar готов |
| `state.changed` | снимок состояния (как в `get_state`) — при каждой смене фазы/текста |

## Состояние (снимок)

```json
{
  "phase": "idle | listening | transcribing | thinking | acting | speaking | error",
  "turn_id": 0,
  "user_text": "",
  "reply_text": "",
  "partial": "",
  "route": "",
  "error": "",
  "permission": ""
}
```

## Ошибки JSON-RPC

Стандартные коды: `-32700` parse error, `-32600` invalid request, `-32601` method not found,
`-32602` invalid params, `-32603` internal error. Прикладные ошибки: `1001` provider unavailable,
`1002` busy, `1003` cancelled, `1004` denied.

## Пример обмена

```json
{"jsonrpc":"2.0","id":1,"method":"ask","params":{"text":"привет","mode":"auto"}}
{"jsonrpc":"2.0","id":1,"result":{"ok":true,"route":"fast","turn":1}}
{"jsonrpc":"2.0","method":"state.changed","params":{"phase":"thinking","turn_id":1,"user_text":"привет","reply_text":"","partial":"","route":"fast","error":"","permission":""}}
{"jsonrpc":"2.0","id":10,"method":"opencode.fast_answer","params":{"text":"привет","history":[]}}
{"jsonrpc":"2.0","id":10,"result":{"text":"Привет!"}}
{"jsonrpc":"2.0","method":"state.changed","params":{"phase":"idle","turn_id":1,"user_text":"привет","reply_text":"Привет!","partial":"","route":"fast","error":"","permission":""}}
```
