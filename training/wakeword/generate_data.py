"""Generate a synthetic dataset for the «Орто» wake-word model via SAPI and noise."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import wave
from pathlib import Path

import numpy as np

POSITIVE_PHRASES = ["Орто", "Орто.", "Орто!", "Орто…", "Орто, привет", "Орто, слушай", "Доброе утро, Орто"]
NEGATIVE_PHRASES = [
    "орда",
    "орт",
    "ротор",
    "торт",
    "орден",
    "орёл",
    "город",
    "золото",
    "окно",
    "привет",
    "скажи",
    "пожалуйста",
    "открой",
    "калькулятор",
    "сколько будет",
    "который час",
    "доброе утро",
    "добрый вечер",
    "включи музыку",
    "выключи свет",
    "громкость",
    "новости",
    "погода",
    "напомни",
    "позвони",
    "найди",
    "покажи",
    "работа",
    "проект",
    "компьютер",
    "сообщение",
    "проверка связи",
    "отправь письмо",
    "открой браузер",
    "запусти программу",
    "посчитай",
    "переведи",
    "расскажи",
    "продолжим",
    "дальше",
    "хорошо",
    "спасибо",
    "пожалуй",
    "ортодокс",
    "оператор",
    "автор",
    "мотор",
    "мотор",
    "друг",
    "вдруг",
    "круг",
    "утро",
    "добро",
    "рот",
    "кто",
    "что",
    "это",
    "то",
    "доктор",
    "директор",
    "пароль",
    "портал",
    "форум",
    "дорога",
    "здорово",
    "добрый день",
    "добрый",
    "другое",
    "второй",
    "четвёртый",
    "сорок",
    "восемь",
    "девять",
    "сейчас",
    "сегодня",
    "завтра",
    "минуту",
    "секунду",
    "внимание",
    "проверка",
    "тест",
    "система",
    "голос",
    "голосовой",
    "ассистент",
    "помощник",
    "ответ",
    "вопрос",
    "запрос",
    "команда",
    "настройки",
    "отмена",
    "подтвердить",
    "подтверждение",
    "закрыть",
    "открыть",
    "показать",
    "расскажи пожалуйста",
    "как дела",
    "что нового",
    "который час сейчас",
    "открой окно",
    "закрой окно",
    "включи свет",
    "выключи звук",
    "сделай громче",
    "сделай тише",
    "поставь таймер",
    "напиши сообщение",
    "прочитай вслух",
    "повтори ещё раз",
    "переведи текст",
    "найди в интернете",
    "запусти калькулятор",
    "посчитай два плюс два",
    "сколько времени",
    "какая погода завтра",
]
PS_BATCH = (
    "Add-Type -AssemblyName System.Speech; "
    "$items = Get-Content -Raw -Encoding UTF8 $env:ORTHOGONAL_TTS_BATCH | ConvertFrom-Json; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$ru = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ru*' } | Select-Object -First 1; "
    "if ($ru) { $s.SelectVoice($ru.VoiceInfo.Name) }; "
    "foreach ($item in $items) { "
    "$s.Rate = [int]$item.rate; $s.Volume = [int]$item.volume; "
    "$s.SetOutputToWaveFile($item.path); $s.Speak($item.text); $s.SetOutputToNull() }; "
    "$s.Dispose()"
)
PS_WINRT_BATCH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null
$items = Get-Content -Raw -Encoding UTF8 $env:ORTHOGONAL_TTS_BATCH | ConvertFrom-Json
$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices |
    Where-Object { $_.DisplayName -like ("*" + $env:ORTHOGONAL_TTS_VOICE + "*") } |
    Select-Object -First 1
if (-not $voice) { throw ("Voice not found: " + $env:ORTHOGONAL_TTS_VOICE) }
$synth.Voice = $voice
foreach ($item in $items) {
    $rate = [int]$item.rate * 10
    if ($rate -ge 0) { $rateText = "+" + $rate } else { $rateText = "" + $rate }
    $text = [System.Security.SecurityElement]::Escape([string]$item.text)
    $ssml = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='ru-RU'><prosody rate='" + $rateText + "%'>" + $text + "</prosody></speak>"
    $stream = Await ($synth.SynthesizeSsmlToStreamAsync($ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $size = [uint32]$stream.Size
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    Await ($reader.LoadAsync($size)) ([uint32]) | Out-Null
    $bytes = New-Object byte[] $size
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes([string]$item.path, $bytes)
    $reader.Dispose()
    $stream.Dispose()
}
$synth.Dispose()
"""


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    data = (clipped * 32767.0).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(data)


def synthesize(items: list[dict[str, object]]) -> None:
    payload = Path(os.environ.get("TEMP", ".")) / "orthogonal_wakeword_tts_batch.json"
    payload.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    env = os.environ.copy()
    env["ORTHOGONAL_TTS_BATCH"] = str(payload)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PS_BATCH],
        env=env,
        capture_output=True,
        timeout=300,
        check=False,
    )
    payload.unlink(missing_ok=True)
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"SAPI batch failed: {stderr[-500:]}")


def synthesize_onecore(items: list[dict[str, object]], voice: str) -> None:
    base = Path(os.environ.get("TEMP", "."))
    payload = base / "orthogonal_wakeword_onecore_batch.json"
    script = base / "orthogonal_wakeword_onecore.ps1"
    payload.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    script.write_text(PS_WINRT_BATCH, encoding="utf-8-sig")
    env = os.environ.copy()
    env["ORTHOGONAL_TTS_BATCH"] = str(payload)
    env["ORTHOGONAL_TTS_VOICE"] = voice
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
            ],
            env=env,
            capture_output=True,
            timeout=600,
            check=False,
        )
    finally:
        payload.unlink(missing_ok=True)
        script.unlink(missing_ok=True)
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"OneCore batch failed: {stderr[-500:]}")


def make_noise(directory: Path) -> None:
    rng = np.random.default_rng(42)
    rate = 16000
    for index in range(12):
        seconds = float(rng.uniform(1.5, 3.0))
        count = int(rate * seconds)
        white = rng.standard_normal(count).astype(np.float32)
        kind = index % 4
        if kind == 0:
            signal = white * 0.08
        elif kind == 1:
            pink = np.fft.irfft(np.fft.rfft(white) / np.sqrt(np.arange(1, count // 2 + 2)))
            signal = (pink / (np.max(np.abs(pink)) + 1e-6)) * 0.2
        elif kind == 2:
            t = np.arange(count, dtype=np.float32) / rate
            freq = 200.0 + 80.0 * index
            signal = 0.15 * np.sin(2 * np.pi * freq * t)
        else:
            signal = np.zeros(count, dtype=np.float32)
        write_wav(directory / f"noise_{index:02d}.wav", signal, rate)


def build(out: Path) -> None:
    for name in ("positives", "negatives", "noise"):
        (out / name).mkdir(parents=True, exist_ok=True)
    items: list[dict[str, object]] = []
    positive_index = 0
    for phrase in POSITIVE_PHRASES:
        for rate in (-4, -2, 0, 2, 4):
            for volume in (70, 100):
                path = out / "positives" / f"pos_{positive_index:03d}.wav"
                items.append({"text": phrase, "rate": rate, "volume": volume, "path": str(path)})
                positive_index += 1
    negative_index = 0
    for phrase in NEGATIVE_PHRASES:
        for rate in (-2, 0, 3):
            path = out / "negatives" / f"neg_{negative_index:03d}.wav"
            items.append({"text": phrase, "rate": rate, "volume": 100, "path": str(path)})
            negative_index += 1
    synthesize(items)
    pavel_items: list[dict[str, object]] = []
    pavel_positive = 0
    for phrase in POSITIVE_PHRASES:
        for rate in (-4, -2, 0, 2, 4):
            path = out / "positives" / f"pavel_pos_{pavel_positive:03d}.wav"
            pavel_items.append({"text": phrase, "rate": rate, "volume": 100, "path": str(path)})
            pavel_positive += 1
    pavel_negative = 0
    for phrase in NEGATIVE_PHRASES:
        for rate in (-2, 0, 3):
            path = out / "negatives" / f"pavel_neg_{pavel_negative:03d}.wav"
            pavel_items.append({"text": phrase, "rate": rate, "volume": 100, "path": str(path)})
            pavel_negative += 1
    synthesize_onecore(pavel_items, "Pavel")
    make_noise(out / "noise")
    print(
        f"generated {positive_index + pavel_positive} positives, "
        f"{negative_index + pavel_negative} negatives in {out}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(os.environ.get("TEMP", ".")) / "opencode" / "ww_data",
    )
    args = parser.parse_args()
    build(args.out)


if __name__ == "__main__":
    main()
