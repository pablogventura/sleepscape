"""Realtime block clock.

Durations use time.monotonic so a step of the civil clock does not stretch or
skip audio. The consumer receives float32 stereo blocks of the configured size.
"""

import threading
import time
from collections.abc import Callable

import numpy as np

from sleepscape.audio.constants import BLOCK_SIZE, SAMPLE_RATE
from sleepscape.audio.mixer import Mixer


class RealtimeEngine:
    def __init__(
        self,
        mixer: Mixer,
        consumer: Callable[[np.ndarray], None],
        sample_rate: int = SAMPLE_RATE,
        block_size: int = BLOCK_SIZE,
    ) -> None:
        self.mixer = mixer
        self.consumer = consumer
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.underruns = 0
        self.blocks = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="sleepscape-audio", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def render_offline(self, frames: int) -> np.ndarray:
        """Pull audio as fast as possible. Used by tests and by the acoustic harness."""
        parts: list[np.ndarray] = []
        remaining = frames
        while remaining > 0:
            take = min(self.block_size, remaining)
            parts.append(self.mixer.render(take))
            remaining -= take
        if not parts:
            return np.zeros((0, 2), dtype=np.float32)
        return np.concatenate(parts, axis=0)

    def _run(self) -> None:
        block_dt = self.block_size / self.sample_rate
        next_time = time.monotonic()
        while not self._stop.is_set():
            block = self.mixer.render(self.block_size)
            try:
                self.consumer(block)
            except Exception:
                self.underruns += 1
            self.blocks += 1
            next_time += block_dt
            delay = next_time - time.monotonic()
            if delay > 0:
                if self._stop.wait(delay):
                    return
            else:
                self.underruns += 1
                next_time = time.monotonic()
