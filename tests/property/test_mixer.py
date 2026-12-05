"""Invariants that should hold for arbitrary mixer settings."""

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from sleepscape.audio.constants import ceiling_linear
from sleepscape.audio.dynamics import OnePole
from sleepscape.audio.layers import Tone
from sleepscape.audio.mixer import Mixer, MixerChannel


@given(
    sliders=st.lists(st.floats(0.0, 1.0), min_size=1, max_size=4),
    frames=st.integers(min_value=1, max_value=2048),
)
@settings(max_examples=20, deadline=None)
def test_mixer_output_is_finite_and_limited(sliders: list[float], frames: int) -> None:
    mixer = Mixer(ceiling_dbfs=-3.0)
    for index, slider in enumerate(sliders):
        mixer.add(MixerChannel(f"s{index}", Tone(200.0 + index * 100, amplitude=1.0), slider=slider))
    mixer.master_slider = 1.0
    mixer.master_smoother = OnePole(1.0)
    mixer.fade.level = 1.0
    mixer.fade.target = 1.0
    audio = mixer.render(frames)
    assert audio.shape == (frames, 2)
    assert np.isfinite(audio).all()
    assert float(np.max(np.abs(audio))) <= ceiling_linear(-3.0) + 1e-4
