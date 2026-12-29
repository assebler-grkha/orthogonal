# Архитектура Orthogonal

## Назначение

Orthogonal — голосовой sidecar-ассистент для OpenCode Desktop на Windows.
Sidecar (Python, позже Rust) ведёт голосовой пайплайн и локальные инструменты; плагин OpenCode связывает его с моделями, служебными сессиями, MCP/плагинами и рисует капсулу-пилюлю.
Hex CLI используется только как провайдер STT.

## Компоненты

```mermaid
flowchart LR
    User[Пользователь] -->|"«Орто» / хоткей"| Sidecar
    subgraph Sidecar["Orthogonal sidecar (Python)"]
        Wake[Wake word / VAD]
        Orch[Оркестратор + роутер]
        STT[STT: Hex CLI]
        TTS[TTS: Silero / Piper / SAPI]
        Tools[Windows-инструменты + гейт подтверждений]
        Mem[Память: 5 реплик]
    end
    subgraph Plugin["Плагин OpenCode"]
        RPC[JSON-RPC stdio мост]
        UI[Пилюля + настройки + команды]
        Bridge[Быстрый вызов модели / служебная сессия]
    end
    Orch --> STT
    Orch --> TTS
    Orch --> Tools
    Orch --> Mem
    Wake --> Orch
    RPC <-->|JSON-RPC 2.0 stdio| Sidecar
    Bridge --> RPC
    UI --> RPC
    Bridge --> OpenCode[Ядро OpenCode: модели, MCP, плагины]
    STT --> Hex[Hex CLI]
```

## Потоки данных

1. **Активация:** wake word «Орто» или хоткей → sidecar начинает запись (`listening`).
2. **STT:** отпускание хоткея / конец фразы → Hex CLI возвращает текст (`transcribing`).
3. **Роутер:** `fast` (короткий вопрос) или `action` (действие/инструменты/MCP).
4. **Быстрый контур:** sidecar вызывает у плагина `opencode.fast_answer` — модель OpenCode без сессии и инструментов (`thinking`).
5. **Контур действий:** sidecar вызывает `opencode.action` — плагин поднимает служебную сессию OpenCode в глобальном контексте с MCP/плагинами (`acting`).
6. **Ответ:** запись в память (5 реплик), очистка markdown, TTS (`speaking`), обновление пилюли (`idle`).
7. **Ошибка/отмена:** `error`/`idle`, озвучка ошибки (если включено).

## Карта каталогов

```
/
├── orthogonal/          # Python-пакет sidecar
│   ├── __main__.py      # Точка входа: python -m orthogonal serve
│   ├── config.py        # Настройки (JSON, ORTHOGONAL_CONFIG)
│   ├── protocol.py      # JSON-RPC 2.0 сообщения и ошибки
│   ├── rpc.py           # Двусторонний JSON-RPC peer поверх транспорта
│   ├── state.py         # Состояние/фазы для пилюли
│   ├── memory.py        # Память последних 5 реплик
│   ├── router.py        # Эвристики fast/action
│   ├── orchestrator.py  # Голосовой пайплайн и ходы
│   ├── server.py        # RPC-сервер для плагина OpenCode
│   ├── stt/             # STT-провайдеры (Hex CLI)
│   ├── tts/             # TTS-провайдеры (SAPI, Piper, Silero)
│   ├── tools/           # Локальные инструменты Windows + подтверждения
│   └── wakeword/        # Интерфейс детектора wake word «Орто»
├── tests/               # pytest: unit + интеграционный stdio-тест
├── docs/                # Спека, архитектура, протокол, план, ADR
└── pyproject.toml
```

## Принципы

- Ядро sidecar — stdlib Python 3.11+ (asyncio, dataclasses, json); тяжёлые зависимости (torch/ONNX/audio) — опциональные extras.
- Протокол плагин ↔ sidecar — единственная граница; перенос на Rust не меняет контракт.
- stdout sidecar — только JSON-RPC; логи идут в stderr.
- Все инструменты имеют уровень риска; подтверждение — по настройке.
