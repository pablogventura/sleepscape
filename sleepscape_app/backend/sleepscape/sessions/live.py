"""One playing room: mixer, encoder and destinations."""

import secrets
import threading
import time

import numpy as np

from sleepscape.audio.constants import BLOCK_SIZE, SAMPLE_RATE, gain_to_slider
from sleepscape.audio.dynamics import OnePole
from sleepscape.audio.engine import RealtimeEngine
from sleepscape.audio.mixer import Mixer, MixerChannel
from sleepscape.automation.timeline import sample_timeline
from sleepscape.streaming.encoder import Encoder
from sleepscape.streaming.ring import FrameRing

STATES = ("STOPPED", "STARTING", "PLAYING", "DEGRADED", "RECONNECTING", "STOPPING", "ERROR")


class LiveSession:
    def __init__(self, session_id: str, name: str, ceiling_dbfs: float = -3.0) -> None:
        self.id = session_id
        self.name = name
        self.state = "STOPPED"
        self.mixer = Mixer(ceiling_dbfs=ceiling_dbfs)
        self.ring = FrameRing()
        self.encoder: Encoder | None = None
        self.engine: RealtimeEngine | None = None
        self.token = secrets.token_urlsafe(24)
        self.destinations: list[str] = []
        self.allow_shared = False
        self.started_at: float | None = None
        self.play_timer_deadline: float | None = None
        self.stop_deadline: float | None = None
        self.last_error = ""
        self.user_stopped = False
        self.preset_id: str | None = None
        self.timeline: list[dict] = []
        self.reconnects = 0
        self.channels: dict[str, MixerChannel] = {}
        # The mixer drops its channels while stopped. This keeps the saved sliders visible.
        self.saved_mix: dict[str, dict] = {}
        self._stop_watch = threading.Event()
        self._thread: threading.Thread | None = None
        self._finish_lock = threading.Lock()
        self.on_stop_devices = lambda destinations: None
        self.on_finished = lambda: None
        self.on_reconnect = lambda destinations, url: False
        self.stream_base = ""
        self.fade_out_seconds = 2.0

    def stream_url(self) -> str:
        base = self.stream_base.rstrip("/")
        return f"{base}/stream/{self.token}/audio.mp3"

    def start_audio(self, fade_in_seconds: float, bitrate_kbps: int) -> None:
        self.user_stopped = False
        self.state = "STARTING"
        self.mixer.fade.start(1.0, fade_in_seconds)
        self.encoder = Encoder(self.ring, bitrate_kbps=bitrate_kbps)
        self.encoder.start()
        self.engine = RealtimeEngine(self.mixer, self._consume, SAMPLE_RATE, BLOCK_SIZE)
        self.engine.start()
        self.started_at = time.monotonic()
        self._stop_watch.clear()
        self._thread = threading.Thread(target=self._watch, name=f"session-{self.id}", daemon=True)
        self._thread.start()

    def request_stop(self, fade_seconds: float) -> None:
        if self.state in {"STOPPED", "STOPPING"}:
            return
        self.user_stopped = True
        self.fade_out_seconds = fade_seconds
        self.state = "STOPPING"
        self.mixer.fade.start(0.0, fade_seconds)
        self.stop_deadline = time.monotonic() + max(fade_seconds, 0.05)

    def finish(self) -> None:
        with self._finish_lock:
            if self.state == "STOPPED":
                return
            if self.engine:
                self.engine.stop()
                self.engine = None
            if self.encoder:
                self.encoder.stop()
            self._stop_watch.set()
            self.on_stop_devices(list(self.destinations))
            self.on_finished()
            self.state = "STOPPED"
            self.started_at = None

    def _consume(self, block: np.ndarray) -> None:
        encoder = self.encoder
        if encoder is not None:
            encoder.write_block(block)

    def replace_encoder(self, bitrate_kbps: int) -> None:
        """Codec changes restart FFmpeg. The mixer and its gains stay as they are."""
        previous = self.mixer.master_slider
        if self.encoder is not None:
            self.encoder.stop()
        self.encoder = Encoder(self.ring, bitrate_kbps=bitrate_kbps)
        self.encoder.start()
        self.mixer.master_slider = previous

    def set_slider(self, source_id: str, slider: float) -> None:
        channel = self.channels.get(source_id)
        if channel is None:
            raise KeyError(source_id)
        channel.slider = slider

    def apply_linear_gains(self, gains: dict[str, float], master: float | None, transition_seconds: float) -> None:
        for source_id, gain in gains.items():
            channel = self.channels.get(source_id)
            if channel is None:
                continue
            channel.slider = gain_to_slider(float(gain))
            channel.smoother.coeff = _coeff(transition_seconds)
        if master is not None:
            self.mixer.master_slider = gain_to_slider(float(master))
            self.mixer.master_smoother.coeff = _coeff(transition_seconds)

    def public_state(self) -> dict:
        encoder = self.encoder
        engine = self.engine
        remaining = None
        if self.play_timer_deadline is not None and not self.user_stopped:
            remaining = max(0.0, self.play_timer_deadline - time.monotonic())
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "destinations": list(self.destinations),
            "preset_id": self.preset_id,
            "master_slider": self.mixer.master_slider,
            "stream_path": f"/stream/{self.token}/audio.mp3",
            "started_monotonic": self.started_at,
            "timer_remaining_seconds": remaining,
            "encoder_pid": encoder.pid if encoder else None,
            "encoder_restarts": encoder.restarts if encoder else 0,
            "encoder_failed": bool(encoder.failed) if encoder else False,
            "underruns": engine.underruns if engine else 0,
            "blocks": engine.blocks if engine else 0,
            "clients": self.ring.listeners,
            "last_error": self.last_error,
            "metrics": self.mixer.metrics.snapshot(),
            "sources": self._public_sources(),
        }

    def _public_sources(self) -> list[dict]:
        if self.mixer.channels:
            return [
                {
                    "source_id": channel.source_id,
                    "slider": channel.slider,
                    "muted": channel.muted,
                    "solo": channel.solo,
                    "enabled": channel.enabled,
                }
                for channel in self.mixer.channels
            ]
        return [
            {
                "source_id": source_id,
                "slider": float(item.get("slider", 0.0)),
                "muted": bool(item.get("muted", False)),
                "solo": bool(item.get("solo", False)),
                "enabled": bool(item.get("enabled", True)),
            }
            for source_id, item in self.saved_mix.items()
        ]

    def _watch(self) -> None:
        while not self._stop_watch.wait(0.15):
            now = time.monotonic()
            if self.timeline and self.started_at is not None and self.state in {"PLAYING", "DEGRADED", "RECONNECTING"}:
                sample = sample_timeline(self.timeline, now - self.started_at)
                self.apply_linear_gains(sample["gains"], sample["master_gain"], 0.2)
                if sample["stop"]:
                    self.request_stop(self.fade_out_seconds)
            if self.state == "STOPPING" and self.stop_deadline is not None and now >= self.stop_deadline:
                self.finish()
                return
            if (
                self.play_timer_deadline is not None
                and self.state in {"PLAYING", "DEGRADED"}
                and now >= self.play_timer_deadline
            ):
                self.request_stop(min(self.fade_out_seconds, 1.0))
            encoder = self.encoder
            if encoder and encoder.failed and self.state != "STOPPED":
                self.state = "ERROR"
                self.last_error = "encoder failed"
            elif encoder and not encoder.alive and self.state == "PLAYING":
                self.state = "RECONNECTING"
            elif encoder and encoder.alive and self.state == "RECONNECTING":
                self.state = "PLAYING"


def _coeff(seconds: float) -> float:
    temporary = OnePole(0.0, seconds=max(seconds, 0.05))
    return temporary.coeff


def silence_block() -> np.ndarray:
    return np.zeros((BLOCK_SIZE, 2), dtype=np.float32)
