"""Procedural layers used by the factory catalog.

Every layer renders stereo float32 and keeps its phase, schedule and overlap
between blocks, so a long render matches the same audio split into small blocks.
"""

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.audio.spectral import SpectralNoise


class Renderer(Protocol):
    def render(self, frames: int) -> np.ndarray: ...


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


class LfoNoise:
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

    def render(self, frames: int) -> np.ndarray:
        audio = self.inner.render(frames)
        times = (self.pos + np.arange(frames, dtype=np.float64)) / self.sample_rate
        self.pos += frames
        mod = 1.0 + self.lfo_depth * np.sin(2.0 * np.pi * self.lfo_hz * times)
        mod = np.clip(mod, 0.0, None).astype(np.float32)
        return audio * mod[:, None]


class Droplets:
    """Sparse decaying noise bursts. The wait time and an unfinished burst survive blocks."""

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
        self.brightness = brightness
        self.rng = np.random.default_rng(seed)
        self.wait = int(self.rng.exponential(self.sample_rate / self.rate_hz))
        self.tail = np.zeros((0, 2), dtype=np.float32)

    def _burst(self) -> np.ndarray:
        length = self.decay_samples
        white = self.rng.standard_normal((length, 2))
        bright = np.diff(white, axis=0, prepend=white[:1])
        mixed = (1.0 - self.brightness) * white + self.brightness * bright
        decay = np.exp(-np.arange(length) / (length / 4.0)).astype(np.float32)
        return (mixed * decay[:, None] * self.gain).astype(np.float32)

    def render(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, 2), dtype=np.float32)
        if self.tail.size:
            take = min(frames, self.tail.shape[0])
            out[:take] += self.tail[:take]
            self.tail = self.tail[take:]
        cursor = 0
        wait = self.wait
        mean_gap = self.sample_rate / self.rate_hz
        while cursor + wait < frames:
            cursor += wait
            burst = self._burst()
            end = min(frames, cursor + burst.shape[0])
            out[cursor:end] += burst[: end - cursor]
            if end < cursor + burst.shape[0]:
                self.tail = burst[end - cursor :]
            wait = max(1, int(self.rng.exponential(mean_gap)))
        self.wait = wait - (frames - cursor)
        return out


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
        self.period = max(1, int(period_s * sample_rate))
        self.inhale = max(1, int(self.period * inhale_ratio))
        self.gain = gain
        self.sample_rate = sample_rate
        self.pos = 0
        self.noise = SpectralNoise(color, seed=seed, sample_rate=sample_rate, target_rms=0.15)

    def render(self, frames: int) -> np.ndarray:
        phase = (self.pos + np.arange(frames)) % self.period
        self.pos += frames
        inhale = np.sin(np.pi * np.clip(phase / self.inhale, 0.0, 1.0))
        exhale_len = max(1, self.period - self.inhale)
        exhale = np.sin(np.pi * np.clip((phase - self.inhale) / exhale_len, 0.0, 1.0))
        envelope = np.where(phase < self.inhale, inhale, exhale).astype(np.float32)
        envelope = np.clip(envelope, 0.0, None) ** np.float32(1.3)
        return self.noise.render(frames) * envelope[:, None] * np.float32(self.gain)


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
        self.rate_hz = max(rate_hz, 0.05)
        self.f_start = f_start
        self.f_end = f_end
        self.gain = gain
        self.duration = max(8, int(duration_ms * sample_rate / 1000.0))
        self.sample_rate = sample_rate
        self.rng = np.random.default_rng(seed)
        self.wait = int(self.rng.exponential(sample_rate / self.rate_hz))
        self.tail = np.zeros(0, dtype=np.float32)

    def _chirp(self) -> np.ndarray:
        length = self.duration
        start = self.f_start * float(self.rng.uniform(0.85, 1.15))
        end = self.f_end * float(self.rng.uniform(0.85, 1.15))
        freq = np.linspace(start, end, length)
        phase = np.cumsum(2.0 * np.pi * freq / self.sample_rate)
        env = np.sin(np.pi * np.arange(length) / length)
        return (self.gain * env * np.sin(phase)).astype(np.float32)

    def render(self, frames: int) -> np.ndarray:
        mono = np.zeros(frames, dtype=np.float32)
        if self.tail.size:
            take = min(frames, self.tail.size)
            mono[:take] += self.tail[:take]
            self.tail = self.tail[take:]
        cursor = 0
        wait = self.wait
        mean_gap = self.sample_rate / self.rate_hz
        while cursor + wait < frames:
            cursor += wait
            chirp = self._chirp()
            end = min(frames, cursor + chirp.size)
            mono[cursor:end] += chirp[: end - cursor]
            if end < cursor + chirp.size:
                self.tail = chirp[end - cursor :]
            wait = max(1, int(self.rng.exponential(mean_gap)))
        self.wait = wait - (frames - cursor)
        stereo = np.column_stack([mono, mono * np.float32(0.9)])
        return stereo


class Ticks:
    def __init__(
        self,
        rate_hz: float,
        freq: float,
        gain: float,
        decay_ms: float,
        seed: int,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.period = max(1, int(sample_rate / max(rate_hz, 0.05)))
        self.freq = freq
        self.gain = gain
        self.decay = max(4, int(decay_ms * sample_rate / 1000.0))
        self.sample_rate = sample_rate
        self.pos = 0
        self.rng = np.random.default_rng(seed)

    def render(self, frames: int) -> np.ndarray:
        mono = np.zeros(frames, dtype=np.float32)
        start = self.pos
        first = (self.period - (start % self.period)) % self.period
        for onset in range(int(first), frames, self.period):
            length = min(self.decay, frames - onset)
            t = np.arange(length, dtype=np.float64)
            env = np.exp(-t / (self.decay / 5.0))
            jitter = 1.0 + float(self.rng.uniform(-0.01, 0.01))
            mono[onset : onset + length] += (
                self.gain * env * np.sin(2.0 * np.pi * self.freq * jitter * t / self.sample_rate)
            ).astype(np.float32)
        self.pos += frames
        return np.column_stack([mono, mono])


class Heartbeat:
    def __init__(self, bpm: float, gain: float, seed: int, sample_rate: int = SAMPLE_RATE) -> None:
        self.period = max(1, int(sample_rate * 60.0 / max(bpm, 20.0)))
        self.gain = gain
        self.sample_rate = sample_rate
        self.pos = 0
        self.rng = np.random.default_rng(seed)

    def render(self, frames: int) -> np.ndarray:
        mono = np.zeros(frames, dtype=np.float32)
        gap = int(0.12 * self.sample_rate)
        block_start = self.pos
        block_end = self.pos + frames
        for offset, level in ((0, 1.0), (gap, 0.65)):
            first = 0 if block_start <= offset else (block_start - offset + self.period - 1) // self.period
            event = first * self.period + offset
            while event < block_end:
                if event >= block_start:
                    onset = int(event - block_start)
                    length = min(int(0.08 * self.sample_rate), frames - onset)
                    if length > 0:
                        t = np.arange(length, dtype=np.float64)
                        env = np.exp(-t / (0.02 * self.sample_rate))
                        mono[onset : onset + length] += (
                            self.gain * level * env * np.sin(2.0 * np.pi * 55.0 * t / self.sample_rate)
                        ).astype(np.float32)
                event += self.period
        self.pos += frames
        return np.column_stack([mono, mono])


@dataclass(frozen=True)
class _MelodyProgram:
    bpm: float
    notes: list[float]
    decay: float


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
        self.active: list[tuple[float, int, int, float]] = []

    def render(self, frames: int) -> np.ndarray:
        mono = np.zeros(frames, dtype=np.float64)
        local = 0
        next_in = self.next_in
        while local + next_in < frames:
            local += next_in
            freq = float(self.notes[self.cursor % len(self.notes)])
            if self.rng.random() < 0.25:
                freq *= 2.0
            self.cursor += 1
            duration = int(self.decay * self.sample_rate)
            self.active.append((freq, self.pos + local, duration, float(self.rng.uniform(0.4, 0.8))))
            next_in = self.step
        self.next_in = next_in - (frames - local)
        self.pos += frames
        kept: list[tuple[float, int, int, float]] = []
        block_start = self.pos - frames
        for freq, onset, duration, velocity in self.active:
            start = max(block_start, onset)
            end = min(self.pos, onset + duration)
            if start >= end:
                if onset + duration > self.pos:
                    kept.append((freq, onset, duration, velocity))
                continue
            offset = int(start - block_start)
            length = int(end - start)
            t = np.arange(length, dtype=np.float64)
            age = (start - onset) + t
            env = np.exp(-age / (self.decay * self.sample_rate / 3.0))
            mono[offset : offset + length] += velocity * env * np.sin(
                2.0 * np.pi * freq * (onset + age) / self.sample_rate
            )
            if onset + duration > self.pos:
                kept.append((freq, onset, duration, velocity))
        self.active = kept[-8:]
        stereo = (mono * self.gain).astype(np.float32)
        return np.column_stack([stereo, stereo])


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
                )
            )
        elif kind == "heartbeat":
            layers.append(Heartbeat(float(spec.get("bpm", 60.0)), gain, layer_seed, sample_rate))
        elif kind == "melody":
            layers.append(Melody(spec.get("program", "piano"), gain, layer_seed, sample_rate))
        elif kind == "tone":
            layers.append(Tone(float(spec["frequency"]), gain, sample_rate, layer_seed))
        else:
            raise KeyError(kind)
    if not layers:
        return Silence()
    if len(layers) == 1:
        return layers[0]
    return MixLayers(layers)
