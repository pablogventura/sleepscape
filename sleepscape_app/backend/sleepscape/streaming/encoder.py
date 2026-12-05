"""One persistent FFmpeg process per session.

The mixer writes PCM. A writer thread feeds stdin. A reader thread publishes
complete MP3 frames. Changing a gain does not touch this process. Changing the
codec, bitrate or channel count is a different operation and restarts it.
"""

import subprocess
import threading
import time
from collections import deque

import numpy as np

from sleepscape.audio.constants import CHANNELS, SAMPLE_RATE
from sleepscape.streaming.mp3 import FrameParser
from sleepscape.streaming.ring import FrameRing


class Encoder:
    def __init__(
        self,
        ring: FrameRing,
        bitrate_kbps: int = 128,
        sample_rate: int = SAMPLE_RATE,
        channels: int = CHANNELS,
    ) -> None:
        self.ring = ring
        self.bitrate_kbps = bitrate_kbps
        self.sample_rate = sample_rate
        self.channels = channels
        self.process: subprocess.Popen[bytes] | None = None
        self.pid: int | None = None
        self.restarts = 0
        self.max_restarts = 8
        self.failed = False
        self.stderr_tail: deque[str] = deque(maxlen=40)
        self.alive = False
        self._lifecycle = threading.Lock()
        self._pcm: deque[bytes] = deque(maxlen=8)
        self._dropped_blocks = 0
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._write_lock = threading.Lock()

    @property
    def dropped_blocks(self) -> int:
        return self._dropped_blocks

    def command(self) -> list[str]:
        # nobuffer and a tiny probe are required. Without them FFmpeg holds the
        # MP3 until stdin closes, which never happens for a live session.
        # write_xing 0 omits the duration header. With it, Cast waits for a file.
        return [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-fflags",
            "nobuffer",
            "-probesize",
            "32",
            "-analyzeduration",
            "0",
            "-f",
            "s16le",
            "-ar",
            str(self.sample_rate),
            "-ac",
            str(self.channels),
            "-i",
            "pipe:0",
            "-c:a",
            "libmp3lame",
            "-b:a",
            f"{self.bitrate_kbps}k",
            "-flush_packets",
            "1",
            "-id3v2_version",
            "0",
            "-write_xing",
            "0",
            "-f",
            "mp3",
            "pipe:1",
        ]

    def start(self) -> None:
        self._stop.clear()
        self._spawn()
        self._threads = [
            threading.Thread(target=self._write_loop, name="sleepscape-pcm", daemon=True),
            threading.Thread(target=self._read_loop, name="sleepscape-mp3", daemon=True),
            threading.Thread(target=self._stderr_loop, name="sleepscape-ffmpeg-err", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def write_block(self, block: np.ndarray) -> None:
        clipped = np.clip(block, -1.0, 1.0)
        pcm = (clipped * 32767.0).astype(np.int16).tobytes()
        with self._write_lock:
            limit = self._pcm.maxlen
            if limit is not None and len(self._pcm) >= limit:
                self._pcm.popleft()
                self._dropped_blocks += 1
            self._pcm.append(pcm)

    def stop(self) -> None:
        self._stop.set()
        self.alive = False
        process = self.process
        if process and process.poll() is None:
            try:
                if process.stdin:
                    process.stdin.close()
            except Exception:
                pass
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
        for thread in self._threads:
            thread.join(timeout=1.0)

    def _spawn(self) -> None:
        process = subprocess.Popen(
            self.command(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.process = process
        self.pid = process.pid
        self.alive = True

    def _write_loop(self) -> None:
        while not self._stop.is_set():
            if not self._pcm:
                time.sleep(0.005)
                continue
            with self._write_lock:
                if not self._pcm:
                    continue
                payload = self._pcm.popleft()
            process = self.process
            if process is None or process.stdin is None or process.poll() is not None:
                self.alive = False
                time.sleep(0.05)
                continue
            try:
                process.stdin.write(payload)
                process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self.alive = False

    def _read_loop(self) -> None:
        parser = FrameParser()
        while not self._stop.is_set():
            process = self.process
            if process is None or process.stdout is None:
                time.sleep(0.05)
                continue
            data = process.stdout.read(4096)
            if not data:
                self.alive = False
                if self._stop.is_set():
                    return
                if not self._restart():
                    return
                parser = FrameParser()
                continue
            for frame in parser.feed(data):
                self.ring.publish(frame)

    def _restart(self) -> bool:
        """Start a new FFmpeg after an unexpected exit. Gains are not involved."""
        with self._lifecycle:
            if self._stop.is_set() or self.failed:
                return False
            if self.restarts >= self.max_restarts:
                self.failed = True
                self.alive = False
                return False
            self.restarts += 1
            delay = min(2.0, 0.25 * self.restarts)
        time.sleep(delay)
        if self._stop.is_set():
            return False
        old = self.process
        if old and old.poll() is None:
            old.kill()
        self._spawn()
        stderr_thread = threading.Thread(target=self._stderr_loop, name="sleepscape-ffmpeg-err", daemon=True)
        stderr_thread.start()
        return True

    def _stderr_loop(self) -> None:
        process = self.process
        if process is None or process.stderr is None:
            return
        for raw in process.stderr:
            text = raw.decode("utf-8", errors="replace").strip()
            if text:
                self.stderr_tail.append(text)
