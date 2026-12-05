"""Gain smoothing, fades, limiting and finite-sample guards."""

import math

import numpy as np

from sleepscape.audio.constants import GAIN_SMOOTH_SECONDS, SAMPLE_RATE, ceiling_linear


class OnePole:
    """Exact one-pole smoother. The coefficient is constant, so each block is closed form."""

    def __init__(self, value: float, seconds: float = GAIN_SMOOTH_SECONDS, sample_rate: int = SAMPLE_RATE) -> None:
        self.value = float(value)
        tau = max(seconds, 1.0 / sample_rate)
        self.coeff = 1.0 - math.exp(-1.0 / (tau * sample_rate))

    def render(self, frames: int, target: float) -> np.ndarray:
        if frames <= 0:
            return np.zeros(0, dtype=np.float32)
        decay = (1.0 - self.coeff) ** np.arange(frames, dtype=np.float64)
        curve = target + (self.value - target) * decay
        self.value = float(curve[-1])
        return curve.astype(np.float32)


class LinearFade:
    """Timed level change. A raised cosine leaves silence and arrives without a corner."""

    def __init__(self, level: float = 0.0) -> None:
        self.level = float(level)
        self.target = float(level)
        self.origin = float(level)
        self.total = 0
        self.done = 0

    def start(self, target: float, seconds: float, sample_rate: int = SAMPLE_RATE) -> None:
        self.origin = self.level
        self.target = float(target)
        self.total = max(1, int(max(seconds, 0.0) * sample_rate))
        self.done = 0

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros(0, dtype=np.float32)
        if self.done >= self.total:
            return np.full(frames, self.level, dtype=np.float32)
        take = min(frames, self.total - self.done)
        positions = np.arange(self.done + 1, self.done + take + 1, dtype=np.float64) / self.total
        shaped = 0.5 - 0.5 * np.cos(np.pi * positions)
        curve = self.origin + (self.target - self.origin) * shaped
        self.done += take
        self.level = float(curve[-1])
        if self.done >= self.total:
            self.level = self.target
            curve[-1] = self.target
        if take == frames:
            return curve.astype(np.float32)
        hold = np.full(frames - take, self.level, dtype=np.float32)
        return np.concatenate([curve.astype(np.float32), hold])


class Limiter:
    """Sample limiter with instant attack and exponential release.

    The output peak of each sample is at most the configured linear ceiling.
    State is kept across blocks.
    """

    def __init__(
        self,
        ceiling_dbfs: float = -3.0,
        release_seconds: float = 0.05,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.ceiling = ceiling_linear(ceiling_dbfs)
        self.gain = 1.0
        self.release = 1.0 - math.exp(-1.0 / (max(release_seconds, 1e-4) * sample_rate))

    def process(self, block: np.ndarray) -> np.ndarray:
        if block.size == 0:
            return block
        peaks = np.max(np.abs(block), axis=1)
        gains = np.empty(peaks.shape[0], dtype=np.float32)
        gain = self.gain
        ceiling = self.ceiling
        release = self.release
        for index, peak in enumerate(peaks.tolist()):
            target = 1.0 if peak <= 1e-8 else min(1.0, ceiling / peak)
            if gain > target:
                gain = target
            else:
                gain = gain + (target - gain) * release
            gains[index] = gain
        self.gain = gain
        return (block * gains[:, None]).astype(np.float32, copy=False)


class BlockMetrics:
    """Running peak, RMS, DC, non-finite count and the largest sample jump."""

    def __init__(self) -> None:
        self.peak = 0.0
        self.rms = 0.0
        self.dc = 0.0
        self.nonfinite = 0
        self.max_jump = 0.0
        self.frames = 0
        self._last: float | None = None
        self._sum_sq = 0.0
        self._sum = 0.0

    def push(self, block: np.ndarray, nonfinite: int = 0) -> None:
        if block.size == 0:
            return
        self.nonfinite += nonfinite
        finite = np.nan_to_num(block, nan=0.0, posinf=0.0, neginf=0.0)
        self.peak = max(self.peak, float(np.max(np.abs(finite))))
        self._sum_sq += float(np.sum(finite * finite))
        self._sum += float(np.sum(finite))
        self.frames += int(finite.shape[0])
        count = self.frames * finite.shape[1]
        self.rms = math.sqrt(self._sum_sq / count) if count else 0.0
        self.dc = self._sum / count if count else 0.0
        channel = finite[:, 0]
        diffs = np.abs(np.diff(channel))
        jump = float(diffs.max()) if diffs.size else 0.0
        if self._last is not None and channel.size:
            jump = max(jump, abs(float(channel[0]) - self._last))
        self.max_jump = max(self.max_jump, jump)
        if channel.size:
            self._last = float(channel[-1])

    def snapshot(self) -> dict[str, float | int]:
        return {
            "peak": self.peak,
            "rms": self.rms,
            "dc": self.dc,
            "nonfinite": self.nonfinite,
            "max_jump": self.max_jump,
            "frames": self.frames,
        }


def sanitize(audio: np.ndarray, frames: int) -> tuple[np.ndarray, int]:
    """Force (frames, 2) float32 and replace non-finite samples with silence."""
    array = np.asarray(audio, dtype=np.float32)
    if array.ndim == 1:
        array = np.column_stack([array, array])
    elif array.ndim == 2 and array.shape[1] == 1:
        array = np.column_stack([array[:, 0], array[:, 0]])
    elif array.ndim != 2 or array.shape[1] != 2:
        array = np.zeros((frames, 2), dtype=np.float32)
    if array.shape[0] < frames:
        pad = np.zeros((frames - array.shape[0], 2), dtype=np.float32)
        array = np.concatenate([array, pad], axis=0)
    elif array.shape[0] > frames:
        array = array[:frames]
    bad = ~np.isfinite(array)
    count = int(np.count_nonzero(bad))
    if count:
        array = np.where(bad, 0.0, array).astype(np.float32, copy=False)
    return array, count


def apply_pan(audio: np.ndarray, pan: float) -> np.ndarray:
    """Constant-power pan. 0 is center, -1 is left, +1 is right."""
    clamped = min(1.0, max(-1.0, pan))
    angle = (clamped + 1.0) * (math.pi / 4.0)
    left = math.cos(angle)
    right = math.sin(angle)
    out = np.empty_like(audio)
    out[:, 0] = audio[:, 0] * left
    out[:, 1] = audio[:, 1] * right
    return out
