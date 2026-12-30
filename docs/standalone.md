# Standalone-сборка (без OpenCode, TinyASR + Bonsai)

Отдельная ветка `standalone-tinyasr`: тот же Python-рантайм Orthogonal, но **без плагина и RPC OpenCode**. Плагин `.opencode/plugins/orthogonal` из ветки удалён; подкоманда `serve` оставлена только для legacy-тестов протокола.

## Запуск

```bash
python -m orthogonal
# или явно:
python -m orthogonal standalone
# или после pip install -e .:
orthogonal-standalone
```

Что используется:

- **STT:** TinyASR GGUF (`tinyasr-en-ru-uk-q4_0.gguf`) через `audiocpp_cli.exe` из audio.cpp (не Hex).
- **LLM:** локальный Bonsai (`ternary-bonsai-2-2b`); если в конфиге выбран `opencode`, standalone автоматически переключает провайдера на Bonsai и при необходимости поднимает `llama-server` на `127.0.0.1:8099`.
- **Голос/UI:** wake word «Орто», хоткей, Silero TTS, пилюля, DeskDive, быстрые действия и напоминания — как в обычной версии.
- **Подтверждения:** нативные Windows MessageBoxW вместо плагина OpenCode.
- **OpenCode action:** недоступен; при явном упоминании OpenCode ассистент сообщает об этом. Плагин OpenCode в ветке отсутствует.

## Требования и пути

1. TinyASR GGUF:
   - `%USERPROFILE%\Downloads\tinyasr-en-ru-uk-q4_0.gguf` (по умолчанию), или
   - `setting tinyasr_model` / env `ORTHOGONAL_TINYASR_MODEL`, или
   - `%APPDATA%\Orthogonal\models\tinyasr\tinyasr-en-ru-uk-q4_0.gguf`.

2. audio.cpp CLI:
   - `%APPDATA%\Orthogonal\runtime\audiocpp\audiocpp_cli.exe` (уже установлено локально), или
   - `setting tinyasr_cli` / env `ORTHOGONAL_AUDIOCPP_CLI`, или `audiocpp_cli.exe` в `PATH`.

   Скачать runtime (Windows CPU portable):
   ```powershell
   $dir = "$env:APPDATA\Orthogonal\runtime\audiocpp"
   New-Item -ItemType Directory -Force $dir | Out-Null
   Invoke-WebRequest "https://github.com/0xShug0/audio.cpp/releases/download/v0.9.10-preview/audio-v0.9.10-preview-bin-windows-x64-cpu-portable.zip" -OutFile "$dir\audiocpp.zip"
   Expand-Archive -Force "$dir\audiocpp.zip" $dir
   ```
   Версия runtime может быть новее; подойдёт любой release audio.cpp с поддержкой `tinyasr`.

3. Настройки (`%APPDATA%\Orthogonal\config.json`; override `ORTHOGONAL_CONFIG`):
   - `tinyasr_language`: `ru` (пак en-ru-uk также знает `en`, `uk`),
   - `tinyasr_backend`: `cpu`,
   - `tinyasr_threads`: `4`,
   - `active_provider`: `bonsai`, провайдер Bonsai добавляется автоматически при отсутствии.

## Проверка TinyASR вручную

```powershell
& "$env:APPDATA\Orthogonal\runtime\audiocpp\audiocpp_cli.exe" `
  --task asr --family tinyasr `
  --model "$env:USERPROFILE\Downloads\tinyasr-en-ru-uk-q4_0.gguf" `
  --backend cpu --threads 4 --audio speech.wav --language ru
```

В stdout будет строка `text_output=...` (плюс сегменты); сервис `TinyAsrStt` разбирает её и возвращает текст.

## Важно

- Не запускайте standalone одновременно с sidecar OpenCode-плагина: они делят глобальный хоткей, микрофон/wake word и порт Bonsai. Для standalone закройте OpenCode или отключите плагин Orthogonal.
- Ограничение TinyASR: один язык на запрос (по умолчанию `ru`), максимальный span ~20 с; audio.cpp сам приводит входной WAV к 16 кГц mono.
- Лицензия весов TinyASR — GPL-3.0-or-later; audio.cpp — Apache-2.0.
