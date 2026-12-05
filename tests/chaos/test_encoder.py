"""The encoder comes back after its process is killed."""

import os
import signal
import socket
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sleepscape.api import create_app
from sleepscape.runtime import Runtime
from sleepscape.settings import Settings

pytestmark = pytest.mark.chaos


def test_killed_encoder_restarts(tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    settings = Settings(
        data_dir=tmp_path / "data",
        stream_host="127.0.0.1",
        stream_port=port,
        dev_open_auth=True,
        use_simulator=True,
        ha_url="",
        fade_in_seconds=0.05,
        fade_out_seconds=0.1,
        static_dir=tmp_path / "missing-ui",
    )
    runtime = Runtime(settings)
    app = create_app(runtime, settings)
    with TestClient(app) as client:
        session_id = client.get("/api/v1/sessions").json()[0]["id"]
        client.patch(
            f"/api/v1/sessions/{session_id}/mix",
            json={"sources": [{"source_id": "src_brown", "slider": 0.5, "enabled": True}], "master_slider": 0.5},
        )
        played = client.post(f"/api/v1/sessions/{session_id}/play", json={"destinations": []})
        pid = played.json()["encoder_pid"]
        assert pid
        time.sleep(0.3)
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 6
        restarted = False
        while time.monotonic() < deadline:
            view = runtime.live[session_id].public_state()
            if view["encoder_restarts"] >= 1 and view["state"] == "PLAYING" and view["encoder_pid"] not in {None, pid}:
                restarted = True
                break
            time.sleep(0.1)
        assert restarted
    runtime.shutdown()
