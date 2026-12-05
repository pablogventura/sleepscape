"""IEC 61672-1 A-weighting and its inverse.

Grey noise in SleepScape is white noise shaped by the inverse of this curve,
plus a high-pass and low-pass guard band. It is an equal-loudness approximation,
not a phon-by-phon ISO 226 implementation.
"""

import numpy as np

_F1 = 20.598997
_F2 = 107.65265
_F3 = 737.86223
_F4 = 12194.217


def a_weighting_db(frequency_hz: np.ndarray) -> np.ndarray:
    """Return A-weighting in dB, normalized so 1 kHz is about 0 dB."""
    freq = np.maximum(np.asarray(frequency_hz, dtype=np.float64), 1e-6)
    squared = freq * freq
    numerator = (_F4 * _F4) * (squared * squared)
    denominator = (
        (squared + _F1 * _F1)
        * np.sqrt((squared + _F2 * _F2) * (squared + _F3 * _F3))
        * (squared + _F4 * _F4)
    )
    weighted = numerator / denominator
    ref = _reference_at_1k()
    return 20.0 * np.log10(weighted / ref)


def inverse_a_weighting_amplitude(frequency_hz: np.ndarray) -> np.ndarray:
    """Linear amplitude gain that undoes A-weighting."""
    return np.power(10.0, -a_weighting_db(frequency_hz) / 20.0)


def _reference_at_1k() -> float:
    squared = 1000.0 * 1000.0
    numerator = (_F4 * _F4) * (squared * squared)
    denominator = (
        (squared + _F1 * _F1)
        * np.sqrt((squared + _F2 * _F2) * (squared + _F3 * _F3))
        * (squared + _F4 * _F4)
    )
    return float(numerator / denominator)
