# Project Operational Notes & Decisions Index

> Документ детальных проектных заметок, соглашений и ссылок на архитектурные решения.

## Операционные заметки и соглашения
- **Схема версионирования**: SemVer (`MAJOR.MINOR.PATCH`), сейчас `0.1.0`.
- **Форматирование**: Ruff, длина строки 110.
- **Ветки Git**: `main` — стабильная ветка, фичи через `feat/*`, багфиксы через `fix/*`.
- **Python**: 3.11+, ядро — stdlib; тяжёлые зависимости (torch/ONNX/audio) — опционально на этапах TTS/wake word.
- **Тесты**: `python -m pytest` (unit + интеграционный stdio-тест поднимает `python -m orthogonal serve`).
- **Протокол**: JSON-RPC 2.0 по stdio, по одному сообщению на строку; stdout — только протокол, логи — stderr.
- **Windows-нюанс**: `__main__` завершает процесс через `os._exit`, потому что daemon-поток чтения stdin может блокироваться в `readline` при финализации интерпретатора.
- **Hex CLI**: `dictation start --json`, `dictation stop --print --json` (exit 4 = no-speech), `transcribe <file> --json`. Живой `transcribe`: exit 0 → `{"version":6,"status":"transcript","text":"..."}`; exit 4 → `{"version":6,"status":"error","code":"no-speech","message":"..."}`.
- **TTS-поток**: `split_for_speech` режет очищенный ответ на предложения; оркестратор озвучивает по одному и обновляет `state.partial`.
- **SAPI-голос**: голос по умолчанию (Microsoft David) англоязычный и пропускает кириллицу; `SapiTts` при пустом `tts_voice` сам выбирает установленный голос с культурой `ru*` (например, Microsoft Irina).
- **Голосовой ввод**: `/orto-voice` запускает `start_listening`; глобальный хоткей из `Settings.hotkey` (по умолчанию `Ctrl+Alt+Space`) через `orthogonal/hotkey.py` переключает запись/стоп (`Orchestrator.toggle_listening`). `F12` в `RegisterHotKey` лучше не использовать (зарезервирован отладчиком).
- **Скрытие консоли**: плагин запускает sidecar через `pythonw` + `windowsHide: true`; дочерние процессы (`hex`, SAPI/PowerShell, `type_text`, Piper) запускаются с `CREATE_NO_WINDOW`, у `type_text` stdout/stderr уведены в `DEVNULL`, чтобы не ломать JSON-RPC stdout.
- **Плагин OpenCode V2**: `opencode.action` создаёт служебную сессию (`ctx.session.create` с `location.directory` и выбранной моделью), шлёт prompt через `ctx.session.prompt`, ждёт `ctx.session.wait`, затем берёт последний текстовый assistant-ответ из `ctx.session.context`; после завершения (или ошибки/таймаута) сессия удаляется через `ctx.session.remove({sessionID})`, при ошибке — архивируется (`ctx.session.update({sessionID, archived:true})`), чтобы «Орто: …» не копились в списке сессий. `ui.confirm` использует `ctx.permission.assert` (нативный запрос подтверждения, отказ → `{approved:false}`).
- **`session.synthetic` — не для вывода ответа**: по API OpenCode это сообщение, которое модель читает как пользовательский ввод, и оно запускает агента. Поэтому ответы/статусы Орто в основную сессию не пишутся; sidecar показывает их Windows-тостами (`orthogonal/notifier.py`) и озвучивает.
- **Windows-тост**: `WindowsToastNotifier` запускает скрытый PowerShell/WinRT (`ToastText02`) с текстом через переменные окружения `ORTHOGONAL_TOAST_TITLE`/`ORTHOGONAL_TOAST_MESSAGE`; настройка `notify` (по умолчанию `true`), в тестовом конфиге `notify:false`. Если уведомления ОС выключены, остаётся TTS.
- **TTS на GPU**: у владельца установлен VoiceStudio 0.5.7 (`%LOCALAPPDATA%\Programs\VoiceStudio`, бэкенд OmniVoice в `%APPDATA%\VoiceStudio\runtime\project`, Python-окружение там же); в README заявлены локальный API и MCP для агентов, в проекте есть `omnivoice\training`. Кандидат на замену SAPI в фазе 7.
- **Пилюля**: компактное Win32 layered-окно (`WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`) рисуется Pillow в 2× и отдаётся через `UpdateLayeredWindow`; в покое 252×44 (знак, «Орто», пульсирующая точка, чип хоткея), в активных состояниях 360×128 (шапка со статусом/таймером, полоса анимации, текст/ответ, кнопки только в `listening`), приглушённая поверхность и мягкая тень. Позиция окна сохраняется в `pill_state.json` рядом с конфигом (`default_config_path().with_name(...)`) при отпускании после перетаскивания и при закрытии; при старте читается и клэмпится по виртуальному экрану (`SM_XVIRTUALSCREEN`/`SM_CXVIRTUALSCREEN` и т.д.), поэтому работает и на нескольких мониторах. `orthogonal/pill_input.py` содержит `PillInputMixin`: `WM_NCHITTEST` возвращает `HTCLIENT` внутри пилюли и `HTTRANSPARENT` на тени; `_wndproc`/`_coords`/`_mouse_*` обрабатывают клики и перетаскивание. Визуализатор выбранной анимации виден во всех активных состояниях; в `idle` компактно показываются только пульсация и (для `border`) комета по контуру. Переходы состояний анимируются в `PillTransitionMixin`: размер/радиус морфятся по ease-out cubic (0.26 с, 30 fps), старый контент гаснет к 35%, новый проявляется с 15% до 73%; переходы между активными состояниями идут без изменения размера. Перетаскивание: `WM_NCHITTEST` возвращает `HTCLIENT` внутри области пилюли и `HTTRANSPARENT` на прозрачной тени. Кнопки «Завершить запись»/«Отменить» вызывают `stop_listening`/`cancel` через `run_coroutine_threadsafe`. Пять анимаций настройки `pill_animation`: `line` (3 синусоиды + бегущая точка), `dots` (55×5 с убранными угловыми точками для скругления, по умолчанию), `border` (комета по контуру), `sonar` (расходящиеся кольца и эхо на линии), `orb` (дышащая сфера с частицами). Все пять используют одну механику: `level` 0..1 напрямую управляет главной анимацией (в тишине — тонко, тускло и мало; с голосом — крупнее, ярче и длиннее): `line` — амплитуда, яркость/толщина волн и размер бегущей точки; `dots` — размах волны и зажигание пиков `ACCENT_LIGHT`; `border` — длина хвоста кометы, толщина и яркость; `sonar` — радиус колец, яркость эха и размер ядра; `orb` — размер сферы, частиц и яркость слоёв. `frame_interval`: 30 fps активные фазы/переход, 20 fps покой/ответ. Реакция на голос: во время `listening` `PillWindow` запускает `MicLevelMonitor` (`sounddevice`, RMS → 0..1, спад 0.82 за блок); во время `speaking` берёт `output_level()` из конверта WAV, который `SapiTts` синтезирует через `SetOutputToWaveFile` и проигрывает через `winsound` (уровни по 50 мс, сглаживание). При ошибке микрофона/озвучки `level=0`. При `ORTHOGONAL_PILL=0` или отсутствии Pillow sidecar использует Windows-тосты. Ответ в покое держится 12 с; обновления состояния могут склеиваться (`thinking → idle` без TTS), поэтому ответ показывается по смене `(turn_id, reply_text)`, а не только по фазе `speaking`.
- **ctypes windll**: `orthogonal/pill_win32.py` задаёт argtypes у общего `ctypes.windll.user32`; `HotkeyListener` использует собственный `ctypes.WinDLL("user32")`, иначе `PeekMessageW` получает чужой тип указателя.

## Ссылки на решения (ADR)
- [0001: Инициализация базовой архитектуры и агентных стандартов](decisions/0001-initial-architecture.md)
- [0002: Архитектура Orthogonal (sidecar + плагин OpenCode)](decisions/0002-orthogonal-architecture.md)

## Спецификации и планы
- [Спека Orthogonal v1](specs/orthogonal-v1.md)
- [План основы на Python](plans/0001-python-foundation.md)
- [Прогресс и точка продолжения](progress.md)

## Реестр технического долга и маркеры (AGENT:*)
- Все временные моки, стабы и хардкод маркируются тегами `AGENT:MOCK`, `AGENT:STUB`, `AGENT:HARDCODE`.
- Быстрый поиск долгов: `rg "AGENT:(MOCK|STUB|HARDCODE|TEMP)"`
- Текущие: `orthogonal/tts/silero.py` (`AGENT:STUB` — Silero ожидает установки модели/рантайма), `orthogonal/wakeword/base.py` (`AGENT:STUB` — модель «Орто» обучается отдельно).
- Валидация чистоты кода и отсутствия неразмеченного долга: `aislop_aislop_scan`

## Архив подводных камней (Вытесненные из AGENTS.md)
*Детальные записи и архивные кейсы хранятся в AgentDB с фильтром `project: "Orthogonal"`.*
