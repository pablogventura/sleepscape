"""Playlist crossfade and removal while rendering."""

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.library.playback import Clip, PlaylistPlayer, PlaylistSettings


def _tone(frequency: float, seconds: float) -> np.ndarray:
    frames = int(seconds * SAMPLE_RATE)
    times = np.arange(frames) / SAMPLE_RATE
    wave = (0.2 * np.sin(2 * np.pi * frequency * times)).astype(np.float32)
    return np.column_stack([wave, wave])


def test_crossfade_contains_both_tones() -> None:
    clips = [Clip("a", _tone(440, 0.4)), Clip("b", _tone(1000, 0.4))]
    player = PlaylistPlayer(clips, PlaylistSettings(crossfade_seconds=0.1, repeat="none"), seed=1)
    audio = np.concatenate([player.render(1024) for _ in range(20)])
    spectrum = np.abs(np.fft.rfft(audio[:, 0]))
    freqs = np.fft.rfftfreq(audio.shape[0], 1 / SAMPLE_RATE)
    assert spectrum[np.argmin(np.abs(freqs - 440))] > 1
    assert spectrum[np.argmin(np.abs(freqs - 1000))] > 1


def test_removing_the_current_clip_does_not_crash() -> None:
    clips = [Clip("a", _tone(440, 0.3)), Clip("b", _tone(880, 0.3))]
    player = PlaylistPlayer(clips, PlaylistSettings(repeat="all"), seed=2)
    player.render(1000)
    player.set_clips([clips[1]])
    audio = player.render(2000)
    assert np.isfinite(audio).all()
