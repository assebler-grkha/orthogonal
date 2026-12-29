# Прогресс и точка продолжения (Handoff)

- **Дата:** 2026-12-29
- **Текущая фаза:** основа Python готова (фазы 1–4 плана) + доработки Python (поток-озвучка по предложениям, сквозной `confirm_response`, исправление Hex no-speech); следующая крупная — плагин OpenCode (фаза 5).
- **Проверка:** `python -m pytest` → 47 passed; `ruff check .` → чисто; `aislop_scan` → 100/100 (0 замечаний); живой smoke sidecar (`ready` → `ask` → `opencode.fast_answer` → `idle`, живой Hex no-speech → `idle`, `shutdown` → exit 0) пройден.
- **Git:** ветка `main`, remote `origin` = `https://github.com/assebler-grkha/orthogonal.git`, первый коммит запушен (репозиторий на GitHub в формате SHA-256).

## Что уже работает

| Область | Где | Статус |
|---|---|---|
| Точка входа sidecar | `orthogonal/__main__.py` (`python -m orthogonal serve`) | Работает, проверено интеграционным тестом |
| JSON-RPC 2.0 по stdio | `orthogonal/rpc.py`, `orthogonal/protocol.py`, `orthogonal/server.py` | Работает, двусторонний; методы из `docs/architecture/protocol.md` |
| Настройки | `orthogonal/config.py` (`%APPDATA%\Orthogonal\config.json`, `ORTHOGONAL_CONFIG`, `ORTHOGONAL_LOG_LEVEL`) | Работает |
| Пайплайн и роутер | `orthogonal/orchestrator.py`, `router.py`, `state.py`, `memory.py` | Работает: ask fast/action, listen/stop/cancel, память 5 реплик; TTS-ошибки не ломают ход |
| Поток-озвучка | `orthogonal/tts/text.py` (`split_for_speech`), `orchestrator._speak_streaming` | Работает: ответ режется на предложения, `partial` обновляется по мере озвучки |
| Подтверждения действий | `bridge.py` (`RpcBridge.confirm`, `resolve_confirm`), `server._confirm_response`, `orchestrator.call_tool` | Работает: синхронный ответ `ui.confirm` `{approved}` или `{pending:true}` → `confirm_response`; на время запроса `state.permission` = имя инструмента |
| Hex STT | `orthogonal/stt/hex.py` | Работает на моках + живая проверка: `transcribe --json` (успех `status:"transcript"`, `text`), `dictation start/cancel --json` (exit 0), `dictation stop --print --json` без речи (exit 4, `code:"no-speech"` → `""`) |
| TTS | `orthogonal/tts/registry.py` | SAPI — живая генерация WAV через PowerShell `SetOutputToWaveFile` прошла, голоса установлены (`Microsoft David/Zira/Irina Desktop`); на слух не проверялось. Piper — адаптер (бинарник/модель не установлены). Silero — заглушка (`AGENT:STUB`) |
| Инструменты Windows | `orthogonal/tools/registry.py`, `tools/windows.py` | Реестр рисков и гейт подтверждений проверены; `open_url`, `open_path`, `media_key`, `type_text` (с фейками в тестах) |
| Wake word | `orthogonal/wakeword/base.py` | Только интерфейс `WakeWordDetector` + `NullWakeWordDetector`; модель «Орто» не обучена |

## Что НЕ сделано / не проверено

1. **Плагин OpenCode** (фаза 5): нет кода плагина, пилюли, страницы настроек, запуска sidecar и обработчиков `opencode.fast_answer` / `opencode.action` / `ui.confirm`.
2. **Wake word «Орто»** (фаза 6): модель обучается отдельно на GPU владельца; детектор и VAD не подключены.
3. **Живые TTS** (фаза 7): Silero недоступен — `models.silero.ai` обрывает TLS-рукопожатие (curl и Python), `torch.hub` упирается в лимит GitHub API; репозиторий моделей требует `omegaconf` (установлен в окружение при проверке). Piper не установлен. SAPI на слух не проверялся.
4. **Живая Hex-диктовка**: `dictation start/cancel --json` и `dictation stop --print --json` без речи (exit 4) проверены живьём; успешный текст из `dictation stop` на живой речи не снят (нужен микрофон/диктовка).
5. **Aislop**: `aislop_scan` → 100/100, `aislop_fix` применён (ruff-форматирование).
6. **Git**: `origin/main` обновлён; у GitHub-репозитория формат объектов SHA-256 — локальный репозиторий переинициализирован в SHA-256.

## Открытые вопросы (из спеки)

- Формат JSON `hex dictation stop --print --json` с распознанной речью (`status:"transcript"` ожидается по аналогии с `transcribe`, но на живой речи не снят).
- Модель/пайплайн wake word «Орто» на GPU (отдельная задача).
- Способ вызова локальных Windows-инструментов из служебной сессии OpenCode (сейчас — `tool.call` по RPC sidecar).
- Remote `origin` для Git.

## Как продолжить

1. Открыть `C:\Projects\Orthogonal` в OpenCode отдельной сессией (чтобы работали `codebase-memory-mcp` и `aislop`).
2. Прочитать `docs/plans/0001-python-foundation.md` (следующие фазы 5–8) и `docs/architecture/protocol.md` (учтён `request_id` в `ui.confirm` и режим `{pending:true}`).
3. Запустить проверки:
   ```bash
   python -m pytest
   ruff check .
   ```
4. Начать с фазы 5 — плагин OpenCode:
   - запуск `python -m orthogonal serve` как дочернего процесса;
   - обработка уведомлений `ready`, `state.changed` → пилюля;
   - RPC-обработчики `opencode.fast_answer` (модель OpenCode без инструментов), `opencode.action` (служебная сессия с MCP/плагинами), `ui.confirm` (подтверждение опасных действий; вернуть `{approved}` или `{pending:true}` и затем вызвать `confirm_response`);
   - настройки через `get_settings` / `set_settings`.
5. Для wake word: обучить модель «Орто» на GPU, реализовать `WakeWordDetector` и подачу записанного WAV в `HexStt.transcribe_file`.
6. TTS: найти зеркало модели Silero (или установить Piper с русской моделью), проверить SAPI на слух.
7. После стабилизации — порт на Rust без изменения `protocol.md`.

## Полезные команды и факты

```bash
python -m pytest            # 47 тестов
ruff check .                # линтер
python -m orthogonal serve  # sidecar (JSON-RPC stdio; логи в stderr)
```

- Python 3.11.9; окружение уже содержит pytest 9.1.1, pytest-asyncio 1.4.0, ruff 0.15.21, torch 2.15.0+cpu, onnxruntime, sounddevice, soundfile, numpy, faster-whisper, omegaconf.
- Hex CLI: `C:\Users\Gregory\AppData\Roaming\hex\bin\hex.com` (hex 3.9.1); живой `transcribe --json` проверен на WAV, сгенерированном SAPI.
- Тестовый конфиг задаётся переменной `ORTHOGONAL_CONFIG` (см. `tests/test_server.py`).
- stdout sidecar зарезервирован под JSON-RPC; на Windows выход через `os._exit` из-за daemon-потока чтения stdin.
- Технический долг помечен `AGENT:STUB`: `orthogonal/tts/silero.py`, `orthogonal/wakeword/base.py`.
