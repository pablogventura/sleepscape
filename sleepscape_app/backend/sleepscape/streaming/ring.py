"""MP3 frame ring shared by every listener of one session."""

import threading
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class EncodedFrame:
    sequence: int
    payload: bytes


class FrameRing:
    """Bounded queue of complete MP3 frames.

    A new listener starts at a real frame boundary (every stored item is one
    frame). If a listener falls behind the ring, it is told to resync instead
    of growing memory.
    """

    def __init__(self, max_frames: int = 256) -> None:
        self.max_frames = max_frames
        self._frames: deque[EncodedFrame] = deque(maxlen=max_frames)
        self._condition = threading.Condition()
        self.published = 0
        self.gaps = 0
        self.listeners = 0

    def publish(self, payload: bytes) -> None:
        with self._condition:
            self.published += 1
            self._frames.append(EncodedFrame(self.published, payload))
            self._condition.notify_all()

    def latest_sequence(self) -> int:
        with self._condition:
            if not self._frames:
                return 0
            return self._frames[-1].sequence

    def wait_next(self, after_sequence: int, timeout: float) -> EncodedFrame | None:
        with self._condition:
            if self._frames and after_sequence < self._frames[0].sequence - 1:
                self.gaps += 1
                after_sequence = self._frames[0].sequence - 1
            while True:
                for frame in self._frames:
                    if frame.sequence > after_sequence:
                        return frame
                if not self._condition.wait(timeout=timeout):
                    return None
