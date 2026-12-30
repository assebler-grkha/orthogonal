<!-- ZONE: IMMUTABLE: START -->
# Project Rules: Orthogonal

Inherits: global user_rules (3-Tier Search, deja, No Greedy Reads, context-mode, YAGNI, Aislop)

## Project Stack & Constraints
- Stack: Python 3.11+ sidecar (stdlib first); OpenCode plugin (Node/TS) next phase; Rust port later.
- Constraints: Strict typing, standard library first, no any; line-range reads on files > 100 lines or > 16 KB; targeted edits only.
- Debt Markers: Mark all temporary mocks, stubs, and hardcode with 'AGENT:MOCK', 'AGENT:STUB', 'AGENT:HARDCODE'. Unmarked debt fails 'aislop_aislop_scan'.
<!-- ZONE: IMMUTABLE: END -->

<!-- ZONE: INDEX_POINTERS: START -->
## Deep Routing & Indexes
- Detailed Symbol & File Map: [docs/navigation-index.md](docs/navigation-index.md)
- Operational Notes & Decisions: [docs/notes-index.md](docs/notes-index.md)
- Spec: [docs/specs/orthogonal-v1.md](docs/specs/orthogonal-v1.md)
- Protocol: [docs/architecture/protocol.md](docs/architecture/protocol.md)
- Plan: [docs/plans/0001-python-foundation.md](docs/plans/0001-python-foundation.md)
- Progress / Handoff: [docs/progress.md](docs/progress.md)
- Debt Registry Query: `rg "AGENT:(MOCK|STUB|HARDCODE)"`
- AgentDB Domain: `Orthogonal` (query via agentdb_agentdb_search with project filter)
<!-- ZONE: INDEX_POINTERS: END -->

<!-- ZONE: DYNAMIC: NAVIGATION: START -->
## Core Entry Points (Top 5-8)
- Entrypoint: `orthogonal/__main__.py` (`python -m orthogonal serve`, JSON-RPC stdio)
- Settings: `orthogonal/config.py` (`Settings`, `ORTHOGONAL_CONFIG`)
- Pipeline: `orthogonal/orchestrator.py`, `orthogonal/router.py`, `orthogonal/state.py`
- RPC: `orthogonal/rpc.py`, `orthogonal/server.py`, `orthogonal/protocol.py`
- Adapters: `orthogonal/stt/` (Hex), `orthogonal/tts/`, `orthogonal/tools/`, `orthogonal/wakeword/`
- Tests: `tests/` (`python -m pytest`)
<!-- ZONE: DYNAMIC: NAVIGATION: END -->

<!-- ZONE: DYNAMIC: GOTCHAS: START -->
## Project Gotchas (Max 5, FIFO Rotation)
- [2026-12-29] stdout sidecar — только JSON-RPC (строка = JSON); логи и ошибки — в stderr.
- [2026-12-29] Тесты: `python -m pytest`; интеграционный тест сам поднимает `python -m orthogonal serve`.
- [2026-12-29] Hex CLI: `dictation stop --print --json`, exit 4 = no-speech; `transcribe <file> --json`.
- [2026-12-29] На Windows процесс завершается через `os._exit` (daemon stdin-reader блокируется при финализации).
- [2026-12-29] Логи sidecar дублируются в `%APPDATA%\Orthogonal\orthogonal.log` (ротация 1 МБ × 2); TTS Silero: по умолчанию `v4_ru`, также поддержан `v5_6_ru`; модели кэшируются в `%APPDATA%\Orthogonal\models\silero\`.
<!-- ZONE: DYNAMIC: GOTCHAS: END -->

<!-- ZONE: DYNAMIC: FOCUS: START -->
## Current Focus
- Основа Python готова (129 тестов, aislop 100), OpenCode-action только по явному упоминанию OpenCode/DeskDive; локальный провайдер **Ternary Bonsai 2B** (`orthogonal/bonsai.py`, `local_agent.py`, `tool_schemas.py`, `llama-server` на порту 8099, модель `Q2_0` + vision mmproj) активен в конфиге и умеет вызывать инструменты Орто через tool-loop, включая таймеры/поиск/окна/буфер; быстрые действия без LLM в `orthogonal/fast_actions.py` (громкость/медиа, сайты/папки/приложения, `type_text` с подтверждением, время/дата, окна, блокировка/скриншот/буфер, поиск, таймеры/напоминания через `reminders.py`; `listening.py` вынесен из оркестратора); DeskDive MCP подключён проектно в `.opencode/opencode.json` (`desktop_observe` проверен, `desktop_act` — после настройки провайдера/проверки); плагин OpenCode работает (`/orto`, `/orto-voice`, настройки `Settings → Orthogonal`, `ui.confirm` живьём); пилюля 252×44/360×128 с пятью анимациями; внешние OpenAI-совместимые провайдеры готовы; TTS — Silero `v4_ru` по умолчанию или `v5_6_ru` на пробе (`aidar`), нормализация цифр/процентов/символов/латиницы (`orthogonal/tts/russian.py`); wake word «Орто»: модель на синтетике + реальных записях (32/33/2), порог `0.985`, `min_rms=0.003`, 5 срабатываний (блок 50 мс), автозавершение по паузе 2 с, непрерывный диалог после ответа с таймаутом 10 с без речи, сохранение аудио триггеров в `%APPDATA%\Orthogonal\wake_events\`; промежуточная фраза генерируется моделью; инструкция — `docs/wakeword-recording.md`; старт продолжения — `docs/progress.md`. Следующее: vision/DeskDive через Bonsai, разбор сохранённых ложных срабатываний и дообучение, голос Silero/VoiceStudio, Rust.
<!-- ZONE: DYNAMIC: FOCUS: END -->
