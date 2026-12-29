from __future__ import annotations

from orthogonal.audio_level import MicLevelMonitor, normalize_level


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
