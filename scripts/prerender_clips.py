"""Render factory recipes that have no bundled recording to a 16-bit WAV loop.

Existing files are left in place, including third-party recordings.
"""

from __future__ import annotations

import hashlib
import sys
import wave
from pathlib import Path

import numpy as np

from sleepscape.audio.constants import SAMPLE_RATE
from sleepscape.audio.layers import build_layers
from sleepscape.catalog.clips import CLIP_DIR
from sleepscape.catalog.factory import factory_sources

SECONDS = 90
FRAME = 1024


def _seed(source_id: str) -> int:
    return int(hashlib.sha256(source_id.encode()).hexdigest()[:8], 16)


def _write(source_id: str, recipe: dict, dest: Path) -> None:
    renderer = build_layers(recipe, seed=_seed(source_id))
    remaining = SECONDS * SAMPLE_RATE
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        while remaining:
            count = min(FRAME, remaining)
            audio = np.clip(renderer.render(count), -1.0, 1.0)
            frames = (audio * 32767.0).astype(np.int16)
            handle.writeframes(np.ascontiguousarray(frames).tobytes())
            remaining -= count
    if dest.stat().st_size <= 44:
        raise RuntimeError(f"empty wav for {source_id}")


def main() -> None:
    CLIP_DIR.mkdir(parents=True, exist_ok=True)
    pending = []
    for source in factory_sources():
        dest = CLIP_DIR / f"{source['id']}.wav"
        if dest.is_file() and dest.stat().st_size > 44:
            print(f"keep {source['id']}", flush=True)
            continue
        pending.append((source, dest))
    for index, (source, dest) in enumerate(pending, start=1):
        print(f"render {index}/{len(pending)} {source['id']}", flush=True)
        partial = dest.with_name(dest.stem + ".partial.wav")
        _write(source["id"], source["recipe"], partial)
        partial.replace(dest)
    print(f"done {len(pending)} rendered", flush=True)


if __name__ == "__main__":
    sys.exit(main())
