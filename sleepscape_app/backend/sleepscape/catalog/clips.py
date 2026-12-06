"""Bundled loops played instead of rendering a factory recipe live."""

from pathlib import Path

CLIP_DIR = Path(__file__).resolve().parent / "clips"
BUNDLED_CROSSFADE_SECONDS = 1.0


def bundled_clip(source_id: str) -> Path | None:
    path = CLIP_DIR / f"{source_id}.wav"
    if path.is_file() and path.stat().st_size > 0:
        return path
    return None
