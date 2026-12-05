"""Sum of renderers with independent smoothed gains, pan, solo and a master limiter."""

from dataclasses import dataclass, field

import numpy as np

from sleepscape.audio.constants import (
    DEFAULT_MASTER_LINEAR,
    SAMPLE_RATE,
    gain_to_slider,
    slider_to_gain,
)
from sleepscape.audio.dynamics import BlockMetrics, Limiter, LinearFade, OnePole, apply_pan, sanitize
from sleepscape.audio.layers import Renderer, Silence


@dataclass
class MixerChannel:
    source_id: str
    renderer: Renderer
    slider: float = 0.0
    muted: bool = False
    solo: bool = False
    pan: float = 0.0
    enabled: bool = True
    smoother: OnePole = field(default_factory=lambda: OnePole(0.0))

    def target_gain(self) -> float:
        if self.muted or not self.enabled:
            return 0.0
        return slider_to_gain(self.slider)


class Mixer:
    def __init__(self, sample_rate: int = SAMPLE_RATE, ceiling_dbfs: float = -3.0) -> None:
        self.sample_rate = sample_rate
        self.channels: list[MixerChannel] = []
        self.master_slider = gain_to_slider(DEFAULT_MASTER_LINEAR)
        self.master_muted = False
        self.master_smoother = OnePole(0.0)
        self.fade = LinearFade(0.0)
        self.limiter = Limiter(ceiling_dbfs=ceiling_dbfs, sample_rate=sample_rate)
        self.metrics = BlockMetrics()
        self.nonfinite_total = 0

    def add(self, channel: MixerChannel, *, from_silence: bool = False) -> None:
        start = 0.0 if from_silence else channel.target_gain()
        channel.smoother = OnePole(start)
        self.channels.append(channel)

    def replace_renderer(self, source_id: str, renderer: Renderer) -> None:
        for channel in self.channels:
            if channel.source_id == source_id:
                channel.renderer = renderer
                return
        raise KeyError(source_id)

    def render(self, frames: int) -> np.ndarray:
        solos = [channel for channel in self.channels if channel.solo and channel.enabled]
        selected = solos if solos else [channel for channel in self.channels if channel.enabled]
        mix = np.zeros((frames, 2), dtype=np.float32)
        nonfinite = 0
        for channel in selected:
            rendered = channel.renderer.render(frames)
            audio, bad = sanitize(rendered, frames)
            nonfinite += bad
            gains = channel.smoother.render(frames, channel.target_gain())
            mix += apply_pan(audio, channel.pan) * gains[:, None]
        master_target = 0.0 if self.master_muted else slider_to_gain(self.master_slider)
        master = self.master_smoother.render(frames, master_target)
        mix *= master[:, None]
        mix *= self.fade.render(frames)[:, None]
        limited = self.limiter.process(mix)
        cleaned, bad_after = sanitize(limited, frames)
        nonfinite += bad_after
        self.nonfinite_total += nonfinite
        self.metrics.push(cleaned, nonfinite)
        return cleaned

    def active_ids(self) -> list[str]:
        solos = [channel.source_id for channel in self.channels if channel.solo and channel.enabled]
        if solos:
            return solos
        return [channel.source_id for channel in self.channels if channel.enabled and not channel.muted]


def constant_renderer(value: float) -> Renderer:
    class _Constant:
        def render(self, frames: int) -> np.ndarray:
            block = np.full((frames, 2), np.float32(value), dtype=np.float32)
            return block

    return _Constant()


def silence_renderer() -> Renderer:
    return Silence()
