"""Decode audio files with FFmpeg without invoking a shell."""

import hashlib
import subprocess
import wave
from pathlib import Path

import numpy as np

from sleepscape.audio.constants import CHANNELS, SAMPLE_RATE


class DecodeError(RuntimeError):
    pass


def file_sha256(path: Path, chunk: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            data = handle.read(chunk)
            if not data:
                break
            digest.update(data)
    return digest.hexdigest()


def read_s16_stereo(path: Path, sample_rate: int = SAMPLE_RATE) -> np.ndarray | None:
    """Read a 16-bit stereo WAV that is already at the engine rate. Other files return None."""
    if path.suffix.lower() != ".wav":
        return None
    try:
        with wave.open(str(path), "rb") as handle:
            if handle.getnchannels() != CHANNELS or handle.getsampwidth() != 2 or handle.getframerate() != sample_rate:
                return None
            raw = handle.readframes(handle.getnframes())
    except (wave.Error, EOFError, OSError):
        return None
    audio = np.frombuffer(raw, dtype="<i2")
    if audio.size < 2 or audio.size % 2:
        return None
    scaled = audio.reshape(-1, 2).astype(np.float32)
    scaled *= np.float32(1.0 / 32768.0)
    return scaled


def decode_to_stereo(path: Path, sample_rate: int = SAMPLE_RATE, timeout: float = 60.0) -> np.ndarray:
    """Return float32 stereo PCM at the engine sample rate."""
    native = read_s16_stereo(path, sample_rate)
    if native is not None:
        return native
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(path),
        "-f",
        "f32le",
        "-ac",
        str(CHANNELS),
        "-ar",
        str(sample_rate),
        "pipe:1",
    ]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise DecodeError(f"ffmpeg timed out while decoding {path.name}") from exc
    if completed.returncode != 0 or not completed.stdout:
        message = completed.stderr.decode("utf-8", errors="replace")[-400:]
        raise DecodeError(message.strip() or f"ffmpeg could not decode {path.name}")
    audio = np.frombuffer(completed.stdout, dtype=np.float32)
    if audio.size < 2 or audio.size % 2:
        raise DecodeError(f"decoded audio from {path.name} is empty or truncated")
    return audio.reshape(-1, 2).copy()


def probe(path: Path, timeout: float = 20.0) -> dict[str, str]:
    command = [
        "ffprobe",
        "-hide_banner",
        "-loglevel",
        "error",
        "-show_entries",
        "format=duration,format_name:stream=codec_name,sample_rate,channels",
        "-of",
        "default=noprint_wrappers=1",
        str(path),
    ]
    completed = subprocess.run(command, check=False, capture_output=True, timeout=timeout)
    if completed.returncode != 0:
        raise DecodeError(completed.stderr.decode("utf-8", errors="replace")[-400:])
    info: dict[str, str] = {}
    for line in completed.stdout.decode("utf-8", errors="replace").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            info[key] = value
    return info


def write_wav(path: Path, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
    """Write stereo float32 audio as 16-bit WAV."""
    clipped = np.clip(audio, -1.0, 1.0)
    frames = (clipped * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(CHANNELS)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(frames.tobytes())
