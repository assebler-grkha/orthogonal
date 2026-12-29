# План: основа Orthogonal на Python (sidecar)

- **Статус:** Done (foundation)
- **Дата:** 2026-12-29
- **Цель:** рабочая основа sidecar-процесса с двусторонним JSON-RPC, пайплайном, Hex STT, TTS-реестром, Windows-инструментами и тестами.

## Фазы

### Фаза 1 — Каркас проекта и документация
- [x] Инициализировать workspace, Git, AgentDB-домен `Orthogonal`.
- [x] Спека `docs/specs/orthogonal-v1.md`.
- [x] Архитектура `docs/architecture/overview.md` и протокол `docs/architecture/protocol.md`.
- [x] ADR `docs/decisions/0002-orthogonal-architecture.md`.
- [x] Обновить индексы, README, AGENTS.md, TODO/бэклог.

### Фаза 2 — Ядро Python
- [x] `pyproject.toml`, пакет `orthogonal/`.
- [x] Конфиг `config.py` (JSON, `ORTHOGONAL_CONFIG`, значения по умолчанию).
- [x] JSON-RPC 2.0: `protocol.py`, двусторонний `rpc.py`, stdio-транспорт.
- [x] Состояние `state.py`, память `memory.py` (5 реплик), роутер `router.py`.
- [x] Оркестратор `orchestrator.py` (ask, listening, cancel, fast/action, TTS).
- [x] RPC-сервер `server.py`: методы из `protocol.md`, уведомления `ready`/`state.changed`.

### Фаза 3 — Адаптеры
- [x] STT: `stt/hex.py` (dictation start/stop --print, transcribe file, no-speech, нет Hex).
- [x] TTS: базовый интерфейс + реестр, очистка текста, `sapi.py`, `piper.py`.
- [x] TTS: `silero.py` (заглушка до установки модели — `AGENT:STUB`).
- [x] Инструменты: реестр рисков + гейт подтверждений, `tools/windows.py` (open_url, open_path, media_key).
- [x] Wake word: интерфейс детектора `wakeword/base.py` (реализация «Орто» — отдельная фаза обучения).

### Фаза 4 — Проверка
- [x] Unit-тесты: конфиг, протокол/rpc, роутер, память, Hex STT, TTS, инструменты.
- [x] Интеграционный тест: `python -m orthogonal serve` по stdio (get_state, settings, ask fast/action, историю).
- [x] `python -m pytest` зелёный (40 тестов).
- [x] `aislop_scan` — 100/100, `aislop_fix` применён.
- [x] Доработки Python: поток-озвучка по предложениям, сквозной `confirm_response` + `state.permission`, Hex `transcribe` no-speech → `""` (47 тестов).

## Следующие фазы (после основы)

### Фаза 5 — Плагин OpenCode
- Сделано в `.opencode/plugins/orthogonal/index.ts`: запуск sidecar, `/orto`, `/orto-voice`, глобальный хоткей, `opencode.fast_answer`, `opencode.action` (служебная сессия), `ui.confirm` (`permission.assert`); ответы/статусы не пишутся в основную сессию (убрано `session.synthetic`), показываются пилюлей и TTS.
- Пилюля сделана в Python: `orthogonal/pill*.py` (компактное Win32 layered-окно + Pillow), в покое 252×44, в активных состояниях фиксированная 360×128, визуализатор виден всегда, пять анимаций `line`/`dots`/`border`/`sonar`/`orb`, перетаскивание мышью, реакция на громкость микрофона и озвучки SAPI, настройка `pill_animation`; тосты остались фолбэком (`ORTHOGONAL_PILL=0`/нет Pillow).
- Осталось: живой `ui.confirm`; при желании — внешние провайдеры и для action-сессий / правила маршрутизации; страница настроек встроена в OpenCode Desktop (GUI-плагин `plugin.toml`/`gui.js`, `Settings → Orthogonal`, `/orto-settings`) с backend `orthogonal/settings_server.py`.
- Подключение к `~/.config/opencode/opencode.json` (после явной просьбы).

### Внешние провайдеры как «мозг» (запрос владельца)
- Реализовано: настройка нескольких OpenAI-совместимых провайдеров (`active_provider` + `providers`: URL, API-ключ, модель), выбор в настройках (`Settings → Orthogonal` / `/orto-settings`); быстрые ответы идут через выбранного провайдера (`orthogonal/providers.py`).
- Дальше: действия с инструментами/MCP всё равно требуют контекста OpenCode; при желании — маршрутизация разных типов запросов по провайдерам.

### Фаза 6 — Wake word «Орто»
- Базовая CNN-модель обучена на синтетике SAPI (`training/wakeword/generate_data.py`, `train_model.py`), экспортирована в `orthogonal/wakeword/ortho_wakeword.onnx` (val recall 91.8%, precision 99.4%, FPR 0.44%, порог 0.97).
- `OrthogonalWakeWordDetector` слушает микрофон в idle, при срабатывании вызывает `orchestrator.start_listening()`; флаг `Settings.wake_enabled` (по умолчанию true) включает детектор в sidecar.
- Следующее: живая проверка голосом владельца, запись реальных примеров «Орто» и дообучение/калибровка порога; VAD можно добавить при необходимости.

### Фаза 7 — TTS продакшн
- Рассмотреть установленный локально VoiceStudio (OmniVoice, GPU, локальный API/MCP, `omnivoice\training`) как провайдер TTS; альтернативы — Silero и Piper. Поток-озвучка по предложениям и выбор голоса в настройках.

### Фаза 8 — Порт на Rust
- После стабилизации протокола и сценариев; контракт `protocol.md` не меняется.

## Критерии приёмки основы

- `python -m pytest` — все тесты зелёные.
- Интеграционный тест поднимает sidecar как процесс и проходит цикл `ask` → `opencode.fast_answer` → `state.changed`.
- Документация актуальна и не превышает лимиты (`AGENTS.md` ≤ 5 КБ).
