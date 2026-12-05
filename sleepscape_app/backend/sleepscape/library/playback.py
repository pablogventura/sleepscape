"""Playlist and looping clip playback.

Disk work happens before a clip is armed. The audio thread only slices arrays
that are already in memory. Removing the current item resets the cursor instead
of raising.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE


@dataclass
class Clip:
    clip_id: str
    samples: np.ndarray
    gain: float = 1.0
    trim_start: int = 0
    trim_end: int | None = None
    enabled: bool = True

    def audible(self) -> np.ndarray:
        end = self.trim_end if self.trim_end is not None else self.samples.shape[0]
        start = min(max(0, self.trim_start), max(0, end))
        end = max(start, min(end, self.samples.shape[0]))
        view = self.samples[start:end]
        if view.size == 0:
            return np.zeros((0, 2), dtype=np.float32)
        return (view * np.float32(self.gain)).astype(np.float32, copy=False)


@dataclass
class PlaylistSettings:
    shuffle: bool = False
    repeat: str = "all"  # one, all, none
    crossfade_seconds: float = 0.0
    gap_seconds: float = 0.0
    gap_random_seconds: float = 0.0
    fade_in_seconds: float = 0.0
    fade_out_seconds: float = 0.0
    normalize: bool = False
    avoid_immediate_repeat: bool = True


class PlaylistPlayer:
    def __init__(
        self,
        clips: list[Clip],
        settings: PlaylistSettings | None = None,
        seed: int = 1,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.settings = settings or PlaylistSettings()
        self.sample_rate = sample_rate
        self.rng = np.random.default_rng(seed)
        self._clips = list(clips)
        self.order: list[int] = []
        self.order_pos = 0
        self.sample_pos = 0
        self.gap_left = 0
        self.current_label = ""
        self._rebuild_order(initial=True)

    def set_clips(self, clips: list[Clip]) -> None:
        self._clips = list(clips)
        self._rebuild_order(initial=False)

    def _enabled_indexes(self) -> list[int]:
        return [index for index, clip in enumerate(self._clips) if clip.enabled and clip.audible().shape[0] > 0]

    def _rebuild_order(self, initial: bool) -> None:
        indexes = self._enabled_indexes()
        if not indexes:
            self.order = []
            self.order_pos = 0
            self.sample_pos = 0
            self.current_label = ""
            return
        if self.settings.shuffle:
            shuffled = indexes[:]
            self.rng.shuffle(shuffled)
            if (
                self.settings.avoid_immediate_repeat
                and self.order
                and shuffled
                and len(shuffled) > 1
                and shuffled[0] == self.order[-1]
            ):
                shuffled.append(shuffled.pop(0))
            self.order = shuffled
        else:
            self.order = indexes
        if not initial and self.order_pos >= len(self.order):
            self.order_pos = 0
            self.sample_pos = 0
        if self.order_pos >= len(self.order):
            self.order_pos = 0
            self.sample_pos = 0

    def current_clip(self) -> Clip | None:
        if not self.order or self.order_pos >= len(self.order):
            return None
        index = self.order[self.order_pos]
        if index >= len(self._clips):
            return None
        return self._clips[index]

    def skip(self, direction: int = 1) -> None:
        if not self.order:
            return
        self.order_pos = (self.order_pos + direction) % len(self.order)
        self.sample_pos = 0
        self.gap_left = 0

    def render(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, 2), dtype=np.float32)
        filled = 0
        guard = 0
        while filled < frames and guard < 8:
            guard += 1
            if self.gap_left > 0:
                take = min(self.gap_left, frames - filled)
                self.gap_left -= take
                filled += take
                continue
            clip = self.current_clip()
            if clip is None:
                self._rebuild_order(initial=False)
                clip = self.current_clip()
                if clip is None:
                    break
            audio = clip.audible()
            if audio.shape[0] == 0:
                self._advance()
                continue
            self.current_label = clip.clip_id
            remaining = audio.shape[0] - self.sample_pos
            if remaining <= 0:
                self._advance()
                continue
            crossfade = self._crossfade_samples(audio.shape[0])
            take = min(frames - filled, remaining)
            piece = audio[self.sample_pos : self.sample_pos + take]
            if crossfade > 0 and remaining <= crossfade:
                nxt = self._peek_next()
                if nxt is not None:
                    nxt_audio = nxt.audible()
                    fade_len = min(take, nxt_audio.shape[0], crossfade)
                    if fade_len > 0:
                        fade_out = np.linspace(1.0, 0.0, fade_len, dtype=np.float32)
                        fade_in = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
                        head = piece.copy()
                        head[:fade_len] *= fade_out[:, None]
                        incoming = nxt_audio[:fade_len] * fade_in[:, None]
                        head[:fade_len] += incoming
                        piece = head
            out[filled : filled + piece.shape[0]] += piece
            self.sample_pos += take
            filled += take
            if self.sample_pos >= audio.shape[0]:
                self._advance()
        return out

    def _crossfade_samples(self, clip_frames: int) -> int:
        requested = int(self.settings.crossfade_seconds * self.sample_rate)
        return max(0, min(requested, clip_frames // 2))

    def _peek_next(self) -> Clip | None:
        if not self.order:
            return None
        if self.settings.repeat == "one":
            index = self.order[self.order_pos]
        else:
            nxt = self.order_pos + 1
            if nxt >= len(self.order):
                if self.settings.repeat == "none":
                    return None
                nxt = 0
            index = self.order[nxt]
        if index >= len(self._clips):
            return None
        return self._clips[index]

    def _advance(self) -> None:
        if self.settings.repeat == "one":
            self.sample_pos = 0
            return
        self.order_pos += 1
        self.sample_pos = 0
        if self.order_pos >= len(self.order):
            if self.settings.repeat == "none":
                self.order = []
                return
            self._rebuild_order(initial=False)
        gap = self.settings.gap_seconds
        if self.settings.gap_random_seconds > 0:
            gap += float(self.rng.uniform(0.0, self.settings.gap_random_seconds))
        self.gap_left = int(gap * self.sample_rate)


class LoopPlayer:
    """Loop a clip with a short equal-length crossfade at the boundary."""

    def __init__(self, clip: Clip, crossfade_seconds: float = 0.02, sample_rate: int = SAMPLE_RATE) -> None:
        self.audio = clip.audible()
        self.pos = 0
        self.crossfade = 0
        if self.audio.shape[0] > 8:
            self.crossfade = min(int(crossfade_seconds * sample_rate), self.audio.shape[0] // 4)

    def render(self, frames: int) -> np.ndarray:
        if self.audio.shape[0] == 0:
            return np.zeros((frames, 2), dtype=np.float32)
        out = np.zeros((frames, 2), dtype=np.float32)
        length = self.audio.shape[0]
        filled = 0
        while filled < frames:
            take = min(frames - filled, length - self.pos)
            out[filled : filled + take] = self.audio[self.pos : self.pos + take]
            self.pos += take
            filled += take
            if self.pos >= length:
                self.pos = 0
                if self.crossfade > 0 and filled < frames:
                    fade = min(self.crossfade, frames - filled, length)
                    fade_in = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
                    fade_out = 1.0 - fade_in
                    head = self.audio[:fade]
                    tail = self.audio[-fade:]
                    mixed = tail * fade_out + head * fade_in
                    out[filled : filled + fade] = mixed
                    self.pos = fade
                    filled += fade
        return out


class CompositePlayer:
    def __init__(self, children: list[tuple[RendererProto, float]]) -> None:
        self.children = children

    def render(self, frames: int) -> np.ndarray:
        mix = np.zeros((frames, 2), dtype=np.float32)
        for child, gain in self.children:
            mix += child.render(frames) * np.float32(gain)
        return mix


class ScheduledPlayer:
    """Gate a child on and off. The clock is the number of rendered samples, not the civil time."""

    def __init__(
        self,
        child: RendererProto,
        on_seconds: float,
        off_seconds: float,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        self.child = child
        self.on_samples = max(1, int(on_seconds * sample_rate))
        self.off_samples = max(0, int(off_seconds * sample_rate))
        self.pos = 0

    def render(self, frames: int) -> np.ndarray:
        audio = self.child.render(frames)
        cycle = self.on_samples + self.off_samples
        indexes = (self.pos + np.arange(frames)) % cycle
        self.pos += frames
        gate = (indexes < self.on_samples).astype(np.float32)
        return audio * gate[:, None]


class RendererProto(Protocol):
    def render(self, frames: int) -> np.ndarray: ...
