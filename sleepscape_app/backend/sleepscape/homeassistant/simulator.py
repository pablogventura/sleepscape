"""Virtual Cast devices.

The fleet speaks the same play/stop/volume operations as Home Assistant.
When a device is told to play, it opens the real SleepScape HTTP stream and
decodes it. That checks the contract. It does not reproduce Cast firmware.
"""

import subprocess
import threading
import time
from dataclasses import dataclass, field

import httpx
import numpy as np


class DeviceError(RuntimeError):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass
class VirtualDevice:
    entity_id: str
    name: str
    state: str = "idle"
    volume: float = 0.2
    compatible: bool = True
    group: bool = False
    external: bool = False
    samples: int = 0
    received_bytes: int = 0
    content_type: str = ""
    content_length_present: bool = False
    http_status: int = 0
    last_error: str = ""
    started_at: float | None = None
    pcm: bytearray = field(default_factory=bytearray)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None

    def snapshot(self) -> dict:
        return {
            "entity_id": self.entity_id,
            "name": self.name,
            "state": self.state,
            "volume": self.volume,
            "compatible": self.compatible,
            "group": self.group,
            "external": self.external,
            "simulated": True,
            "samples": self.samples,
            "received_bytes": self.received_bytes,
            "content_type": self.content_type,
            "content_length_present": self.content_length_present,
            "http_status": self.http_status,
            "last_error": self.last_error,
        }


def default_fleet() -> dict[str, VirtualDevice]:
    return {
        "media_player.leonardo": VirtualDevice("media_player.leonardo", "Google Home Leonardo"),
        "media_player.malena": VirtualDevice("media_player.malena", "Google Home Malena"),
        "media_player.nest_principal": VirtualDevice("media_player.nest_principal", "Google Nest dormitorio principal"),
        "media_player.grupo_parlantes": VirtualDevice("media_player.grupo_parlantes", "Grupo de parlantes", group=True),
        "media_player.no_disponible": VirtualDevice("media_player.no_disponible", "No disponible", state="unavailable"),
        "media_player.incompatible": VirtualDevice("media_player.incompatible", "Incompatible", compatible=False),
    }


class CastFleet:
    def __init__(self, devices: dict[str, VirtualDevice] | None = None) -> None:
        self.devices = devices or default_fleet()
        self.lock = threading.Lock()

    def snapshot(self) -> list[dict]:
        with self.lock:
            return [device.snapshot() for device in self.devices.values()]

    def get(self, entity_id: str) -> VirtualDevice:
        device = self.devices.get(entity_id)
        if device is None:
            raise DeviceError("unknown_device", entity_id)
        return device

    def play_media(self, entity_id: str, url: str, content_type: str) -> dict:
        device = self.get(entity_id)
        if device.state == "unavailable":
            raise DeviceError("unavailable", f"{entity_id} is unavailable")
        if not device.compatible:
            raise DeviceError("incompatible", f"{entity_id} cannot play this stream")
        if device.external:
            raise DeviceError("external_playback", f"{entity_id} is playing something else")
        self._stop_reader(device)
        device._stop = threading.Event()
        device.samples = 0
        device.received_bytes = 0
        device.pcm = bytearray()
        device.content_type = ""
        device.content_length_present = False
        device.last_error = ""
        device.started_at = time.monotonic()
        device.state = "playing"
        device._thread = threading.Thread(
            target=self._listen,
            args=(device, url, content_type),
            name=f"cast-{entity_id}",
            daemon=True,
        )
        device._thread.start()
        return device.snapshot()

    def stop(self, entity_id: str) -> dict:
        device = self.get(entity_id)
        self._stop_reader(device)
        if device.state != "unavailable":
            device.state = "idle"
        device.external = False
        return device.snapshot()

    def set_volume(self, entity_id: str, volume: float) -> dict:
        device = self.get(entity_id)
        device.volume = min(1.0, max(0.0, volume))
        return device.snapshot()

    def set_external(self, entity_id: str, active: bool) -> None:
        device = self.get(entity_id)
        device.external = active
        if active:
            self._stop_reader(device)
            device.state = "playing"

    def set_unavailable(self, entity_id: str, unavailable: bool) -> None:
        device = self.get(entity_id)
        if unavailable:
            self._stop_reader(device)
            device.state = "unavailable"
        elif device.state == "unavailable":
            device.state = "idle"

    def drop_network(self, entity_id: str) -> None:
        device = self.get(entity_id)
        device._stop.set()
        device.state = "idle"
        device.last_error = "connection lost"

    def _stop_reader(self, device: VirtualDevice) -> None:
        device._stop.set()
        thread = device._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    def _listen(self, device: VirtualDevice, url: str, content_type: str) -> None:
        command = [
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
            "-i",
            "pipe:0",
            "-f",
            "f32le",
            "-ac",
            "2",
            "-ar",
            "44100",
            "pipe:1",
        ]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert process.stdin and process.stdout and process.stderr

        def drain_stdout() -> None:
            assert process.stdout is not None
            while True:
                chunk = process.stdout.read1(4096)  # type: ignore[attr-defined]
                if not chunk:
                    return
                device.samples += len(chunk) // 8
                device.pcm.extend(chunk)
                overflow = len(device.pcm) - 44100 * 8 * 8
                if overflow > 0:
                    del device.pcm[:overflow]

        def drain_stderr() -> None:
            assert process.stderr is not None
            process.stderr.read()

        threading.Thread(target=drain_stdout, daemon=True).start()
        threading.Thread(target=drain_stderr, daemon=True).start()
        try:
            timeout = httpx.Timeout(10.0, read=5.0)
            with httpx.stream("GET", url, timeout=timeout) as response:
                device.http_status = response.status_code
                device.content_type = response.headers.get("content-type", content_type)
                device.content_length_present = "content-length" in {key.lower() for key in response.headers}
                if response.status_code != 200:
                    device.last_error = f"http {response.status_code}"
                    device.state = "idle"
                    return
                for chunk in response.iter_bytes():
                    if device._stop.is_set():
                        break
                    device.received_bytes += len(chunk)
                    try:
                        process.stdin.write(chunk)
                        process.stdin.flush()
                    except (BrokenPipeError, OSError):
                        device.last_error = "decoder closed"
                        break
        except Exception as exc:
            device.last_error = type(exc).__name__
            if device.state == "playing":
                device.state = "idle"
        finally:
            try:
                process.stdin.close()
            except Exception:
                pass
            process.kill()
            if device.state == "playing" and device._stop.is_set():
                device.state = "idle"

    def recent_pcm(self, entity_id: str) -> np.ndarray:
        device = self.get(entity_id)
        raw = bytes(device.pcm)
        if len(raw) < 8:
            return np.zeros((0, 2), dtype=np.float32)
        usable = raw[: len(raw) - (len(raw) % 8)]
        return np.frombuffer(usable, dtype=np.float32).reshape(-1, 2).copy()
