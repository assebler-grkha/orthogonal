from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from orthogonal.wakeword.detector import OrthogonalWakeWordDetector
from orthogonal.wakeword.features import FEATURE_SIZE, WINDOW_SAMPLES, window_features
from orthogonal.wakeword.model import WakeWordModel

FIXTURES = Path(__file__).parent / "fixtures" / "wakeword"


def _read(name: str) -> np.ndarray:
    with wave.open(str(FIXTURES / name), "rb") as wav:
        raw = wav.readframes(wav.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def test_window_features_shape_and_variation() -> None:
    zeros = window_features(np.zeros(WINDOW_SAMPLES, dtype=np.float32))
    sine = window_features(np.sin(np.linspace(0, 50, WINDOW_SAMPLES)).astype(np.float32))
    assert zeros.shape == (FEATURE_SIZE,)
    assert sine.shape == (FEATURE_SIZE,)
    assert np.isfinite(sine).all()
    assert not np.allclose(sine, zeros)


def test_wake_model_detects_ortho_and_rejects_other_speech() -> None:
    model = WakeWordModel()
    positive = _read("pos_ortho.wav")[:WINDOW_SAMPLES]
    negative = _read("neg_hello.wav")
    assert model.predict(np.pad(positive, (0, WINDOW_SAMPLES - len(positive)))) > model.threshold
    worst = max(
        model.predict(
            np.pad(
                negative[offset : offset + WINDOW_SAMPLES],
                (0, max(0, WINDOW_SAMPLES - len(negative[offset:]))),
            )
        )
        for offset in range(0, max(1, len(negative) - WINDOW_SAMPLES + 1), 1600)
    )
    assert worst < model.threshold


def test_detector_triggers_with_cooldown() -> None:
    detector = OrthogonalWakeWordDetector(consecutive=1, cooldown=2.0)
    positive = _read("pos_ortho.wav")[:WINDOW_SAMPLES]
    window = np.pad(positive, (0, max(0, WINDOW_SAMPLES - len(positive))))
    assert detector.evaluate(window, 10.0) is True
    assert detector.evaluate(window, 10.5) is False
    assert detector.evaluate(window, 12.5) is True
    assert detector.evaluate(np.zeros(WINDOW_SAMPLES, dtype=np.float32), 15.0) is False


def test_detector_default_requires_three_consecutive_hits() -> None:
    detector = OrthogonalWakeWordDetector()
    positive = _read("pos_ortho.wav")[:WINDOW_SAMPLES]
    window = np.pad(positive, (0, max(0, WINDOW_SAMPLES - len(positive))))
    assert detector.evaluate(window, 10.0) is False
    assert detector.evaluate(window, 10.1) is False
    assert detector.evaluate(window, 10.2) is True


def test_detector_ignores_quiet_windows_and_resets_hits() -> None:
    detector = OrthogonalWakeWordDetector(consecutive=2)
    positive = _read("pos_ortho.wav")[:WINDOW_SAMPLES]
    window = np.pad(positive, (0, max(0, WINDOW_SAMPLES - len(positive))))
    rms = float(np.sqrt(np.mean(window * window)))
    quiet = window * (0.001 / rms)
    assert detector.evaluate(window, 9.9) is False
    assert detector.evaluate(quiet, 10.0) is False
    assert detector.evaluate(window, 10.1) is False
    assert detector.evaluate(window, 10.2) is True


def test_detector_requires_confident_score_for_borderline_quiet_audio() -> None:
    class FakeModel:
        threshold = 0.9

        def __init__(self, score: float) -> None:
            self.score = score

        def predict(self, _audio: np.ndarray) -> float:
            return self.score

    positive = _read("pos_ortho.wav")[:WINDOW_SAMPLES]
    window = np.pad(positive, (0, max(0, WINDOW_SAMPLES - len(positive))))
    rms = float(np.sqrt(np.mean(window * window)))
    borderline = window * (0.005 / rms)
    detector = OrthogonalWakeWordDetector(model=FakeModel(0.95), consecutive=2)
    assert detector.evaluate(borderline, 10.0) is False
    assert detector.evaluate(borderline, 10.1) is False

    confident = OrthogonalWakeWordDetector(model=FakeModel(0.99), consecutive=2)
    assert confident.evaluate(borderline, 10.0) is False
    assert confident.evaluate(borderline, 10.1) is True
