# Real voice recordings

Положи сюда локальные записи для дообучения wake word «Орто»:

- `positives/*.wav` — только «Орто» и короткие фразы, начинающиеся с «Орто»;
- `negatives/*.wav` — слова и фразы без «Орто»;
- `background/*.wav` — фон комнаты без речи.

Подробная инструкция: [docs/wakeword-recording.md](../../../docs/wakeword-recording.md).

Файлы `.wav` в подпапках не коммитятся в Git. Папки создадутся при записи.
