from __future__ import annotations

import math
import struct
import wave

from orthogonal.audio_level import (
    MicLevelMonitor,
    clear_output_envelope,
    normalize_level,
    output_level,
    publish_output_envelope,
    wav_envelope,
)


def test_normalize_level_has_noise_floor_and_clamps() -> None:
    assert normalize_level(0.0) == 0.0
    assert normalize_level(0.004) == 0.0
    assert 0.0 < normalize_level(0.03) < 1.0
    assert normalize_level(0.5) == 1.0


def test_monitor_level_smooths_attack_and_decay() -> None:
    monitor = MicLevelMonitor()
    assert monitor.level() == 0.0
    monitor._feed_rms(0.08)
    first = monitor.level()
    assert first > 0.5
    monitor._feed_rms(0.0)
    second = monitor.level()
    assert 0.0 < second < first
    for _ in range(30):
        monitor._feed_rms(0.0)
    assert monitor.level() < 0.01
    monitor.stop()
    assert monitor.level() == 0.0


def test_wav_envelope_reads_loudness_and_duration(tmp_path) -> None:
    path = tmp_path / "speech.wav"
    rate = 1000
    samples = [int(12000 * math.sin(i * 0.3)) for i in range(500)] + [0] * 500
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(struct.pack("<h", value) for value in samples))
    levels, duration = wav_envelope(str(path), hop_seconds=0.05)
    assert duration == 1.0
    assert levels[0] > 0.5
    assert levels[-1] < 0.1


def test_output_envelope_tracks_levels_and_clears() -> None:
    clear_output_envelope()
    assert output_level() == 0.0
    publish_output_envelope([0.9] * 20)
    assert output_level() > 0.5
    clear_output_envelope()
    assert output_level() == 0.0
