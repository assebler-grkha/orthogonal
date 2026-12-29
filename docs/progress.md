# Прогресс и точка продолжения (Handoff)

- **Дата:** 2026-12-29
- **Текущая фаза:** основа Python готова (фазы 1–4 плана) + доработки Python; плагин OpenCode (фаза 5): `/orto <вопрос>`, голосовой ввод `/orto-voice` + глобальный хоткей `Ctrl+Alt+Space`; консольные окна дочерних процессов скрыты; ответы и статусы Орто больше не пишутся в основную сессию через `session.synthetic` (это ввод модели, он будил агента), а показываются Windows-тостами и озвучиваются.
- **Проверка:** `python -m pytest` → 56 passed; `ruff check .` → чисто; `aislop_scan` → 100/100 (0 замечаний); плагин проверен `tsc --noEmit` и Node-смоуком с живым sidecar (`no-synthetic-test.ts`: `/orto` не вызывает `session.synthetic`); PowerShell-тост из `orthogonal/notifier.py` проверен запуском (exit 0). Ранее подтверждены владельцем: SAPI-озвучка (Microsoft Irina), живой `/orto-voice` с реальной речью, голосовое действие `opencode.action` («Калькулятор открыт»), отсутствие консольных окон. Исправлено: `Orchestrator.shutdown` отменяет активную Hex-диктовку (инцидент: тестовый `/orto-voice` оставил запись включённой; сессия отменена через `hex dictation cancel --json`).
- **Git:** ветка `main`, remote `origin` = `https://github.com/assebler-grkha/orthogonal.git`, первый коммит запушен (репозиторий на GitHub в формате SHA-256).

## Что уже работает

| Область | Где | Статус |
|---|---|---|
| Точка входа sidecar | `orthogonal/__main__.py` (`python -m orthogonal serve`) | Работает, проверено интеграционным тестом |
| JSON-RPC 2.0 по stdio | `orthogonal/rpc.py`, `orthogonal/protocol.py`, `orthogonal/server.py` | Работает, двусторонний; методы из `docs/architecture/protocol.md` |
| Настройки | `orthogonal/config.py` (`%APPDATA%\Orthogonal\config.json`, `ORTHOGONAL_CONFIG`, `ORTHOGONAL_LOG_LEVEL`) | Работает |
| Пайплайн и роутер | `orthogonal/orchestrator.py`, `router.py`, `state.py`, `memory.py` | Работает: ask fast/action, listen/stop/cancel, память 5 реплик; TTS-ошибки не ломают ход |
| Поток-озвучка | `orthogonal/tts/text.py` (`split_for_speech`), `orchestrator._speak_streaming` | Работает: ответ режется на предложения, `partial` обновляется по мере озвучки |
| Уведомления и статус | `orthogonal/notifier.py`, `server._emit_state` | Windows-тост «Слушаю…» / «Думаю…» / ответ / «Речь не распознана.» / ошибка; настройка `notify` (по умолчанию `true`); пустой ответ и дубли не показываются; в тестах `notify:false` |
| Подтверждения действий | `bridge.py` (`RpcBridge.confirm`, `resolve_confirm`), `server._confirm_response`, `orchestrator.call_tool` | Работает: синхронный ответ `ui.confirm` `{approved}` или `{pending:true}` → `confirm_response`; на время запроса `state.permission` = имя инструмента |
| Hex STT | `orthogonal/stt/hex.py` | Работает на моках + живая проверка: `transcribe --json` (успех `status:"transcript"`, `text`), `dictation start/cancel --json` (exit 0), `dictation stop --print --json` без речи (exit 4, `code:"no-speech"` → `""`) |
| TTS | `orthogonal/tts/registry.py`, `orthogonal/tts/sapi.py` | SAPI работает: при пустом `tts_voice` выбирается русский голос (`ru*`, у владельца Microsoft Irina), живая озвучка на слух подтверждена; генерация WAV через PowerShell также проверялась. Piper — адаптер (бинарник/модель не установлены). Silero — заглушка (`AGENT:STUB`) |
| Инструменты Windows | `orthogonal/tools/registry.py`, `tools/windows.py` | Реестр рисков и гейт подтверждений проверены; `open_url`, `open_path`, `media_key`, `type_text` (с фейками в тестах) |
| Wake word | `orthogonal/wakeword/base.py` | Только интерфейс `WakeWordDetector` + `NullWakeWordDetector`; модель «Орто» не обучена |
| Плагин OpenCode | `.opencode/plugins/orthogonal/index.ts` | Сразу при загрузке запускает sidecar через `pythonw` на Windows (без окна консоли, `windowsHide`), чтобы хоткей работал до первой команды; `/orto <вопрос>` → `ask` → `opencode.fast_answer` через `opencode-go/deepseek-v4.1-flash#low`; `/orto-voice` → `start_listening`, глобальный хоткей (`Ctrl+Alt+Space`) переключает запись/стоп; в основную сессию ничего не пишет (`session.synthetic` не используется), ответы показывает sidecar тостами и голосом; пилюли и страницы настроек нет |

## Что НЕ сделано / не проверено

1. **Плагин OpenCode** (фаза 5): есть `/orto`, `/orto-voice`, глобальный хоткей, `opencode.action` (служебная сессия OpenCode с выбранной моделью, prompt → wait → context → последний assistant-текст) и `ui.confirm` (через `ctx.permission.assert`). Живой голосовой `opencode.action` подтверждён владельцем («Калькулятор открыт»); живая проверка `ui.confirm` в OpenCode Desktop ещё предстоит. Макет пилюли в стиле OpenCode готов (плоские поверхности без градиентов, скруглённые формы, палитра OpenCode); проведён аудит по `design-taste-frontend`: контраст текста ≥ 4.5:1, единая типографическая шкала, радиусы сведены к шкале 8/12/20/36/48, выровнены внутренние отступы пилюль и кнопок, убраны дублирующие подписи и off-palette цвета (`docs/design/orthogonal-pill-concept.svg`, исходник FigCraft — `~/Desktop/Figcraft projects/Orthogonal/Orthogonal - Pill UI.figcraft`), но в UI ещё не перенесён; страницы настроек нет; вывод статусов/ответов пока через Windows-тосты и TTS.
2. **Wake word «Орто»** (фаза 6): модель обучается отдельно на GPU владельца; детектор и VAD не подключены.
3. **Живые TTS** (фаза 7): SAPI проверен на слух владельцем (русский голос выбирается автоматически), но звучит роботизированно — позже заменить на более живой голос (Piper/Silero или другой локальный провайдер). Silero недоступен — `models.silero.ai` обрывает TLS-рукопожатие (curl и Python), `torch.hub` упирается в лимит GitHub API; репозиторий моделей требует `omegaconf` (установлен в окружение при проверке). Piper не установлен.
4. **Живая Hex-диктовка**: `dictation start/cancel --json` и `dictation stop --print --json` без речи (exit 4) проверены живьём; успешный текст из `dictation stop` на живой речи не снят (нужен микрофон/диктовка).
5. **Aislop**: `aislop_scan` → 100/100, `aislop_fix` применён (ruff-форматирование).
6. **Git**: у GitHub-репозитория формат объектов SHA-256 — локальный репозиторий в SHA-256.
7. **Сторонние провайдеры как «мозг» ассистента** (задача от владельца): нужна настройка URL сервера (например, OmniRoute на сервере владельца), API-ключа и модели/провайдера; возможно несколько провайдеров и маршрутизация всех запросов. Пока не реализовано: сейчас `opencode.fast_answer`/`action` идут через провайдера, выбранного в OpenCode (`opencode-go/deepseek-v4.1-flash#low`), либо через `ORTHOGONAL_MODEL`/`options.model` плагина.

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
4. Продолжить фазу 5 — плагин OpenCode (база уже в `.opencode/plugins/orthogonal/index.ts`):
   - проверить живой `ui.confirm` в OpenCode Desktop;
   - макет пилюли готов: `docs/design/orthogonal-pill-concept.svg` (4 состояния: ожидание, слушает, думает/действует, отвечает + поведение и токены; стиль OpenCode: без градиентов, flat-поверхности, полное скругление пилюль); варианты анимаций для выбора владельца: `docs/design/orthogonal-pill-motion-concepts.svg` (5 направлений, выбор ещё не сделан); добавить пилюлю и `state.changed` в UI вместо Windows-тостов из `orthogonal/notifier.py`;
   - настройки через `get_settings` / `set_settings`.
5. **Сторонние провайдеры** (запрос владельца, кандидат на следующую задачу): настройка URL сервера, API-ключа и модели для OmniRoute и других провайдеров; возможно несколько провайдеров и маршрутизация всех запросов ассистента. Продумать, идти ли через провайдеры OpenCode или прямые OpenAI-совместимые вызовы sidecar/плагина.
6. Для wake word: обучить модель «Орто» на GPU, реализовать `WakeWordDetector` и подачу записанного WAV в `HexStt.transcribe_file`.
7. TTS: есть установленный локально VoiceStudio 0.5.7 (движок OmniVoice, `%APPDATA%\VoiceStudio\runtime\project`, локальный API и MCP, каталог `omnivoice\training`); рассмотреть как провайдер TTS на GPU или обучить/клонировать голос. Альтернативы: Silero/Piper.
8. После стабилизации — порт на Rust без изменения `protocol.md`.

## Полезные команды и факты

```bash
python -m pytest            # 56 тестов
ruff check .                # линтер
python -m orthogonal serve  # sidecar (JSON-RPC stdio; логи в stderr)
```

- Python 3.11.9; окружение уже содержит pytest 9.1.1, pytest-asyncio 1.4.0, ruff 0.15.21, torch 2.15.0+cpu, onnxruntime, sounddevice, soundfile, numpy, faster-whisper, omegaconf.
- Hex CLI: `C:\Users\Gregory\AppData\Roaming\hex\bin\hex.com` (hex 3.9.1); живой `transcribe --json` проверен на WAV, сгенерированном SAPI.
- Тестовый конфиг задаётся переменной `ORTHOGONAL_CONFIG` (см. `tests/test_server.py`).
- stdout sidecar зарезервирован под JSON-RPC; на Windows выход через `os._exit` из-за daemon-потока чтения stdin.
- Технический долг помечен `AGENT:STUB`: `orthogonal/tts/silero.py`, `orthogonal/wakeword/base.py`.
