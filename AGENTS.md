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
- [2026-12-29] Логи sidecar дублируются в `%APPDATA%\Orthogonal\orthogonal.log` (ротация 1 МБ × 2); TTS по умолчанию Silero `v4_ru` (голос `aidar`, модель кэшируется в `%APPDATA%\Orthogonal\models\silero\`).
<!-- ZONE: DYNAMIC: GOTCHAS: END -->

<!-- ZONE: DYNAMIC: FOCUS: START -->
## Current Focus
- Основа Python готова (95 тестов, aislop 100), плагин OpenCode работает (`/orto`, `/orto-voice`, встроенная страница настроек `Settings → Orthogonal` и `/orto-settings`, `opencode.action` живьём, `ui.confirm` проверен живьём через Windows-диалог, временные action-сессии удаляются); пилюля 252×44 в покое и 360×128 в активных состояниях с пятью анимациями (`pill_animation`), перетаскиванием, сохранением позиции, плавными переходами и реакцией на голос/озвучку; внешние OpenAI-совместимые провайдеры для быстрых ответов готовы; TTS по умолчанию — Silero `v4_ru` (голос `aidar`, живая озвучка проверена); wake word «Орто»: ONNX-модель обучена на синтетике и реальных записях владельца (32/33/2), порог `0.985`, RMS-гейт `min_rms=0.003`, 3 последовательных срабатывания; живой голос подтверждён (31/32 на записях, 0/33 негативов, 0/2 фона); после пробуждения запись сама завершается после ~2 с паузы, расшифровка снимка стартует уже во время паузы, после ответа прослушивание включается снова для продолжения диалога; перед долгим ответом/action модель сама генерирует и озвучивает короткую промежуточную фразу, если ответ ещё не готов; инструкция — `docs/wakeword-recording.md`; старт продолжения — `docs/progress.md`. Следующее: живая проверка непрерывного диалога и промежуточных фраз, голос Silero/VoiceStudio, Rust.
<!-- ZONE: DYNAMIC: FOCUS: END -->
