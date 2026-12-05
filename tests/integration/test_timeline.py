"""A relative timeline can stop a playing room."""

import socket
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sleepscape.api import create_app
from sleepscape.runtime import Runtime
from sleepscape.settings import Settings

pytestmark = pytest.mark.integration


def test_timeline_stop(tmp_path: Path) -> None:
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
            json={"sources": [{"source_id": "src_brown", "slider": 0.4, "enabled": True}], "master_slider": 0.4},
        )
        client.post(f"/api/v1/sessions/{session_id}/play", json={"destinations": []})
        stored = client.post(
            f"/api/v1/sessions/{session_id}/timeline",
            json={"events": [{"t": 0, "gains": {"src_brown": 0.05}}, {"t": 0.4, "gains": {"src_brown": 0.05}, "stop": True}]},
        )
        assert stored.status_code == 200
        deadline = time.monotonic() + 4
        state = ""
        while time.monotonic() < deadline:
            state = runtime.live[session_id].state
            if state == "STOPPED":
                break
            time.sleep(0.05)
        assert state == "STOPPED"
    runtime.shutdown()
