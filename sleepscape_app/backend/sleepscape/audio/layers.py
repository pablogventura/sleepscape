"""Procedural layers used by the factory catalog.

Every layer renders stereo float32 and keeps its phase, schedule and overlap
between blocks, so a long render matches the same audio split into small blocks.
Slow amplitude drift is smoothed noise. Rates at or above 2 Hz stay sinusoidal,
so a fan or a cicada still pulses. Each event keeps the samples that cross the
block edge.
"""

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.audio.spectral import SpectralNoise

_FAST_LFO_HZ = 2.0
_PARTIALS = (
    (1.0, 1.0, 1.0),
    (2.0, 0.42, 0.55),
    (3.0, 0.20, 0.35),
    (4.0, 0.09, 0.22),
)
_PARTIAL_NORM = sum(amplitude for _harmonic, amplitude, _decay in _PARTIALS)


class Renderer(Protocol):
    def render(self, frames: int) -> np.ndarray: ...


class _Scheduled(Protocol):
    pos: int
    next: int
    tail: np.ndarray

    def _event(self) -> np.ndarray: ...

    def _gap(self) -> int: ...


class Silence:
    def render(self, frames: int) -> np.ndarray:
        return np.zeros((frames, 2), dtype=np.float32)


class Tone:
    """Steady sine, used by tests and by tonal layers."""

    def __init__(self, frequency_hz: float, amplitude: float = 0.2, sample_rate: int = SAMPLE_RATE, seed: int = 0) -> None:
        del seed
        self.frequency_hz = frequency_hz
        self.amplitude = amplitude
        self.sample_rate = sample_rate
        self.phase = 0.0

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        indexes = np.arange(frames, dtype=np.float64)
        phase = self.phase + (2.0 * np.pi * self.frequency_hz * indexes / self.sample_rate)
        self.phase = float(phase[-1] + (2.0 * np.pi * self.frequency_hz / self.sample_rate)) % (2.0 * np.pi)
        wave = (self.amplitude * np.sin(phase)).astype(np.float32)
        return np.column_stack([wave, wave])


class NoiseLayer:
    def __init__(self, color: str, gain: float, seed: int, sample_rate: int = SAMPLE_RATE) -> None:
        self.gain = gain
        self.noise = SpectralNoise(color, seed=seed, sample_rate=sample_rate)

    def render(self, frames: int) -> np.ndarray:
        return self.noise.render(frames) * np.float32(self.gain)


def _drive_one_pole(values: np.ndarray, state: float, coeff: float) -> tuple[np.ndarray, float]:
    """One-pole filter. A split render matches one long render when state is the last sample."""
    frames = int(values.shape[0])
    if frames <= 0:
        return np.zeros(0, dtype=np.float64), state
    decay = 1.0 - coeff
    response = coeff * (decay ** np.arange(frames, dtype=np.float64))
    filtered = np.convolve(values.astype(np.float64), response)[:frames]
    filtered += state * (decay ** np.arange(1, frames + 1, dtype=np.float64))
    return filtered, float(filtered[-1])


def _one_pole_std(coeff: float) -> float:
    return float(np.sqrt(coeff / (2.0 - coeff)))


def _peak_scale(mono: np.ndarray, gain: float) -> np.ndarray:
    peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    if peak < 1e-8:
        return np.zeros(mono.shape[0], dtype=np.float64)
    return mono * (gain / peak)


def _stereo(mono: np.ndarray, pan: float) -> np.ndarray:
    left = float(np.cos(pan * np.pi / 2.0))
    right = float(np.sin(pan * np.pi / 2.0))
    return np.column_stack([mono * left, mono * right]).astype(np.float32)


def _mix_tail(out: np.ndarray, tail: np.ndarray) -> np.ndarray:
    if tail.size == 0:
        return tail
    take = min(out.shape[0], tail.shape[0])
    out[:take] += tail[:take]
    return tail[take:]


def _add_future(tail: np.ndarray, extra: np.ndarray) -> np.ndarray:
    if tail.size == 0:
        return extra
    if extra.shape[0] <= tail.shape[0]:
        merged = tail.copy()
        merged[: extra.shape[0]] += extra
        return merged
    merged = extra.copy()
    merged[: tail.shape[0]] += tail
    return merged


def _place(out: np.ndarray, burst: np.ndarray, onset: int, tail: np.ndarray) -> np.ndarray:
    frames = out.shape[0]
    if onset < 0:
        skip = -onset
        if skip >= burst.shape[0]:
            return tail
        burst = burst[skip:]
        onset = 0
    if onset >= frames or burst.shape[0] == 0:
        return tail
    take = min(frames - onset, burst.shape[0])
    out[onset : onset + take] += burst[:take]
    extra = burst[take:]
    if extra.shape[0] == 0:
        return tail
    return _add_future(tail, extra)


def render_events(owner: _Scheduled, frames: int) -> np.ndarray:
    if frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    out = np.zeros((frames, 2), dtype=np.float32)
    owner.tail = _mix_tail(out, owner.tail)
    end = owner.pos + frames
    while owner.next < end:
        onset = int(owner.next - owner.pos)
        burst = owner._event()
        owner.tail = _place(out, burst, onset, owner.tail)
        owner.next += owner._gap()
    owner.pos = end
    return out


class _DriftBand:
    def __init__(self, rate_hz: float, seed: int, sample_rate: int) -> None:
        tau = 1.0 / max(rate_hz, 0.005)
        self.coeff = 1.0 - float(np.exp(-1.0 / (tau * sample_rate)))
        self.std = _one_pole_std(self.coeff)
        self.state = 0.0
        self.rng = np.random.default_rng(seed)


class LfoNoise:
    """Fast rates use a sine. Slower rates follow smoothed noise at three time scales."""

    def __init__(
        self,
        color: str,
        gain: float,
        seed: int,
        lfo_hz: float,
        lfo_depth: float,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.inner = NoiseLayer(color, gain, seed, sample_rate)
        self.lfo_hz = lfo_hz
        self.lfo_depth = lfo_depth
        self.sample_rate = sample_rate
        self.pos = 0
        self.fast = lfo_hz >= _FAST_LFO_HZ
        self.bands = [
            _DriftBand(lfo_hz / divisor, seed + 1009 * (index + 1), sample_rate)
            for index, divisor in enumerate((1.0, 4.0, 16.0))
        ]

    def render(self, frames: int) -> np.ndarray:
        audio = self.inner.render(frames)
        if frames <= 0:
            return audio
        if self.fast:
            times = (self.pos + np.arange(frames, dtype=np.float64)) / self.sample_rate
            self.pos += frames
            mod = 1.0 + self.lfo_depth * np.sin(2.0 * np.pi * self.lfo_hz * times)
            mod = np.clip(mod, 0.0, None).astype(np.float32)
            return audio * mod[:, None]
        bands: list[np.ndarray] = []
        for band in self.bands:
            white = band.rng.standard_normal(frames)
            filtered, band.state = _drive_one_pole(white, band.state, band.coeff)
            bands.append(filtered / band.std)
        unit = np.clip(sum(bands) / np.sqrt(len(bands)), -1.0, 1.0)
        mod = np.clip(1.0 + self.lfo_depth * unit, 0.0, None).astype(np.float32)
        return audio * mod[:, None]


class Droplets:
    """Resonant impacts. High brightness is a drop. Low brightness is a rumble."""

    def __init__(
        self,
        rate_hz: float,
        gain: float,
        decay_ms: float,
        seed: int,
        sample_rate: int = SAMPLE_RATE,
        brightness: float = 1.0,
    ) -> None:
        self.rate_hz = max(rate_hz, 0.01)
        self.gain = gain
        self.decay_samples = max(8, int(decay_ms * sample_rate / 1000.0))
        self.sample_rate = sample_rate
        self.brightness = float(np.clip(brightness, 0.0, 1.0))
        self.rng = np.random.default_rng(seed)
        self.pos = 0
        self.next = max(1, int(self.rng.exponential(sample_rate / self.rate_hz)))
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def _gap(self) -> int:
        mean = self.sample_rate / self.rate_hz
        if self.rate_hz >= 1.5 and float(self.rng.random()) < 0.4:
            return max(1, int(self.rng.uniform(0.12, 0.45) * mean))
        stretch = 1.35 if self.rate_hz >= 1.5 else 1.0
        return max(1, int(self.rng.exponential(mean * stretch)))

    def _event(self) -> np.ndarray:
        brightness = self.brightness
        decay = max(16, int(self.decay_samples * float(self.rng.uniform(0.65, 1.45))))
        if brightness < 0.25:
            freq = float(self.rng.uniform(32.0, 95.0))
            decay = max(decay, int(0.35 * self.sample_rate))
        else:
            low = 350.0 + 1600.0 * brightness
            high = 800.0 + 5200.0 * brightness
            freq = float(self.rng.uniform(low, high))
        samples = np.arange(decay, dtype=np.float64)
        radius = float(np.exp(-3.2 / decay))
        ring = (radius ** samples) * np.sin(2.0 * np.pi * freq * samples / self.sample_rate)
        click_n = min(24, decay)
        click = np.zeros(decay, dtype=np.float64)
        click[:click_n] = self.rng.standard_normal(click_n) * np.exp(-np.arange(click_n) / 3.0)
        if brightness < 0.25:
            window = max(8, int(self.sample_rate / max(freq, 40.0) / 3.0))
            kernel = np.ones(window) / window
            rumble = np.convolve(self.rng.standard_normal(decay), kernel, mode="same")
            rumble *= np.exp(-samples / (decay / 3.0))
            body = 0.8 * rumble + 0.2 * ring
        else:
            body = ring + (0.12 + 0.5 * brightness) * click
        pan = float(self.rng.uniform(0.12, 0.88))
        level = self.gain * float(self.rng.uniform(0.55, 1.0))
        return _stereo(_peak_scale(body, level), pan)

    def render(self, frames: int) -> np.ndarray:
        return render_events(self, frames)


class Breath:
    def __init__(
        self,
        period_s: float,
        gain: float,
        seed: int,
        inhale_ratio: float = 0.42,
        color: str = "pink",
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.base_period = max(1, int(period_s * sample_rate))
        self.inhale_ratio = float(np.clip(inhale_ratio, 0.15, 0.8))
        self.gain = gain
        self.sample_rate = sample_rate
        self.color = color
        self.into = 0
        self.cycle = self.base_period
        self.rng = np.random.default_rng(seed + 17)
        self.noise = SpectralNoise(color, seed=seed, sample_rate=sample_rate, target_rms=0.15)
        self.low_state = [0.0, 0.0]
        self.chest_state = [0.0, 0.0]
        cutoff = 380.0 if color == "brown" else 700.0
        self.color_coeff = 1.0 - float(np.exp(-2.0 * np.pi * cutoff / sample_rate))
        self.chest_coeff = 1.0 - float(np.exp(-2.0 * np.pi * 140.0 / sample_rate))

    def _phase(self, frames: int) -> np.ndarray:
        phase = np.empty(frames, dtype=np.float64)
        cursor = 0
        while cursor < frames:
            if self.into >= self.cycle:
                self.cycle = max(1, int(self.base_period * float(self.rng.uniform(0.88, 1.14))))
                self.into = 0
            room = min(frames - cursor, self.cycle - self.into)
            phase[cursor : cursor + room] = (self.into + np.arange(room)) / self.cycle
            self.into += room
            cursor += room
        return phase

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        audio = self.noise.render(frames).astype(np.float64)
        phase = self._phase(frames)
        ratio = self.inhale_ratio
        inhale = np.sin(np.pi * np.clip(phase / ratio, 0.0, 1.0))
        exhale = np.sin(np.pi * np.clip((phase - ratio) / max(1e-6, 1.0 - ratio), 0.0, 1.0))
        envelope = np.where(phase < ratio, inhale, exhale)
        envelope = np.clip(envelope, 0.0, None) ** 1.3
        colored = np.empty_like(audio)
        for channel in range(2):
            low, self.low_state[channel] = _drive_one_pole(audio[:, channel], self.low_state[channel], self.color_coeff)
            chest, self.chest_state[channel] = _drive_one_pole(audio[:, channel], self.chest_state[channel], self.chest_coeff)
            bright = audio[:, channel] - low
            air = np.where(phase < ratio, 0.72 * bright + 0.28 * audio[:, channel], 0.78 * low + 0.22 * audio[:, channel])
            colored[:, channel] = air + 0.35 * chest
        return (colored * envelope[:, None] * self.gain).astype(np.float32)


class Chirps:
    def __init__(
        self,
        rate_hz: float,
        f_start: float,
        f_end: float,
        gain: float,
        seed: int,
        duration_ms: float = 180.0,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        del duration_ms
        self.rate_hz = max(rate_hz, 0.05)
        self.f_low = min(f_start, f_end)
        self.f_high = max(f_start, f_end)
        if self.f_high <= self.f_low:
            self.f_high = self.f_low + 100.0
        self.gain = gain
        self.sample_rate = sample_rate
        self.rng = np.random.default_rng(seed)
        self.pos = 0
        self.next = max(1, int(self.rng.exponential(sample_rate / self.rate_hz)))
        self.syllables_left = 0
        self.pan = 0.5
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def _gap(self) -> int:
        if self.syllables_left > 0:
            return max(1, int(self.rng.uniform(0.045, 0.11) * self.sample_rate))
        return max(1, int(self.rng.exponential(self.sample_rate / self.rate_hz)))

    def _event(self) -> np.ndarray:
        if self.syllables_left <= 0:
            self.syllables_left = int(self.rng.integers(1, 4))
            self.pan = float(self.rng.uniform(0.08, 0.92))
        else:
            self.syllables_left -= 1
        return self._syllable()

    def _syllable(self) -> np.ndarray:
        length = int(self.rng.uniform(0.055, 0.2) * self.sample_rate)
        length = max(16, length)
        f1 = float(self.rng.uniform(self.f_low, self.f_high))
        f2 = f1 * float(self.rng.uniform(1.35, 2.05))
        sweep = np.linspace(1.0, float(self.rng.uniform(0.84, 0.98)), length)
        fundamental = np.cumsum(2.0 * np.pi * f1 * sweep / self.sample_rate)
        overtone = np.cumsum(2.0 * np.pi * f2 * sweep / self.sample_rate)
        indexes = np.arange(length)
        envelope = np.sin(np.pi * indexes / length) ** 1.4
        noise = self.rng.standard_normal(length)
        noise = np.diff(noise, prepend=noise[:1])
        mono = envelope * (np.sin(fundamental) + 0.32 * np.sin(overtone) + 0.18 * noise)
        return _stereo(_peak_scale(mono, self.gain * float(self.rng.uniform(0.65, 1.0))), self.pan)

    def render(self, frames: int) -> np.ndarray:
        return render_events(self, frames)


class Ticks:
    def __init__(
        self,
        rate_hz: float,
        freq: float,
        gain: float,
        decay_ms: float,
        seed: int,
        sample_rate: int = SAMPLE_RATE,
        timbre: str = "sine",
        pulses: int = 6,
        pulse_hz: float = 32.0,
    ) -> None:
        self.period = max(1, int(sample_rate / max(rate_hz, 0.05)))
        self.freq = freq
        self.gain = gain
        self.decay = max(4, int(decay_ms * sample_rate / 1000.0))
        self.sample_rate = sample_rate
        self.timbre = timbre
        self.pulses = max(2, pulses)
        self.pulse_hz = max(pulse_hz, 4.0)
        self.rng = np.random.default_rng(seed)
        self.pos = 0
        self.next = int(self.rng.integers(0, self.period))
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def _gap(self) -> int:
        if self.timbre in {"pulse", "croak"}:
            return max(1, int(self.rng.exponential(self.period)))
        if self.timbre == "click":
            spread = 0.004
        elif self.timbre == "impact":
            spread = 0.06
        else:
            spread = 0.02
        return max(1, int(self.period * float(self.rng.uniform(1.0 - spread, 1.0 + spread))))

    def _event(self) -> np.ndarray:
        if self.timbre == "click":
            mono = self._click()
        elif self.timbre == "pulse":
            mono = self._pulse()
        elif self.timbre == "croak":
            mono = self._croak()
        elif self.timbre == "impact":
            mono = self._impact()
        else:
            mono = self._sine()
        pan = 0.5 if self.timbre == "click" else float(self.rng.uniform(0.3, 0.7))
        return _stereo(_peak_scale(mono, self.gain * float(self.rng.uniform(0.75, 1.0))), pan)

    def _sine(self) -> np.ndarray:
        length = self.decay
        indexes = np.arange(length, dtype=np.float64)
        envelope = np.exp(-indexes / (length / 5.0))
        freq = self.freq * float(self.rng.uniform(0.97, 1.03))
        return envelope * np.sin(2.0 * np.pi * freq * indexes / self.sample_rate)

    def _click(self) -> np.ndarray:
        length = max(8, int(self.decay * float(self.rng.uniform(0.8, 1.4))))
        noise = self.rng.standard_normal(length)
        noise = np.diff(noise, prepend=noise[:1])
        envelope = np.exp(-np.arange(length) / (length / 5.0))
        return noise * envelope

    def _impact(self) -> np.ndarray:
        length = max(16, int(self.decay * float(self.rng.uniform(0.75, 1.35))))
        freq = self.freq * float(self.rng.uniform(0.78, 1.25))
        indexes = np.arange(length, dtype=np.float64)
        radius = float(np.exp(-3.0 / length))
        ring = (radius ** indexes) * np.sin(2.0 * np.pi * freq * indexes / self.sample_rate)
        click_n = min(12, length)
        click = np.zeros(length, dtype=np.float64)
        click[:click_n] = self.rng.standard_normal(click_n)
        click *= np.exp(-indexes / (length / 6.0))
        return ring + 0.35 * click

    def _pulse(self) -> np.ndarray:
        spacing = max(1, int(self.sample_rate / self.pulse_hz))
        decay = max(8, int(0.012 * self.sample_rate))
        length = spacing * (self.pulses - 1) + decay
        mono = np.zeros(length, dtype=np.float64)
        freq = self.freq * float(self.rng.uniform(0.98, 1.02))
        for index in range(self.pulses):
            start = index * spacing
            indexes = np.arange(decay, dtype=np.float64)
            envelope = np.exp(-indexes / (decay / 3.5))
            chirp = freq * (1.0 - 0.05 * indexes / decay)
            noise = np.diff(self.rng.standard_normal(decay), prepend=0.0)
            level = float(self.rng.uniform(0.55, 1.0))
            mono[start : start + decay] += level * envelope * (np.sin(2.0 * np.pi * np.cumsum(chirp) / self.sample_rate) + 0.15 * noise)
        return mono

    def _croak(self) -> np.ndarray:
        length = max(32, int(self.rng.uniform(0.11, 0.2) * self.sample_rate))
        gap = int(0.16 * self.sample_rate)
        total = length + gap + length
        mono = np.zeros(total, dtype=np.float64)
        for offset, scale in ((0, 1.0), (length + gap, 0.85)):
            freq = self.freq * scale * float(self.rng.uniform(0.9, 1.1))
            sweep = np.linspace(1.0, 0.72, length)
            indexes = np.arange(length)
            envelope = np.sin(np.pi * indexes / length) ** 1.2
            fundamental = np.sin(np.cumsum(2.0 * np.pi * freq * sweep / self.sample_rate))
            overtone = 0.45 * np.sin(np.cumsum(2.0 * np.pi * freq * 1.5 * sweep / self.sample_rate))
            noise = 0.15 * self.rng.standard_normal(length)
            mono[offset : offset + length] = envelope * (fundamental + overtone + noise)
        return mono

    def render(self, frames: int) -> np.ndarray:
        return render_events(self, frames)


class Heartbeat:
    def __init__(self, bpm: float, gain: float, seed: int, sample_rate: int = SAMPLE_RATE) -> None:
        self.base_bpm = max(bpm, 20.0)
        self.bpm = self.base_bpm
        self.gain = gain
        self.sample_rate = sample_rate
        self.rng = np.random.default_rng(seed)
        self.pos = 0
        self.next = int(self.rng.integers(0, max(1, int(sample_rate * 60.0 / self.base_bpm))))
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def _gap(self) -> int:
        self.bpm = float(np.clip(self.bpm + float(self.rng.uniform(-0.35, 0.35)), self.base_bpm * 0.9, self.base_bpm * 1.1))
        return max(1, int(self.sample_rate * 60.0 / self.bpm))

    def _event(self) -> np.ndarray:
        sample_rate = self.sample_rate
        gap = int(self.rng.uniform(0.10, 0.15) * sample_rate)
        length = gap + int(0.09 * sample_rate)
        noise = self.rng.standard_normal(length)
        window = max(8, int(sample_rate / 160.0))
        body = np.convolve(noise, np.ones(window) / window, mode="same")
        indexes = np.arange(length, dtype=np.float64)
        lub = np.exp(-indexes / (0.02 * sample_rate))
        dub = np.zeros(length, dtype=np.float64)
        dub[gap:] = 0.62 * np.exp(-np.arange(length - gap) / (0.016 * sample_rate))
        mono = body * (lub + dub)
        level = self.gain * float(self.rng.uniform(0.85, 1.0))
        return _stereo(_peak_scale(mono, level), float(self.rng.uniform(0.42, 0.58)))

    def render(self, frames: int) -> np.ndarray:
        return render_events(self, frames)


class Surf:
    """One wave: a slow rise, a brighter break, then the wash."""

    def __init__(
        self,
        gain: float,
        seed: int,
        sample_rate: int = SAMPLE_RATE,
        period_min: float = 7.0,
        period_max: float = 12.0,
        break_gain: float = 0.2,
    ) -> None:
        self.gain = gain
        self.sample_rate = sample_rate
        self.period_min = min(period_min, period_max)
        self.period_max = max(period_min, period_max)
        if self.period_max <= self.period_min:
            self.period_max = self.period_min + 0.05
        self.break_gain = break_gain
        self.bed = SpectralNoise("brown", seed=seed, sample_rate=sample_rate, target_rms=0.12)
        self.splash = SpectralNoise("white", seed=seed + 19, sample_rate=sample_rate, target_rms=0.1)
        self.rng = np.random.default_rng(seed + 3)
        self.into = 0
        self.cycle = max(1, int(float(self.rng.uniform(self.period_min, self.period_max)) * sample_rate))

    def _shape(self, phase: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        rise = 0.5 - 0.5 * np.cos(np.pi * np.clip(phase / 0.62, 0.0, 1.0))
        bed = 0.28 + 0.72 * rise
        wash = 1.0 - (0.5 - 0.5 * np.cos(np.pi * np.clip((phase - 0.7) / 0.3, 0.0, 1.0)))
        bed = bed * (0.4 + 0.6 * wash)
        window = np.clip((phase - 0.48) / 0.2, 0.0, 1.0)
        crash = np.sin(np.pi * window) ** 2
        return bed.astype(np.float32), crash.astype(np.float32)

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        bed = self.bed.render(frames)
        splash = self.splash.render(frames)
        phase = np.empty(frames, dtype=np.float64)
        cursor = 0
        while cursor < frames:
            if self.into >= self.cycle:
                self.cycle = max(1, int(float(self.rng.uniform(self.period_min, self.period_max)) * self.sample_rate))
                self.into = 0
            room = min(frames - cursor, self.cycle - self.into)
            phase[cursor : cursor + room] = (self.into + np.arange(room)) / self.cycle
            self.into += room
            cursor += room
        bed_env, crash = self._shape(phase)
        audio = bed * bed_env[:, None] * np.float32(self.gain)
        audio += splash * crash[:, None] * np.float32(self.gain * self.break_gain)
        return audio


@dataclass(frozen=True)
class _MelodyProgram:
    bpm: float
    notes: list[float]
    decay: float


@dataclass
class _Note:
    freq: float
    onset: int
    duration: int
    velocity: float
    pan: float
    attack: np.ndarray


class Melody:
    """Sparse original pentatonic notes. This is not a recording of a published work."""

    PROGRAMS = {
        "piano": _MelodyProgram(48.0, [261.63, 293.66, 329.63, 392.0, 440.0, 523.25], 1.6),
        "classical": _MelodyProgram(40.0, [196.0, 246.94, 293.66, 329.63, 392.0], 2.2),
        "ambient": _MelodyProgram(30.0, [130.81, 164.81, 196.0, 246.94, 329.63], 4.0),
        "lullaby": _MelodyProgram(56.0, [293.66, 329.63, 349.23, 392.0, 440.0, 349.23], 1.4),
    }

    def __init__(self, program: str, gain: float, seed: int, sample_rate: int = SAMPLE_RATE) -> None:
        spec = self.PROGRAMS[program]
        self.notes = list(spec.notes)
        self.gain = gain
        self.sample_rate = sample_rate
        self.step = int(sample_rate * 60.0 / spec.bpm)
        self.decay = spec.decay
        self.rng = np.random.default_rng(seed)
        self.pos = 0
        self.next_in = 0
        self.cursor = 0
        self.active: list[_Note] = []

    def _schedule(self, frames: int) -> None:
        local = 0
        next_in = self.next_in
        while local + next_in < frames:
            local += next_in
            freq = float(self.notes[self.cursor % len(self.notes)])
            if float(self.rng.random()) < 0.25:
                freq *= 2.0
            self.cursor += 1
            attack_n = max(8, int(0.006 * self.sample_rate))
            attack = self.rng.standard_normal(attack_n) * np.exp(-np.arange(attack_n) / (attack_n / 3.0))
            self.active.append(
                _Note(
                    freq=freq,
                    onset=self.pos + local,
                    duration=int(self.decay * self.sample_rate),
                    velocity=float(self.rng.uniform(0.4, 0.8)),
                    pan=float(self.rng.uniform(0.38, 0.62)),
                    attack=attack,
                )
            )
            next_in = self.step
        self.next_in = next_in - (frames - local)
        self.pos += frames

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        self._schedule(frames)
        left = np.zeros(frames, dtype=np.float64)
        right = np.zeros(frames, dtype=np.float64)
        kept: list[_Note] = []
        block_start = self.pos - frames
        for note in self.active:
            start = max(block_start, note.onset)
            end = min(self.pos, note.onset + note.duration)
            if start >= end:
                if note.onset + note.duration > self.pos:
                    kept.append(note)
                continue
            offset = int(start - block_start)
            length = int(end - start)
            indexes = np.arange(length, dtype=np.float64)
            age = (start - note.onset) + indexes
            partial = np.zeros(length, dtype=np.float64)
            for harmonic, amplitude, decay_scale in _PARTIALS:
                stretched = harmonic * float(np.sqrt(1.0 + 0.0002 * harmonic * harmonic))
                envelope = np.exp(-age / (self.decay * decay_scale * self.sample_rate / 3.0))
                partial += (amplitude / _PARTIAL_NORM) * envelope * np.sin(2.0 * np.pi * note.freq * stretched * (note.onset + age) / self.sample_rate)
            attack_from = int(start - note.onset)
            if attack_from < note.attack.shape[0]:
                attack = note.attack[attack_from : attack_from + length]
                partial[: attack.shape[0]] += 0.35 * attack
            partial *= note.velocity
            left[offset : offset + length] += partial * float(np.cos(note.pan * np.pi / 2.0))
            right[offset : offset + length] += partial * float(np.sin(note.pan * np.pi / 2.0))
            if note.onset + note.duration > self.pos:
                kept.append(note)
        self.active = kept[-8:]
        stereo = np.column_stack([left, right]) * self.gain
        return stereo.astype(np.float32)


def _room_ir(rng: np.random.Generator, length: int, sample_rate: int) -> np.ndarray:
    impulse = np.zeros(length, dtype=np.float64)
    for _ in range(12):
        position = int(rng.integers(1, length))
        impulse[position] += float(rng.uniform(0.25, 1.0)) * float(np.exp(-3.5 * position / length))
    window = max(5, int(0.002 * sample_rate))
    if window % 2 == 0:
        window += 1
    kernel = np.hanning(window)
    kernel /= np.sum(kernel)
    impulse = np.convolve(impulse, kernel, mode="same")
    impulse *= np.exp(-3.0 * np.arange(length) / length)
    probe = rng.standard_normal(max(length * 2, 256))
    wet = np.convolve(probe, impulse, mode="same")
    scale = float(np.sqrt(np.mean(probe * probe)) / (np.sqrt(np.mean(wet * wet)) + 1e-12))
    return impulse * scale


def _convolve_block(block: np.ndarray, impulse: np.ndarray, tail: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    full = np.convolve(block, impulse)
    frames = int(block.shape[0])
    head = full[:frames].copy()
    if tail.shape[0]:
        take = min(frames, int(tail.shape[0]))
        head[:take] += tail[:take]
    new_tail = full[frames:].copy()
    if tail.shape[0] > frames:
        extra = tail[frames:]
        take = min(int(extra.shape[0]), int(new_tail.shape[0]))
        new_tail[:take] += extra[:take]
    return head, new_tail


class Room:
    """Short synthesized room. The impulse is fixed for the life of the renderer."""

    def __init__(self, inner: Renderer, mix: float, size: float, seed: int, sample_rate: int = SAMPLE_RATE) -> None:
        self.inner = inner
        self.mix = float(np.clip(mix, 0.0, 0.65))
        length = int(np.interp(float(np.clip(size, 0.0, 1.0)), [0.0, 1.0], [0.025 * sample_rate, 0.09 * sample_rate]))
        length = max(32, length)
        rng = np.random.default_rng(seed)
        self.left = _room_ir(rng, length, sample_rate)
        self.right = _room_ir(rng, length, sample_rate)
        self.tail_left = np.zeros(0, dtype=np.float64)
        self.tail_right = np.zeros(0, dtype=np.float64)

    def render(self, frames: int) -> np.ndarray:
        if frames <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        dry = self.inner.render(frames).astype(np.float64)
        wet_left, self.tail_left = _convolve_block(dry[:, 0], self.left, self.tail_left)
        wet_right, self.tail_right = _convolve_block(dry[:, 1], self.right, self.tail_right)
        mixed = dry + self.mix * np.column_stack([wet_left, wet_right])
        return mixed.astype(np.float32)


class MixLayers:
    def __init__(self, layers: list[Renderer]) -> None:
        self.layers = layers

    def render(self, frames: int) -> np.ndarray:
        mix = np.zeros((frames, 2), dtype=np.float32)
        for layer in self.layers:
            mix += layer.render(frames)
        return mix


def build_layers(recipe: dict, seed: int, sample_rate: int = SAMPLE_RATE) -> Renderer:
    """Build a renderer from a declarative recipe. Unknown types raise KeyError."""
    layers: list[Renderer] = []
    for index, spec in enumerate(recipe.get("layers", [])):
        kind = spec["type"]
        layer_seed = seed + index * 97
        gain = float(spec.get("gain", 0.2))
        if kind == "noise":
            if spec.get("lfo_hz"):
                layers.append(
                    LfoNoise(
                        spec["color"],
                        gain,
                        layer_seed,
                        float(spec["lfo_hz"]),
                        float(spec.get("lfo_depth", 0.2)),
                        sample_rate,
                    )
                )
            else:
                layers.append(NoiseLayer(spec["color"], gain, layer_seed, sample_rate))
        elif kind == "droplets":
            layers.append(
                Droplets(
                    float(spec.get("rate_hz", 2.0)),
                    gain,
                    float(spec.get("decay_ms", 50.0)),
                    layer_seed,
                    sample_rate,
                    float(spec.get("brightness", 0.8)),
                )
            )
        elif kind == "breath":
            layers.append(
                Breath(
                    float(spec.get("period_s", 4.5)),
                    gain,
                    layer_seed,
                    float(spec.get("inhale_ratio", 0.42)),
                    spec.get("color", "pink"),
                    sample_rate,
                )
            )
        elif kind == "chirps":
            layers.append(
                Chirps(
                    float(spec.get("rate_hz", 0.4)),
                    float(spec.get("f_start", 1800.0)),
                    float(spec.get("f_end", 3600.0)),
                    gain,
                    layer_seed,
                    float(spec.get("duration_ms", 160.0)),
                    sample_rate,
                )
            )
        elif kind == "ticks":
            layers.append(
                Ticks(
                    float(spec.get("rate_hz", 1.0)),
                    float(spec.get("freq", 1800.0)),
                    gain,
                    float(spec.get("decay_ms", 30.0)),
                    layer_seed,
                    sample_rate,
                    str(spec.get("timbre", "sine")),
                    int(spec.get("pulses", 6)),
                    float(spec.get("pulse_hz", 32.0)),
                )
            )
        elif kind == "heartbeat":
            layers.append(Heartbeat(float(spec.get("bpm", 60.0)), gain, layer_seed, sample_rate))
        elif kind == "melody":
            layers.append(Melody(spec.get("program", "piano"), gain, layer_seed, sample_rate))
        elif kind == "tone":
            layers.append(Tone(float(spec["frequency"]), gain, sample_rate, layer_seed))
        elif kind == "surf":
            layers.append(
                Surf(
                    gain,
                    layer_seed,
                    sample_rate,
                    float(spec.get("period_min", 7.0)),
                    float(spec.get("period_max", 12.0)),
                    float(spec.get("break_gain", 0.2)),
                )
            )
        else:
            raise KeyError(kind)
    if not layers:
        renderer: Renderer = Silence()
    elif len(layers) == 1:
        renderer = layers[0]
    else:
        renderer = MixLayers(layers)
    space = recipe.get("space")
    if space:
        renderer = Room(
            renderer,
            float(space.get("mix", 0.25)),
            float(space.get("size", 0.4)),
            seed + 17,
            sample_rate,
        )
    return renderer
