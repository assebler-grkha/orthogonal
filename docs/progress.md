# Прогресс и точка продолжения (Handoff)

- **Дата:** 2026-12-29
- **Текущая фаза:** основа Python готова (фазы 1–4 плана) + доработки Python; плагин OpenCode (фаза 5): `/orto <вопрос>`, голосовой ввод `/orto-voice` + глобальный хоткей `Ctrl+Alt+Space`; консольные окна дочерних процессов скрыты; ответы и статусы Орто больше не пишутся в основную сессию через `session.synthetic` (это ввод модели, он будил агента), а показываются пилюлей (Win32 layered-окно + Pillow) и озвучиваются. В пилюле реализованы пять анимаций (`line`, `dots` по умолчанию, `border`, `sonar`, `orb`) с выбором через настройку `pill_animation`; в покое пилюля компактная 252×44, а в активных состояниях (запись/думает/ответ/озвучка) — фиксированная 360×128, визуализатор виден всегда; добавлены плавные переходы состояний (морфинг размера + поэтапный crossfade за 0.26 с), скругление углов сетки точек (убраны угловые точки), реакция на громкость микрофона при записи (`sounddevice`/`numpy`) и на громкость собственной озвучки SAPI (WAV-конверт через `winsound`, `level` 0..1); при `ORTHOGONAL_PILL=0`, отсутствии Pillow или микрофона — фолбэк без реакции/на тосты.
- **Проверка:** `python -m pytest` → 86 passed; `ruff check .` → чисто; `aislop_scan` → 100/100 (0 замечаний); плагин проверен `tsc --noEmit` и Node-смоуком с живым sidecar (`no-synthetic-test.ts`: `/orto` не вызывает `session.synthetic`); PowerShell-тост из `orthogonal/notifier.py` проверен запуском (exit 0). Пилюля проверена живым смоуком с настоящим `python -m orthogonal serve`: окно `Orthogonal` в покое 284×76 (пилюля 252×44 + тень), после `ask` активно 392×160 (пилюля 360×128 + тень), `set_settings` переключил `pill_animation`, `shutdown` закрыл окно и процесс с exit 0, stderr пуст; перетаскивание проверено реальным курсором (окно сдвинулось с (818,28) на (938,108)); позиция пилюли сохраняется в `pill_state.json` рядом с конфигом при отпускании мыши и закрытии, при старте восстанавливается с клэмпом по виртуальному экрану (проверено пересозданием окна: (1890,81) восстановилось точно); отрисованные кадры всех пяти анимаций, состояний и отклик на уровень 0/1 проверены визуально; макеты обновлены под компактную пилюлю и звуковую реакцию: `docs/design/orthogonal-pill-concept.svg` (Pill Concept 04), `docs/design/orthogonal-pill-motion-concepts.svg` (5 анимаций × тихо/громко), исходники FigCraft — `~/Desktop/Figcraft projects/Orthogonal/Orthogonal - Pill Concept 04.figcraft` и `Orthogonal - Pill Motion Reactive.figcraft`; SAPI-скрипт `_PS_WAV_SCRIPT` живьём сгенерировал WAV (2.6 с) и `wav_envelope` дал уровни (max 1.0, mean 0.32), воспроизведение вслух не проверялось. Ранее подтверждены владельцем: SAPI-озвучка (Microsoft Irina), живой `/orto-voice` с реальной речью, голосовое действие `opencode.action` («Калькулятор открыт»), отсутствие консольных окон. Исправлено: `Orchestrator.shutdown` отменяет активную Hex-диктовку; `HotkeyListener` использует отдельный `WinDLL` (общие argtypes `windll.user32` из пилюли ломали `PeekMessageW`); рендерер показывает ответ, даже если состояние проскочило `thinking → idle` без озвучки.
- **Git:** ветка `main`, remote `origin` = `https://github.com/assebler-grkha/orthogonal.git`, первый коммит запушен (репозиторий на GitHub в формате SHA-256).

## Что уже работает

| Область | Где | Статус |
|---|---|---|
| Точка входа sidecar | `orthogonal/__main__.py` (`python -m orthogonal serve`) | Работает, проверено интеграционным тестом |
| JSON-RPC 2.0 по stdio | `orthogonal/rpc.py`, `orthogonal/protocol.py`, `orthogonal/server.py` | Работает, двусторонний; методы из `docs/architecture/protocol.md` |
| Настройки | `orthogonal/config.py` (`%APPDATA%\Orthogonal\config.json`, `ORTHOGONAL_CONFIG`, `ORTHOGONAL_LOG_LEVEL`) | Работает; `pill_animation` (`line`/`dots`/`border`/`sonar`/`orb`), `active_provider`, `providers` (OpenAI-совместимые: id/name/base_url/api_key/model) валидируются |
| Страница настроек | `.opencode/plugins/orthogonal/plugin.toml`, `gui.js`, `gui_options.js`, `gui_card.js`; backend `orthogonal/settings_server.py`, `server._apply_settings_from_web` | Встроена в OpenCode Desktop: страница **Settings → Orthogonal** (`AddSettingsPage`), команда `/orto-settings` (`open-settings`) открывает её через `Layout.OpenSettings`; UI на нативных `ui.settingsList`/`ui.settingsRow`, добавление/выбор/удаление провайдеров; backend — HTTP на `127.0.0.1:17633` с заголовком `X-Orthogonal-Client: opencode-gui` (без Origin), ключи API маскируются, пустое поле сохраняет прежний ключ |
| Провайдеры ответов | `orthogonal/providers.py`, `orchestrator._run_turn` | `opencode` (модель OpenCode) или внешний OpenAI-совместимый `/chat/completions` для быстрых ответов; действия с инструментами OpenCode по-прежнему идут через OpenCode |
| Пайплайн и роутер | `orthogonal/orchestrator.py`, `router.py`, `state.py`, `memory.py` | Работает: ask fast/action, listen/stop/cancel, память 5 реплик; TTS-ошибки не ломают ход |
| Поток-озвучка | `orthogonal/tts/text.py` (`split_for_speech`), `orchestrator._speak_streaming` | Работает: ответ режется на предложения, `partial` обновляется по мере озвучки |
| Пилюля | `orthogonal/pill.py`, `pill_win32.py`, `pill_render.py`, `pill_views.py`, `pill_theme.py`, `pill_animation.py`, `pill_transition.py`, `audio_level.py` | Работает на Windows: компактное always-on-top layered-окно (ctypes + Pillow), в покое 252×44, в активных состояниях 360×128 (размер не меняется между записью/думает/ответом/озвучкой), перетаскивание мышью, кнопки только в listening, визуализатор виден всегда, скруглённые углы сетки точек; переходы — морфинг/ crossfade 0.26 с; реакция на громкость микрофона и собственной озвучки SAPI; пять анимаций (`line`, `dots` 55×5, `border`, `sonar`, `orb`), настройка `pill_animation` |
| Уведомления и статус | `orthogonal/notifier.py`, `server._emit_state` | Windows-тост «Слушаю…» / «Думаю…» / ответ / «Речь не распознана.» / ошибка; настройка `notify` (по умолчанию `true`); пустой ответ и дубли не показываются; в тестах `notify:false`; работают, когда пилюля отключена |
| Подтверждения действий | `bridge.py` (`RpcBridge.confirm`, `resolve_confirm`), `server._confirm_response`, `orchestrator.call_tool` | Работает: синхронный ответ `ui.confirm` `{approved}` или `{pending:true}` → `confirm_response`; на время запроса `state.permission` = имя инструмента |
| Hex STT | `orthogonal/stt/hex.py` | Работает на моках + живая проверка: `transcribe --json` (успех `status:"transcript"`, `text`), `dictation start/cancel --json` (exit 0), `dictation stop --print --json` без речи (exit 4, `code:"no-speech"` → `""`) |
| TTS | `orthogonal/tts/registry.py`, `orthogonal/tts/sapi.py` | SAPI работает: при пустом `tts_voice` выбирается русский голос (`ru*`, у владельца Microsoft Irina), живая озвучка на слух подтверждена; генерация WAV через PowerShell также проверялась. Piper — адаптер (бинарник/модель не установлены). Silero — заглушка (`AGENT:STUB`) |
| Инструменты Windows | `orthogonal/tools/registry.py`, `tools/windows.py` | Реестр рисков и гейт подтверждений проверены; `open_url`, `open_path`, `media_key`, `type_text` (с фейками в тестах) |
| Wake word | `orthogonal/wakeword/features.py`, `model.py`, `detector.py`, `ortho_wakeword.onnx`; обучение — `training/wakeword/generate_data.py`, `train_model.py` | Базовая CNN-модель «Орто» обучена на синтетике SAPI Irina + шум (1400 позитивов / 2339 негативов, split по файлам): val recall 91.8%, precision 99.4%, FPR 0.44%, порог 0.97; ONNX 110 КБ; детектор слушает микрофон (44.1 кГц → ресемпл 16 кГц, окно 0.8 с, cooldown 2.5 с) и в фазе idle запускает `start_listening`; живой тест — сказать «Орто» |
| Плагин OpenCode | `.opencode/plugins/orthogonal/index.ts`, `plugin.toml`, `gui.js`, `gui_options.js`, `gui_card.js` | Сразу при загрузке запускает sidecar через `pythonw` на Windows (без окна консоли, `windowsHide`), чтобы хоткей работал до первой команды; `/orto <вопрос>` → `ask` → `opencode.fast_answer` через `opencode-go/deepseek-v4.1-flash#low`; `/orto-voice` → `start_listening`, глобальный хоткей (`Ctrl+Alt+Space`) переключает запись/стоп; GUI-плагин встраивает страницу настроек в OpenCode Desktop (`Settings → Orthogonal`, `/orto-settings` → `Layout.OpenSettings`); `ui.confirm` показывает topmost Windows-диалог подтверждения (MessageBoxW через PowerShell, кнопки Да/Нет, по умолчанию Нет) — проверено живьём отказом и подтверждением; в основную сессию ничего не пишет (`session.synthetic` не используется), ответы показывает пилюля и голос; служебная сессия `opencode.action` удаляется после завершения (`ctx.session.remove`, при ошибке — архивируется), чтобы не засорять список сессий |

## Что НЕ сделано / не проверено

1. **Плагин OpenCode** (фаза 5): есть `/orto`, `/orto-voice`, глобальный хоткей, `opencode.action` (служебная сессия OpenCode с выбранной моделью, prompt → wait → context → последний assistant-текст) и `ui.confirm` (через `ctx.permission.assert`). Живой голосовой `opencode.action` подтверждён владельцем («Калькулятор открыт»); `ui.confirm` проверен живьём: опасное `type_text` при отказе не выполняется («Пользователь отклонил type_text»), при подтверждении безопасного `open_path` действие доходит до инструмента; `permission.assert` в фоновом plugin-RPC авто-разрешал кастомное действие, поэтому используется гарантированный topmost Windows-диалог. компактная пилюля в Python (`orthogonal/pill*.py`): always-on-top, перетаскивание, кнопки, статусы/транскрипт/ответ, пять анимаций (`line`, `dots` 55×5, `border`, `sonar`, `orb`) и настройка `pill_animation`. Макеты обновлены под компактную пилюлю и звуковую реакцию: `docs/design/orthogonal-pill-concept.svg`, `docs/design/orthogonal-pill-motion-concepts.svg`; исходники FigCraft — `~/Desktop/Figcraft projects/Orthogonal/Orthogonal - Pill Concept 04.figcraft` и `Orthogonal - Pill Motion Reactive.figcraft`. Отдельной страницы настроек нет; выбор анимации пока через `pill_animation` в `%APPDATA%\Orthogonal\config.json` или RPC `set_settings`.
2. **Wake word «Орто»** (фаза 6): базовая ONNX-модель обучена на синтетике SAPI и подключена (`wake_enabled`, detector слушает микрофон и стартует запись по слову); проверка живым голосом владельца ещё предстоит. Для устойчивости к реальному голосу нужно собрать/добавить записи «Орто» владельца и переобучить/дообучить модель; Silero/Piper/VoiceStudio можно использовать для разнообразия голосов. Torch в окружении CPU-only (`2.15.0+cpu`), обучение небольшой модели заняло секунды; для больших датасетов поставить CUDA-сборку.
3. **Живые TTS** (фаза 7): SAPI проверен на слух владельцем (русский голос выбирается автоматически), но звучит роботизированно — позже заменить на более живой голос (Piper/Silero или другой локальный провайдер). Silero недоступен — `models.silero.ai` обрывает TLS-рукопожатие (curl и Python), `torch.hub` упирается в лимит GitHub API; репозиторий моделей требует `omegaconf` (установлен в окружение при проверке). Piper не установлен.
4. **Живая Hex-диктовка**: `dictation start/cancel --json` и `dictation stop --print --json` без речи (exit 4) проверены живьём; успешный текст из `dictation stop` на живой речи не снят (нужен микрофон/диктовка).
5. **Aislop**: `aislop_scan` → 100/100, `aislop_fix` применён (ruff-форматирование).
6. **Git**: у GitHub-репозитория формат объектов SHA-256 — локальный репозиторий в SHA-256.
7. **Сторонние провайдеры как «мозг» ассистента**: настройка и выбор добавлены (`active_provider` + `providers` в настройках, OpenAI-совместимый `/chat/completions`); быстрые вопросы идут через выбранного провайдера, действия с инструментами/MCP остаются за OpenCode. Дальше при желании — подключение внешнего провайдера и к action-сессии или маршрутизация нескольких провайдеров по правилам.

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
   - пилюля реализована (`orthogonal/pill.py` и модули `pill_*`): всегда поверх окон, перетаскивание, кнопки, состояния, три анимации (`line`/`dots`/`border`) и настройка `pill_animation`; заменить тосты она уже умеет (тосты — фолбэк при `ORTHOGONAL_PILL=0` или отсутствии Pillow);
   - страница настроек встроена в OpenCode Desktop (GUI-плагин `plugin.toml` + `gui.js`, страница `Settings → Orthogonal`, команда `/orto-settings`), backend — `orthogonal/settings_server.py` на `127.0.0.1:17633`; изменения применяются на лету;
   - осталось: живой тест `ui.confirm`; при желании — провайдеры для action-сессий и правила маршрутизации между несколькими провайдерами.
5. **Сторонние провайдеры** (запрос владельца, кандидат на следующую задачу): настройка URL сервера, API-ключа и модели для OmniRoute и других провайдеров; возможно несколько провайдеров и маршрутизация всех запросов ассистента. Продумать, идти ли через провайдеры OpenCode или прямые OpenAI-совместимые вызовы sidecar/плагина.
6. Для wake word: обучить модель «Орто» на GPU, реализовать `WakeWordDetector` и подачу записанного WAV в `HexStt.transcribe_file`.
7. TTS: есть установленный локально VoiceStudio 0.5.7 (движок OmniVoice, `%APPDATA%\VoiceStudio\runtime\project`, локальный API и MCP, каталог `omnivoice\training`); рассмотреть как провайдер TTS на GPU или обучить/клонировать голос. Альтернативы: Silero/Piper.
8. После стабилизации — порт на Rust без изменения `protocol.md`.

## Полезные команды и факты

```bash
python -m pytest            # 70 тестов
ruff check .                # линтер
python -m orthogonal serve  # sidecar (JSON-RPC stdio; логи в stderr)
```

- Python 3.11.9; окружение содержит pytest 9.1.1, pytest-asyncio 1.4.0, ruff 0.15.21, Pillow 11.3.0, numpy, sounddevice (добавлены в `dependencies` pyproject.toml), torch 2.15.0+cpu, onnxruntime, soundfile, faster-whisper, omegaconf.
- Пилюля: `ORTHOGONAL_PILL=0` отключает окно (тосты остаются); `ORTHOGONAL_PILL` не задан — окно включено; ответ в покое держится 12 секунд; размеры: покой 284×76 (пилюля 252×44 + тень), активное состояние 392×160 (пилюля 360×128 + тень).
- Hex CLI: `C:\Users\Gregory\AppData\Roaming\hex\bin\hex.com` (hex 3.9.1); живой `transcribe --json` проверен на WAV, сгенерированном SAPI.
- Тестовый конфиг задаётся переменной `ORTHOGONAL_CONFIG` (см. `tests/test_server.py`).
- stdout sidecar зарезервирован под JSON-RPC; на Windows выход через `os._exit` из-за daemon-потока чтения stdin.
- Технический долг помечен `AGENT:STUB`: `orthogonal/tts/silero.py`, `orthogonal/wakeword/base.py`.
- Громкость микрофона: `MicLevelMonitor` (`orthogonal/audio_level.py`) запускается пилюлей только на фазе `listening`; в окружении есть `Microphone (USB PnP Audio Device)` (1 канал, 44100 Гц). Живой захват уровня в смоуке не проверялся (только нормализация/сглаживание и отрисовка `level` 0/1); при занятом/недоступном микрофоне уровень остаётся 0.
