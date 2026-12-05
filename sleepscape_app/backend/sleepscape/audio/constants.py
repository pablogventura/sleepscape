"""Internal PCM format.

The slider law is defined here so the UI, the API and the mixer share one curve:
linear gain = slider ** SLIDER_EXPONENT, with slider in [0, 1]. Zero is silence.
"""

SAMPLE_RATE = 44_100
CHANNELS = 2
BLOCK_SIZE = 1024
SLIDER_EXPONENT = 2.5
LIMITER_CEILING_DBFS = -3.0
DEFAULT_MASTER_LINEAR = 0.15
# A slider keeps moving for a few seconds. Half a second still sounded like a step on the speaker.
GAIN_SMOOTH_SECONDS = 3.0


def slider_to_gain(slider: float) -> float:
    """Map a slider position to a linear amplitude."""
    if slider <= 0.0:
        return 0.0
    if slider >= 1.0:
        return 1.0
    return float(slider**SLIDER_EXPONENT)


def gain_to_slider(gain: float) -> float:
    """Inverse of slider_to_gain, used for factory preset defaults."""
    if gain <= 0.0:
        return 0.0
    if gain >= 1.0:
        return 1.0
    return float(gain ** (1.0 / SLIDER_EXPONENT))


def ceiling_linear(ceiling_dbfs: float = LIMITER_CEILING_DBFS) -> float:
    """Convert a dBFS ceiling to a linear peak."""
    return float(10.0 ** (ceiling_dbfs / 20.0))
