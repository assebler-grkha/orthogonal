# Orthogonal

Голосовой sidecar-ассистент для OpenCode Desktop (Windows): wake word **«Орто»** + хоткей → Hex STT → быстрый ответ модели или действие через служебную сессию OpenCode → локальный TTS (Silero / Piper / SAPI) → компактная пилюля-виджет.

Ветка `standalone-tinyasr`: standalone-сборка **без OpenCode** — TinyASR (GGUF через audio.cpp) + локальный Bonsai; плагин OpenCode из ветки удалён. См. [docs/standalone.md](docs/standalone.md), запуск `python -m orthogonal` (или `python -m orthogonal standalone`).

Связанные документы:
- [Спека v1](docs/specs/orthogonal-v1.md)
- [Архитектура](docs/architecture/overview.md)
- [Протокол плагин ↔ sidecar](docs/architecture/protocol.md)
- [План основы на Python](docs/plans/0001-python-foundation.md)
- [ADR 0002: архитектура](docs/decisions/0002-orthogonal-architecture.md)
- [Навигационный индекс](docs/navigation-index.md)
- [Прогресс и точка продолжения](docs/progress.md)

## Технологический стек

| Слой | Технологии |
|---|---|
| **Sidecar (сейчас)** | Python 3.11+, stdlib (`asyncio`, `dataclasses`, `json`), pytest |
| **Плагин OpenCode (следующая фаза)** | Node/TypeScript, OpenCode Desktop plugin API |
| **STT** | Hex CLI (`hex dictation start/stop --print`, `hex transcribe <file> --json`) |
| **TTS** | SAPI (работает), Piper (адаптер), Silero (заглушка до установки модели), pluggable-реестр |
| **Порт позже** | Rust (контракт `docs/architecture/protocol.md` не меняется) |
| **Качество кода** | Ruff, `aislop_aislop_scan` |

## Быстрый старт

```bash
python -m pip install -e ".[test]"
python -m pytest
python -m orthogonal
```

`orthogonal` (или `orthogonal standalone`) запускает standalone-ассистента без OpenCode: wake word/хоткей, TinyASR, Bonsai, Silero TTS, пилюля, DeskDive и локальные инструменты. `orthogonal serve` оставлен только как legacy JSON-RPC для тестов протокола.
Настройки по умолчанию — `%APPDATA%\Orthogonal\config.json`, override: переменная `ORTHOGONAL_CONFIG`.

## Основные команды

```bash
python -m pytest            # тесты
ruff check .                # линтер
python -m orthogonal        # standalone-ассистент (TinyASR + Bonsai)
```

## Структура

```
orthogonal/          # Python sidecar: rpc, config, orchestrator, router, stt, tts, tools, wakeword
tests/               # pytest
docs/                # спека, архитектура, протокол, план, ADR
```

## Статус

- Ветка standalone: голосовой ассистент без OpenCode на TinyASR (audio.cpp CLI) и локальном Bonsai; плагин OpenCode удалён.
- В ветке сохранены wake word «Орто», Silero TTS, пилюля, DeskDive, быстрые действия, напоминания и локальные инструменты; `orthogonal serve` — только legacy для тестов.
- Впереди: живая проверка полного голосового цикла standalone, порт на Rust.
