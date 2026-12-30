"""Train the «Орто» wake-word CNN on synthetic SAPI speech and noise (PyTorch → ONNX)."""

from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupShuffleSplit
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from orthogonal.wakeword.features import (  # noqa: E402
    N_MELS,
    SAMPLE_RATE,
    TIME_BINS,
    WINDOW_SAMPLES,
    fixed_window,
    resample,
    window_features,
)

RATES = (0.86, 0.94, 1.0, 1.08, 1.16)


class WakeCNN(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(1, 16, kernel_size=3, padding=1),
            nn.BatchNorm2d(16),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(16, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(),
        )
        self.head = nn.Sequential(
            nn.Dropout(0.25), nn.Linear(128, 32), nn.ReLU(), nn.Dropout(0.15), nn.Linear(32, 1)
        )

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        values = self.features(inputs)
        average = values.mean(dim=(2, 3))
        maximum = values.amax(dim=(2, 3))
        return self.head(torch.cat([average, maximum], dim=1)).squeeze(1)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        raw = wav.readframes(wav.getnframes())
    if width == 2:
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported sample width in {path}")
    if channels > 1:
        usable = len(samples) - len(samples) % channels
        samples = samples[:usable].reshape(-1, channels).mean(axis=1)
    return resample(samples.astype(np.float32), rate, SAMPLE_RATE)


def trim_speech(audio: np.ndarray) -> np.ndarray:
    if len(audio) == 0:
        return audio
    level = np.abs(audio)
    threshold = max(float(level.max()) * 0.04, 0.002)
    indices = np.flatnonzero(level > threshold)
    if len(indices) == 0:
        return audio
    margin = int(SAMPLE_RATE * 0.03)
    return audio[max(0, int(indices[0]) - margin) : min(len(audio), int(indices[-1]) + margin)]


def speed_variant(audio: np.ndarray, factor: float) -> np.ndarray:
    if abs(factor - 1.0) < 1e-3:
        return audio
    target_len = max(1, int(round(len(audio) / factor)))
    positions = np.linspace(0, len(audio) - 1, target_len, dtype=np.float32)
    return np.interp(positions, np.arange(len(audio), dtype=np.float32), audio).astype(np.float32)


def place_window(audio: np.ndarray, rng: np.random.Generator, noise_bank: list[np.ndarray]) -> np.ndarray:
    window = np.zeros(WINDOW_SAMPLES, dtype=np.float32)
    clipped = audio[:WINDOW_SAMPLES] if len(audio) > WINDOW_SAMPLES else audio
    max_offset = WINDOW_SAMPLES - len(clipped)
    offset = int(rng.integers(0, max_offset + 1)) if max_offset > 0 else 0
    window[offset : offset + len(clipped)] += clipped
    if rng.random() < 0.65:
        noise = noise_bank[int(rng.integers(0, len(noise_bank)))]
        start = (
            int(rng.integers(0, max(1, len(noise) - WINDOW_SAMPLES))) if len(noise) > WINDOW_SAMPLES else 0
        )
        chunk = noise[start : start + WINDOW_SAMPLES]
        if len(chunk) < WINDOW_SAMPLES:
            chunk = np.pad(chunk, (0, WINDOW_SAMPLES - len(chunk)))
        signal_power = float(np.mean(window**2)) + 1e-8
        ratio = 10.0 ** (float(rng.uniform(8.0, 30.0)) / 10.0)
        scale = np.sqrt(signal_power / (ratio * (float(np.mean(chunk**2)) + 1e-8)))
        window += chunk[:WINDOW_SAMPLES] * scale
    window *= float(rng.uniform(0.55, 1.25))
    peak = float(np.max(np.abs(window)))
    if peak > 0.98:
        window *= 0.98 / peak
    return window


def positive_windows(
    files: list[Path],
    rng: np.random.Generator,
    noise: list[np.ndarray],
    continuations: list[np.ndarray] | None = None,
):
    rows, groups = [], []
    for path in files:
        base = trim_speech(read_wav(path))
        standalone = "phrase" not in path.stem
        for factor in RATES:
            variant = speed_variant(base, factor)
            for _ in range(4):
                rows.append(window_features(place_window(variant, rng, noise)))
                groups.append(f"pos:{path.stem}")
            if not standalone:
                max_lead = min(8000, max(0, WINDOW_SAMPLES - 4800))
                for lead in range(0, max_lead + 1, 400):
                    padded = np.concatenate(
                        [np.zeros(lead, dtype=np.float32), variant[: WINDOW_SAMPLES - lead]]
                    )
                    rows.append(window_features(place_window(padded, rng, noise)))
                    groups.append(f"pos:{path.stem}")
            if standalone and continuations:
                for _ in range(4):
                    other = continuations[int(rng.integers(0, len(continuations)))]
                    room = WINDOW_SAMPLES - len(variant)
                    if room < 800:
                        continue
                    take = int(rng.integers(400, room + 1))
                    offset = int(rng.integers(0, max(1, len(other) - take)))
                    combined = np.concatenate([variant, other[offset : offset + take]])
                    rows.append(window_features(place_window(combined, rng, noise)))
                    groups.append(f"pos:{path.stem}")
    return np.vstack(rows).astype(np.float32), np.asarray(groups)


def negative_windows(files: list[Path], rng: np.random.Generator, noise: list[np.ndarray]):
    rows, groups = [], []
    for path in files:
        base = trim_speech(read_wav(path))
        for factor in (0.9, 1.0, 1.1):
            variant = speed_variant(base, factor)
            repeats = 12 if len(variant) < WINDOW_SAMPLES else 1
            for offset in range(0, max(1, len(variant) - WINDOW_SAMPLES + 1), 1600):
                for _ in range(repeats):
                    rows.append(
                        window_features(place_window(variant[offset : offset + WINDOW_SAMPLES], rng, noise))
                    )
                    groups.append(f"neg:{path.stem}")
    for index in range(140):
        source = noise[index % len(noise)]
        window = fixed_window(source[int(rng.integers(0, max(1, len(source)))) :]) * float(
            rng.uniform(0.05, 1.0)
        )
        rows.append(window_features(window))
        groups.append(f"noise:{index}")
    return np.vstack(rows).astype(np.float32), np.asarray(groups)


def background_windows(files: list[Path], rng: np.random.Generator):
    rows, groups = [], []
    for path in files:
        audio = read_wav(path)
        if len(audio) < WINDOW_SAMPLES:
            continue
        for offset in range(0, len(audio) - WINDOW_SAMPLES + 1, 1600):
            chunk = audio[offset : offset + WINDOW_SAMPLES] * float(rng.uniform(0.4, 1.2))
            rows.append(window_features(chunk))
            groups.append(f"bg:{path.stem}")
    if not rows:
        return np.zeros((0, TIME_BINS * N_MELS), dtype=np.float32), np.asarray([], dtype=str)
    return np.vstack(rows).astype(np.float32), np.asarray(groups)


def as_tensor(features: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(features.reshape(-1, TIME_BINS, N_MELS).transpose(0, 2, 1)).unsqueeze(1)


def choose_threshold(probabilities: np.ndarray, labels: np.ndarray) -> tuple[float, float]:
    best_threshold, best_recall, best_fpr = 0.5, -1.0, 1.0
    for max_fpr in (0.005, 0.01, 0.02, 0.05, 1.0):
        for threshold in np.linspace(0.99, 0.30, 70):
            predicted = probabilities >= threshold
            tp = int(np.sum(predicted & (labels == 1)))
            fn = int(np.sum(~predicted & (labels == 1)))
            fp = int(np.sum(predicted & (labels == 0)))
            recall = tp / max(1, tp + fn)
            fpr = fp / max(1, int(np.sum(labels == 0)))
            if fpr <= max_fpr and recall > best_recall:
                best_threshold, best_recall, best_fpr = float(threshold), recall, fpr
        if best_recall >= 0:
            break
    return best_threshold, best_fpr


def train_one_epoch(model: nn.Module, loader: DataLoader, optimizer: torch.optim.Optimizer, loss_fn) -> float:
    model.train()
    total = 0.0
    for inputs, labels in loader:
        optimizer.zero_grad()
        loss = loss_fn(model(inputs), labels)
        loss.backward()
        optimizer.step()
        total += float(loss.item()) * len(labels)
    return total / max(1, len(loader.dataset))


def predict(model: nn.Module, features: torch.Tensor) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return torch.sigmoid(model(features)).numpy()


def _real_files(real_dir: Path | None, name: str) -> list[Path]:
    if real_dir is None or not (real_dir / name).is_dir():
        return []
    return sorted((real_dir / name).glob("*.wav"))


def train(
    data_dir: Path,
    model_path: Path,
    report_path: Path,
    threshold_override: float | None = None,
    real_dir: Path | None = None,
) -> dict:
    torch.manual_seed(42)
    np.random.seed(42)
    rng = np.random.default_rng(42)
    real_pos = _real_files(real_dir, "positives")
    real_neg = _real_files(real_dir, "negatives")
    real_noise = _real_files(real_dir, "background")
    noise_files = sorted((data_dir / "noise").glob("*.wav"))
    noise = [read_wav(path) for path in noise_files] or [np.zeros(32000, dtype=np.float32)]
    pos_files = sorted((data_dir / "positives").glob("*.wav")) + real_pos
    neg_files = sorted((data_dir / "negatives").glob("*.wav")) + real_neg
    continuations = [trim_speech(read_wav(path)) for path in neg_files]
    pos_x, pos_groups = positive_windows(pos_files, rng, noise, continuations)
    neg_x, neg_groups = negative_windows(neg_files, rng, noise)
    bg_x, bg_groups = background_windows(real_noise, rng)
    x = np.vstack([pos_x, neg_x, bg_x])
    y = np.concatenate(
        [
            np.ones(len(pos_x), dtype=np.float32),
            np.zeros(len(neg_x) + len(bg_x), dtype=np.float32),
        ]
    )
    groups = np.concatenate([pos_groups, neg_groups, bg_groups])
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_index, val_index = next(splitter.split(x, y, groups))
    train_x = as_tensor(x[train_index])
    val_x = as_tensor(x[val_index])
    train_y = torch.from_numpy(y[train_index])
    val_y = y[val_index]
    dataset = TensorDataset(train_x, train_y)
    loader = DataLoader(dataset, batch_size=64, shuffle=True)
    model = WakeCNN()
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    pos_weight = torch.tensor(
        [max(1.0, float((y[train_index] == 0).sum()) / max(1.0, float((y[train_index] == 1).sum())))]
    )
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    for _epoch in range(25):
        train_one_epoch(model, loader, optimizer, loss_fn)
    probabilities = predict(model, val_x)
    threshold, _ = choose_threshold(probabilities, val_y.astype(int))
    if threshold_override is not None:
        threshold = threshold_override
    predicted = probabilities >= threshold
    tn, fp, fn, tp = confusion_matrix(val_y.astype(int), predicted, labels=[0, 1]).ravel()
    report = {
        "samples": {
            "positive": int(len(pos_x)),
            "negative": int(len(neg_x) + len(bg_x)),
            "background": int(len(bg_x)),
            "val": int(len(val_y)),
        },
        "real_files": {
            "positives": len(real_pos),
            "negatives": len(real_neg),
            "background": len(real_noise),
        },
        "threshold": threshold,
        "accuracy": float((tp + tn) / max(1, len(val_y))),
        "precision": float(tp / max(1, tp + fp)),
        "recall": float(tp / max(1, tp + fn)),
        "false_positive_rate": float(fp / max(1, fp + tn)),
        "confusion": {"tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)},
        "layers": [int(np.prod(p.shape)) for p in model.parameters() if p.ndim > 1],
    }
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_cpu = model.cpu().eval()
    torch.onnx.export(
        model_cpu,
        (torch.randn(1, 1, N_MELS, TIME_BINS),),
        str(model_path),
        input_names=["input"],
        output_names=["logit"],
        dynamic_axes={"input": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    meta_path = model_path.with_suffix(".json")
    meta_path.write_text(
        json.dumps({"threshold": threshold, "n_mels": N_MELS, "time_bins": TIME_BINS}), encoding="utf-8"
    )
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data", type=Path, default=Path(r"C:\Users\Gregory\AppData\Local\Temp\opencode\ww_data")
    )
    parser.add_argument(
        "--model", type=Path, default=ROOT / "orthogonal" / "wakeword" / "ortho_wakeword.onnx"
    )
    parser.add_argument("--report", type=Path, default=ROOT / "training" / "wakeword" / "report.json")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--real", type=Path, default=ROOT / "training" / "wakeword" / "real")
    args = parser.parse_args()
    report = train(args.data, args.model, args.report, args.threshold, args.real)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
