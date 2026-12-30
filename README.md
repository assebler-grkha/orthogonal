# Orthogonal

Голосовой sidecar-ассистент для OpenCode Desktop (Windows): wake word **«Орто»** + хоткей → Hex STT → быстрый ответ модели или действие через служебную сессию OpenCode → локальный TTS (Silero / Piper / SAPI) → компактная пилюля-виджет.

Есть отдельная standalone-ветка `standalone-tinyasr`: без OpenCode, с TinyASR (GGUF через audio.cpp) и локальным Bonsai — см. [docs/standalone.md](docs/standalone.md), запуск `python -m orthogonal standalone`.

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
python -m orthogonal serve
```

`orthogonal serve` запускает JSON-RPC 2.0 сервер по stdio (по одному JSON-сообщению на строку; логи — в stderr).
Настройки по умолчанию — `%APPDATA%\Orthogonal\config.json`, override: переменная `ORTHOGONAL_CONFIG`.

## Основные команды

```bash
python -m pytest            # тесты (unit + интеграционный stdio)
ruff check .                # линт
python -m orthogonal serve  # sidecar (JSON-RPC stdio)
python -m orthogonal standalone  # отдельный режим без OpenCode (TinyASR + Bonsai)
```

## Структура

```
orthogonal/          # Python sidecar: rpc, config, orchestrator, router, stt, tts, tools, wakeword
tests/               # pytest
docs/                # спека, архитектура, протокол, план, ADR
```

## Статус

- Готова основа Python: JSON-RPC stdio, пайплайн ask/listen/cancel, Hex STT адаптер, TTS-реестр (SAPI/Piper/Silero-stub), Windows-инструменты с гейтом подтверждений, память 5 реплик.
- Впереди: плагин OpenCode (пилюля + мост), обучение wake word «Орто» на GPU, установка Silero/Piper, порт на Rust.
