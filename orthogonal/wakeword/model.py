"""Runtime inference for the trained «Орто» wake-word CNN (onnxruntime + numpy)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from orthogonal.wakeword.features import N_MELS, TIME_BINS, window_features

MODEL_PATH = Path(__file__).with_name("ortho_wakeword.onnx")
META_PATH = Path(__file__).with_name("ortho_wakeword.json")


class WakeWordModel:
    def __init__(self, path: Path | None = None, threshold: float | None = None) -> None:
        target = path or MODEL_PATH
        meta_path = target.with_suffix(".json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        self.threshold = float(threshold if threshold is not None else meta.get("threshold", 0.9))
        import onnxruntime as ort

        self._session = ort.InferenceSession(str(target), providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name

    def score_features(self, features: np.ndarray) -> float:
        mels = np.asarray(features, dtype=np.float32).reshape(TIME_BINS, N_MELS).T
        values = mels.reshape(1, 1, N_MELS, TIME_BINS)
        logit = float(self._session.run(None, {self._input: values})[0].reshape(-1)[0])
        if logit >= 0:
            return float(1.0 / (1.0 + np.exp(-logit)))
        exp_value = float(np.exp(logit))
        return float(exp_value / (1.0 + exp_value))

    def predict(self, audio: np.ndarray) -> float:
        return self.score_features(window_features(audio))


__all__ = ["META_PATH", "MODEL_PATH", "WakeWordModel"]
