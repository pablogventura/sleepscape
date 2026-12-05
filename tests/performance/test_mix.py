"""The mixer keeps up with several generators on this machine."""

import time

import numpy as np
import pytest

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.audio.engine import RealtimeEngine
from sleepscape.audio.layers import NoiseLayer
from sleepscape.audio.mixer import Mixer, MixerChannel

pytestmark = pytest.mark.performance


def test_eight_noise_layers_render_two_seconds() -> None:
    mixer = Mixer()
    for index, kind in enumerate(["white", "pink", "brown", "blue", "violet", "grey", "pink", "brown"]):
        channel = MixerChannel(f"src_{index}", NoiseLayer(kind, gain=0.2, seed=index + 1), slider=0.3, enabled=True)
        channel.smoother.value = channel.target_gain()
        mixer.channels.append(channel)
    mixer.master_smoother.value = 0.2
    engine = RealtimeEngine(mixer, consumer=lambda _block: None)
    started = time.perf_counter()
    audio = engine.render_offline(SAMPLE_RATE * 2)
    elapsed = time.perf_counter() - started
    assert audio.shape == (SAMPLE_RATE * 2, 2)
    assert np.isfinite(audio).all()
    assert elapsed < 8.0
