"""Auth outside Ingress and a short timer."""

import socket
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sleepscape.api import create_app
from sleepscape.runtime import Runtime
from sleepscape.settings import Settings


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.security
def test_admin_token_is_required_when_dev_auth_is_off(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        stream_host="127.0.0.1",
        stream_port=_port(),
        dev_open_auth=False,
        admin_token="test-token",
        use_simulator=True,
        ha_url="",
        static_dir=tmp_path / "no-ui",
    )
    app = create_app(Runtime(settings), settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/sources").status_code == 401
        allowed = client.get("/api/v1/sources", headers={"Authorization": "Bearer test-token"})
        assert allowed.status_code == 200


@pytest.mark.integration
def test_timer_fades_and_stops(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        stream_host="127.0.0.1",
        stream_port=_port(),
        dev_open_auth=True,
        use_simulator=True,
        ha_url="",
        fade_in_seconds=0.05,
        fade_out_seconds=0.1,
        static_dir=tmp_path / "no-ui",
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
        client.post(f"/api/v1/sessions/{session_id}/timer", json={"seconds": 0.3})
        deadline = time.monotonic() + 3
        state = ""
        while time.monotonic() < deadline:
            state = runtime.live[session_id].state
            if state == "STOPPED":
                break
            time.sleep(0.05)
        assert state == "STOPPED"
    runtime.shutdown()
