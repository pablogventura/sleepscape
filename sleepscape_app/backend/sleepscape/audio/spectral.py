"""Continuous colored noise by overlap-add spectral shaping.

Power spectral density is proportional to f ** exponent inside the pass band:
white 0, pink -1, brown -2, blue +1, violet +2. Energy below about 20 Hz and
near Nyquist is faded out so the generators do not pile up DC or ultrasonic
level. Brown noise is not a free-running random walk.
"""

from dataclasses import dataclass

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.audio.weighting import inverse_a_weighting_amplitude


@dataclass(frozen=True)
class SpectralShape:
    """Desired power-law exponent and optional grey-noise weighting."""

    exponent: float
    grey: bool = False
    highpass_start_hz: float = 20.0
    highpass_end_hz: float = 80.0
    lowpass_start_hz: float = 14_000.0
    lowpass_end_hz: float = 18_000.0


SHAPES: dict[str, SpectralShape] = {
    "white": SpectralShape(0.0),
    "pink": SpectralShape(-1.0),
    "brown": SpectralShape(-2.0),
    "blue": SpectralShape(1.0),
    "violet": SpectralShape(2.0),
    "grey": SpectralShape(0.0, grey=True),
}


def _smoothstep(values: np.ndarray, start: float, end: float) -> np.ndarray:
    if end <= start:
        return np.ones_like(values)
    phase = np.clip((values - start) / (end - start), 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * phase)


def build_amplitude(shape: SpectralShape, fft_size: int, sample_rate: int) -> np.ndarray:
    """Linear spectral gain for rfft bins. DC and Nyquist stay at zero."""
    freqs = np.fft.rfftfreq(fft_size, d=1.0 / sample_rate)
    safe = np.maximum(freqs, 1.0)
    amplitude = safe ** (shape.exponent / 2.0)
    reference = float(np.interp(1000.0, freqs, amplitude))
    if reference > 0.0:
        amplitude = amplitude / reference
    if shape.grey:
        amplitude = amplitude * inverse_a_weighting_amplitude(freqs)
    highpass = _smoothstep(freqs, shape.highpass_start_hz, shape.highpass_end_hz)
    lowpass = 1.0 - _smoothstep(freqs, shape.lowpass_start_hz, shape.lowpass_end_hz)
    amplitude = amplitude * highpass * lowpass
    amplitude[0] = 0.0
    amplitude[-1] = 0.0
    return amplitude.astype(np.float64)


class SpectralNoise:
    """Stereo colored noise with reproducible seeds and block-independent output."""

    def __init__(
        self,
        color: str,
        seed: int,
        sample_rate: int = SAMPLE_RATE,
        fft_size: int = 4096,
        target_rms: float = 0.08,
    ) -> None:
        if color not in SHAPES:
            raise KeyError(color)
        self.color = color
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self.hop = fft_size // 2
        self.amplitude = build_amplitude(SHAPES[color], fft_size, sample_rate)
        self.window = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(fft_size) / fft_size)
        self.channels = [
            _MonoSpectral(self, seed + index * 10_007, target_rms) for index in range(2)
        ]

    def render(self, frames: int) -> np.ndarray:
        if frames < 0:
            raise ValueError("frames must be >= 0")
        if frames == 0:
            return np.zeros((0, 2), dtype=np.float32)
        columns = [channel.render(frames) for channel in self.channels]
        return np.stack(columns, axis=1).astype(np.float32, copy=False)


class _MonoSpectral:
    def __init__(self, parent: SpectralNoise, seed: int, target_rms: float) -> None:
        self.parent = parent
        self.seed = seed
        self.overlap = np.zeros(parent.hop, dtype=np.float64)
        self.pending = np.zeros(0, dtype=np.float32)
        self.rng = np.random.default_rng(seed)
        self.scale = 1.0
        self.scale = self._calibrate(target_rms)
        self.rng = np.random.default_rng(seed)
        self.overlap = np.zeros(parent.hop, dtype=np.float64)
        self.pending = np.zeros(0, dtype=np.float32)

    def _calibrate(self, target_rms: float) -> float:
        hops = [self._hop(1.0) for _ in range(8)]
        audio = np.concatenate(hops)
        rms = float(np.sqrt(np.mean(audio * audio)))
        if rms < 1e-12:
            return 1.0
        return target_rms / rms

    def _hop(self, scale: float) -> np.ndarray:
        white = self.rng.standard_normal(self.parent.fft_size)
        spectrum = np.fft.rfft(white)
        frame = np.fft.irfft(spectrum * self.parent.amplitude, n=self.parent.fft_size)
        frame *= self.parent.window
        frame *= scale
        hop = self.parent.hop
        mixed = self.overlap + frame[:hop]
        self.overlap = frame[hop:].copy()
        return mixed

    def render(self, frames: int) -> np.ndarray:
        parts: list[np.ndarray] = []
        need = frames
        if self.pending.size:
            take = min(need, int(self.pending.size))
            parts.append(self.pending[:take])
            self.pending = self.pending[take:]
            need -= take
        while need > 0:
            hop = self._hop(self.scale).astype(np.float32)
            if need >= hop.size:
                parts.append(hop)
                need -= int(hop.size)
            else:
                parts.append(hop[:need])
                self.pending = hop[need:]
                need = 0
        if not parts:
            return np.zeros(frames, dtype=np.float32)
        return np.concatenate(parts)
