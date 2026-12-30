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
- Основа Python готова (161 тест, aislop 100), OpenCode-action только по явному упоминанию OpenCode; локальный **Ternary Bonsai 2B** (`bonsai.py`, `local_agent.py`, `tool_schemas.py`, llama-server :8099, Q2_0 + vision mmproj) вызывает инструменты Орто через tool-loop (таймеры/поиск/окна/буфер/DeskDive); `run_local_agent` переспрашивает инструмент при текстовом ответе на действие/DeskDive и блокирует повторные вызовы; DeskDive (`deskdive.py`, `deskdive_tools.py`; `desktop_observe` safe, `desktop_act` подтверждается только для type/key) принадлежит sidecar, выбран по умолчанию для работы с программами/окнами, сам фокусирует нужное окно (включая Zen Browser), отдаёт ROI-скриншот активного окна в Bonsai (image_url) и до 150 узлов, не озвучивает сырой JSON, валидирует id узлов и предупреждает при пустом дереве окна; быстрые действия без LLM (`fast_actions.py`, `reminders.py`); голос: пауза 1.2 с, snapshot 0.25 с, таймаут ожидания речи 8/10 с, barge-in останавливает TTS, `trim` сохраняет речь и слушает без перезапуска микрофона; плагин OpenCode удалён из ветки, `python -m orthogonal` запускает standalone; пилюля 252×44/360×128; TTS Silero v4_ru/v5_6_ru (`aidar`, нормализация чисел/латиницы); wake word: ONNX на 34/41/3 записях, рабочий порог 0.92, 5 срабатываний (50 мс), 34/34 позитивов, 40/41 негативов, 0/485 синтетики; standalone-ветка `standalone-tinyasr`: `python -m orthogonal standalone` без OpenCode на TinyASR (audio.cpp CLI, `orthogonal/stt/tinyasr.py`) + Bonsai, см. `docs/standalone.md`; старт — `docs/progress.md`. Следующее: новые записи голоса и дообучение wake word (ложное «сервер порт»), живая проверка barge-in/DeskDive, Rust.
<!-- ZONE: DYNAMIC: FOCUS: END -->
