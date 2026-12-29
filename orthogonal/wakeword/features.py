"""Log-mel features for the «Орто» wake-word model (numpy only)."""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
N_MELS = 32
N_FFT = 512
WIN_LENGTH = 400
HOP_LENGTH = 160
WINDOW_SAMPLES = 12800
TIME_BINS = 40
FEATURE_SIZE = N_MELS * TIME_BINS


def _hz_to_mel(hz: np.ndarray | float) -> np.ndarray | float:
    return 2595.0 * np.log10(1.0 + np.asarray(hz) / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def mel_filterbank(
    sample_rate: int = SAMPLE_RATE,
    n_fft: int = N_FFT,
    n_mels: int = N_MELS,
    fmin: float = 60.0,
    fmax: float = 7600.0,
) -> np.ndarray:
    mel_points = np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2)
    hz_points = _mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)
    bins = np.clip(bins, 0, n_fft // 2)
    bank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for index in range(n_mels):
        left, center, right = bins[index], bins[index + 1], bins[index + 2]
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for bin_index in range(left, min(center, bank.shape[1])):
            bank[index, bin_index] = (bin_index - left) / max(1, center - left)
        for bin_index in range(center, min(right, bank.shape[1])):
            bank[index, bin_index] = (right - bin_index) / max(1, right - center)
    return bank


_FILTERBANK = mel_filterbank()
_HANN = np.hanning(WIN_LENGTH).astype(np.float32)


def resample(audio: np.ndarray, source_rate: int, target_rate: int = SAMPLE_RATE) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32)
    if source_rate == target_rate or len(samples) == 0:
        return samples
    target_len = max(1, int(round(len(samples) * target_rate / source_rate)))
    positions = np.linspace(0, len(samples) - 1, target_len, dtype=np.float32)
    return np.interp(positions, np.arange(len(samples), dtype=np.float32), samples).astype(np.float32)


def fixed_window(audio: np.ndarray, length: int = WINDOW_SAMPLES) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32)
    if len(samples) >= length:
        return samples[:length]
    return np.pad(samples, (0, length - len(samples)))


def log_mel(audio: np.ndarray) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32)
    if len(samples) < WIN_LENGTH:
        samples = np.pad(samples, (0, WIN_LENGTH - len(samples)))
    frames = np.lib.stride_tricks.sliding_window_view(samples, WIN_LENGTH)[::HOP_LENGTH]
    windowed = frames * _HANN
    spectrum = np.abs(np.fft.rfft(windowed, n=N_FFT, axis=1)) ** 2
    powered = spectrum @ _FILTERBANK.T
    return np.log(powered + 1e-8).astype(np.float32)


def window_features(audio: np.ndarray, normalize: bool = True) -> np.ndarray:
    """Return a fixed 32×40 log-mel vector for one 0.8 s audio window."""
    window = fixed_window(audio)
    mels = log_mel(window)
    frames = TIME_BINS * 2
    if len(mels) < frames:
        mels = np.pad(mels, ((0, frames - len(mels)), (0, 0)))
    mels = mels[:frames].reshape(TIME_BINS, 2, N_MELS).mean(axis=1)
    if normalize:
        mels = mels - float(mels.mean())
        std = float(mels.std())
        if std > 1e-5:
            mels = mels / std
    return mels.reshape(-1).astype(np.float32)


__all__ = [
    "FEATURE_SIZE",
    "HOP_LENGTH",
    "N_FFT",
    "N_MELS",
    "SAMPLE_RATE",
    "TIME_BINS",
    "WINDOW_SAMPLES",
    "fixed_window",
    "log_mel",
    "mel_filterbank",
    "resample",
    "window_features",
]
