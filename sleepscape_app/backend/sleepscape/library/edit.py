"""Local edits for a recording. Nothing here uploads the audio anywhere."""

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE


def remove_dc(audio: np.ndarray) -> np.ndarray:
    if audio.size == 0:
        return audio
    return (audio - audio.mean(axis=0, keepdims=True)).astype(np.float32)


def trim(audio: np.ndarray, start_seconds: float, end_seconds: float | None, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    start = max(0, int(start_seconds * sample_rate))
    end = audio.shape[0] if end_seconds is None else max(start, int(end_seconds * sample_rate))
    return audio[start:end].copy()


def apply_fades(audio: np.ndarray, seconds: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    if audio.shape[0] == 0 or seconds <= 0:
        return audio
    length = min(int(seconds * sample_rate), audio.shape[0] // 2)
    if length <= 0:
        return audio
    out = audio.copy()
    ramp = np.linspace(0.0, 1.0, length, dtype=np.float32)[:, None]
    out[:length] *= ramp
    out[-length:] *= ramp[::-1]
    return out


def normalize_peak(
    audio: np.ndarray,
    target_dbfs: float = -6.0,
    max_boost_db: float = 12.0,
) -> np.ndarray:
    """Raise or lower the peak toward a conservative target.

    The boost is capped so a near-silent file does not become loud. This runs
    only when the user asks for it.
    """
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 1e-8:
        return audio
    target = float(10.0 ** (target_dbfs / 20.0))
    gain = min(target / peak, float(10.0 ** (max_boost_db / 20.0)))
    return np.clip(audio * np.float32(gain), -1.0, 1.0).astype(np.float32)


def loopify(audio: np.ndarray, crossfade_seconds: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    if audio.shape[0] < 8 or crossfade_seconds <= 0:
        return audio
    fade = min(int(crossfade_seconds * sample_rate), audio.shape[0] // 4)
    if fade <= 0:
        return audio
    out = audio.copy()
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
    blended = audio[-fade:] * (1.0 - ramp) + audio[:fade] * ramp
    out[:fade] = blended
    return out[:-fade]
