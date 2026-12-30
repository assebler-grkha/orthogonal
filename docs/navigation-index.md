# Detailed Navigation & Symbol Index

> Документ детального роутинга по проекту. Загружается агентом только при необходимости глубокого поиска по кодовой базе (сохраняет контекст `AGENTS.md` компактным).

## Карта модулей и ответственности

| Модуль / Каталог | Назначение | Ключевые файлы / Символы |
|---|---|---|
| `orthogonal/__main__.py` | Точка входа sidecar, stdio-сервер | `main`, `serve_stdio` |
| `orthogonal/config.py` | Настройки JSON + валидация | `Settings`, `load_settings`, `save_settings`, `update_settings`, `default_config_path` |
| `orthogonal/protocol.py` | JSON-RPC 2.0 сообщения и коды ошибок | `RpcError`, `request`, `notification`, `response`, `error_response` |
| `orthogonal/rpc.py` | Двусторонний JSON-RPC peer и транспорты | `JsonRpcPeer`, `StdioTransport`, `StreamTransport`, `Transport` |
| `orthogonal/state.py` | Фазы и снимок состояния для пилюли | `Phase`, `State`, `snapshot` |
| `orthogonal/memory.py` | Память последних 5 реплик | `ConversationMemory`, `Message` |
| `orthogonal/router.py` | Эвристики fast/action | `decide_route`, `mentions_opencode` (action только по явному упоминанию OpenCode; DeskDive остаётся в fast) |
| `orthogonal/bridge.py` | Вызовы плагина OpenCode | `RpcBridge` (`fast_answer`, `run_action`, `confirm`, `resolve_confirm`) |
| `orthogonal/orchestrator.py`, `speech_capture.py`, `listening.py` | Пайплайн listen→STT→route→answer→TTS; автозавершение по паузе 1.2 с, barge-in во время озвучки, непрерывный диалог и промежуточные статусы | `Orchestrator` (`ask`, `start_listening`, `stop_listening`, `toggle_listening`, `cancel`, `call_tool`, `_run_turn`, `_speak_streaming`, `_watch_barge_in`); `SpeechCapture` (`start`, `stop`, `activity`, `set_speech_rms`, `reset`, `trim`, `write_wav`); `ListeningMixin` (`_open_capture`, `_start_auto_capture`, `_monitor_listening`, `_begin_snapshot`; таймаут ожидания речи 8 с первичный / 10 с продолжение) |
| `orthogonal/hotkey.py` | Глобальный push-to-talk хоткей Windows | `parse_hotkey`, `HotkeyListener` (RegisterHotKey + message loop в daemon-потоке) |
| `orthogonal/notifier.py` | Статусы и ответы в Windows-тостах | `WindowsToastNotifier` (PowerShell/WinRT, очередь в daemon-потоке), `StateNotifications` (фазы → «Слушаю…», «Думаю…», ответ, ошибка); фолбэк, когда пилюля отключена |
| `orthogonal/pill.py`, `pill_win32.py`, `pill_input.py` | Always-on-top пилюля Windows (ctypes layered window, перетаскивание, кнопки, сохранение позиции) | `PillWindow`, `build_pill`, `load_position`/`save_position` (`pill_state.json` рядом с конфигом, клэмп по виртуальному экрану); `pill_input`: `PillInputMixin` (`_wndproc`, `WM_NCHITTEST`, drag/click); `pill_win32`: структуры/константы Win32, `_load_api` |
| `orthogonal/pill_render.py`, `pill_views.py`, `pill_theme.py`, `pill_transition.py` | Отрисовка пилюли (Pillow): idle/busy/answer, раскрытая запись, палитра/шрифты, плавные переходы и crossfade | `PillRenderer`, `PillViewsMixin`, `PillTransitionMixin` (`TRANSITION_SECONDS = 0.26`), `_shell`, `_fade_layer` |
| `orthogonal/audio_level.py` | Громкость микрофона и озвучки для реакции анимаций | `MicLevelMonitor` (sounddevice.InputStream в фазе listening, сглаживание), `normalize_level`, `wav_envelope` (SAPI WAV → уровни), `publish_output_envelope`/`output_level`/`clear_output_envelope` (громкость speaking) |
| `orthogonal/pill_animation.py` | Геометрия пяти анимаций | `line_waves`, `dot_wave` (55×5), `border_segments`, `sonar_rings`, `orb_particles`, `rounded_rect_points` |
| `orthogonal/providers.py` | OpenAI-совместимые провайдеры и tool-calling | `SYSTEM_PROMPT`, `build_messages`, `find_provider`, `chat_url`, `chat_completion`, `chat_completion_message`, `extract_tool_calls`, `parse_tool_call`, `progress_prompt`, `build_progress_messages`, `clean_progress_phrase` |
| `orthogonal/bonsai.py`, `orthogonal/local_agent.py`, `orthogonal/tool_schemas.py` | Локальный Ternary Bonsai 2B и tool-loop Орто | `BonsaiServer` (health, запуск `llama-server` на 8099 с моделью/ммproj, stop); `run_local_agent` (цикл до 5 tool-call раундов, `timer`/`web_search`, `call_tool`, повторная просьба вызвать инструмент на явный DeskDive/действие, защита от повторного одинакового вызова); `build_tool_schemas` (JSON-схемы инструментов) |
| `orthogonal/progress.py` | Промежуточные озвучиваемые статусы от модели во время долгих ответов/action | `await_with_progress`, `_generate`, `_speak` |
| `orthogonal/fast_actions.py` | Быстрые детерминированные действия без LLM | `FastAction`, `parse_fast_action` (медиа/громкость, URL и сайты, папки/пути, приложения, `type_text`, время/дата, окна, блокировка/скриншот/буфер, поиск в интернете, напоминания) |
| `orthogonal/settings_server.py`, `settings_page.html` | HTTP API настроек для встроенной GUI-страницы OpenCode (и fallback-страницы) | `SettingsWebService` (порт 17633, заголовок `X-Orthogonal-Client`), `public_settings`, `merge_providers`, `/settings`, `/api/settings` |
| `.opencode/plugins/orthogonal/plugin.toml`, `gui.js`, `gui_options.js`, `gui_card.js` | GUI-плагин OpenCode Desktop: страница настроек в Settings, команда `/orto-settings` | `AddSettingsPage` (`id: orthogonal`), `SettingsList`/`SettingsRow`, поля/селекты/переключатели, провайдеры; `Http.FetchAsync` к `127.0.0.1:17633` |
| `orthogonal/standalone.py` | Standalone-сборка без OpenCode | `SilentPeer`, `StandaloneBridge`, `prepare_standalone_settings`, `build_standalone_server`, `run_standalone`; точка входа `python -m orthogonal standalone`, инструкция `docs/standalone.md` |
| `orthogonal/server.py` | RPC-методы плагина | `OrthogonalServer` (`get_state`, `ask`, `set_settings`, `settings.open`, `tool.call`…); `_apply_settings_patch` обновляет TTS/хоткей/пилюлю; `_emit_state` шлёт `state.changed` |
| `orthogonal/stt/` | STT-провайдеры | `hex.py`: `HexStt`, `CommandResult`, `run_subprocess`; `tinyasr.py`: `TinyAsrStt`, `parse_tinyasr_output`, `find_tinyasr_model`, `find_audiocpp_cli`; `base.py`: `SttProvider` |
| `orthogonal/tts/` | TTS-провайдеры и реестр | `registry.py`: `register_tts`, `build_tts`; `silero.py`: `SileroTts` (`v4_ru`/`v5_6_ru`, голос `aidar`, кэш PT, `warmup`, нормализация текста, v5-флаги ударений); `russian.py`: `normalize_for_silero`, `number_to_words` (числа/проценты/валюты/латиница/символы); `sapi.py`: `SapiTts`; `piper.py`: `PiperTts`; `text.py`: `clean_for_speech`, `split_for_speech` |
| `orthogonal/tools/` | Инструменты и подтверждения | `registry.py`: `ToolRegistry`, `ToolSpec`; `windows.py`: `register_windows_tools`, `resolve_app` (`open_url`, `open_path`, `open_app`, `media_key` steps, `type_text`); `desktop.py`: `register_desktop_tools` (`window_control`, `window_close`, `screenshot`, `lock_screen`, `clipboard_get`, `clipboard_clear`, `time_date`); `../deskdive.py`: `DeskDiveClient`, `find_deskdive`; `../deskdive_tools.py`: `register_deskdive_tools` (`desktop_observe` safe, `desktop_act` dangerous; валидация id узлов, предупреждение при пустом семантическом дереве окна) |
| `orthogonal/listening.py`, `orthogonal/reminders.py` | Захват речи для голосового ввода; фоновые таймеры/напоминания | `ListeningMixin` (`_start_auto_capture`, `_monitor_listening`, snapshot-расшифровка, `_cancel_capture`), `ReminderManager` и `announce_reminder` (озвучивание и показ в пилюле) |
| `orthogonal/wakeword/` | Детектор «Орто» и модель | `base.py`: `WakeWordDetector`, `NullWakeWordDetector`; `features.py`: log-mel 32×40; `model.py`: `WakeWordModel` (ONNX); `detector.py`: `OrthogonalWakeWordDetector` (блок 50 мс, RMS-гейт `min_rms=0.003` (ниже `0.006` — порог уверенности `0.98`), 5 последовательных срабатываний, сохранение события в `wake_events/`); `ortho_wakeword.onnx` + `.json` (мета/рабочий порог `0.92`) |
| `training/wakeword/` | Генерация синтетики и обучение wake word | `generate_data.py` (SAPI Irina + OneCore Pavel + шум), `train_model.py` (CNN PyTorch → ONNX, `--real` подмешивает реальные записи и фоновый шум), `report.json` (метрики на 0.985 + `runtime_threshold: 0.92`), `real/` (34 позитива / 41 негатив / 3 фона владельца; `excluded/` вне обучения; см. `docs/wakeword-recording.md`) |
| `.opencode/plugins/orthogonal/` | Плагин OpenCode | `index.ts`: запуск sidecar через `pythonw`, `/orto <вопрос>`, `/orto-voice`, `opencode.fast_answer`, `opencode.action` (служебная сессия: `session.create` → `prompt` → `wait` → `context`, затем `session.remove`/архив), `ui.confirm` через topmost Windows-диалог; `plugin.toml` + `gui.js`/`gui_options.js`/`gui_card.js`: встроенная страница настроек OpenCode Desktop (`Settings → Orthogonal`, `/orto-settings`); `helpers.ts` — модель, промпты, разбор ответа |
| `.opencode/opencode.json` | Проектная конфигурация OpenCode | Удалён: DeskDive MCP перенесён в sidecar (`orthogonal/deskdive.py`), чтобы не конфликтовать за `runtime.lock` |
| `tests/` | Unit + интеграционный stdio | `test_server.py`, `test_rpc.py`, `test_bridge.py`, `test_hex.py`, `test_hotkey.py`, `test_notifier.py`, `test_audio_level.py`, `test_pill_animation.py`, `test_pill_position.py`, `test_pill_render.py`, `test_providers.py`, `test_settings_server.py`, `test_wakeword.py`, `test_fast_actions.py`, `test_tools.py`, `test_tts.py`, `test_russian.py`, `test_router.py`, `test_memory.py`, `test_config.py`, `test_orchestrator.py`, `test_bonsai.py`, `test_deskdive.py`, `test_tinyasr.py`, `test_standalone.py`; фикстуры `tests/fixtures/wakeword/` |
| `docs/` | Спека, архитектура, протокол, план, ADR | `specs/orthogonal-v1.md`, `architecture/overview.md`, `architecture/protocol.md`, `plans/0001-python-foundation.md` |

## Ключевые контракты

- `docs/progress.md` — точка продолжения: что готово, что не проверено, следующие шаги.
- `docs/wakeword-recording.md` — как владельцу записать свои примеры «Орто» для дообучения.
- `docs/architecture/protocol.md` — JSON-RPC методы `get_state`, `ask`, `start_listening`, `stop_listening`, `cancel`, `confirm_response`, `tool.call`, `settings.open`, `shutdown`, `ping`; обратные `opencode.fast_answer`, `opencode.action`, `ui.confirm`; уведомления `ready`, `state.changed`.
- `Settings` (`orthogonal/config.py`) — единственный источник настроек; поля: `mode`, `wake_word`, `wake_enabled`, `hotkey`, `hex_path`, `speak`, `notify`, `tts_provider`, `tts_voice`, `tts_rate`, `piper_path`, `piper_model`, `silero_model`, `silero_voice`, `confirm_mode`, `pill_animation`, `active_provider`, `providers`, `conversation_limit`, `log_level`.
- `ToolSpec.risk` / `risk_fn`: `safe` | `dangerous` (динамическая оценка по аргументам через `effective_risk`), политика `confirm_mode`: `all` | `dangerous` | `never`; `desktop_act` подтверждается только для `type`/`key`.

## Рекомендации для агентов

1. Для детального исследования используйте `codebase-memory-mcp` (`codebase-memory-mcp_search_graph`, `codebase-memory-mcp_trace_path`).
2. При добавлении подсистем вносите их в таблицу выше.
3. stdout sidecar — только JSON-RPC; отладка — через stderr.
