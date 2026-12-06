"""API, catalog and streaming against the in-process Cast fleet."""

import socket
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from sleepscape.api import create_app
from sleepscape.runtime import Runtime
from sleepscape.settings import Settings

pytestmark = pytest.mark.integration


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def stack(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path / "data",
        stream_host="127.0.0.1",
        stream_port=_port(),
        admin_port=_port(),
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
        yield client, runtime
    runtime.shutdown()


def test_factory_catalog_is_ready(stack) -> None:
    client, _runtime = stack
    catalog = client.get("/api/v1/catalog")
    assert catalog.status_code == 200
    sources = catalog.json()["sources"]
    names = {item["name"] for item in sources}
    assert "Ruido marrón" in names
    assert "Lluvia" in names
    assert "Barco" in names
    assert "Ciudad" in names
    assert "Piano suave" in names
    assert len(sources) >= 50
    grey = next(item for item in sources if item["id"] == "src_grey")
    assert "IEC 61672-1" in grey["description"]
    calibration = client.get("/api/v1/calibration")
    assert calibration.status_code == 200
    text = calibration.json()["reference"]
    assert "2014" in text
    assert "2023" in text
    assert "dBFS no es dBA" in calibration.json()["points"][0]
    attributions = client.get("/api/v1/attributions")
    assert attributions.status_code == 200
    credits = attributions.json()
    assert any(item["sha256"] for item in credits)
    birds = next(item for item in credits if item["source_id"] == "src_birds")
    assert birds["author"] == "kvgarlic"
    assert birds["license"] == "CC0"


def test_stream_reaches_virtual_cast_and_gain_does_not_restart_encoder(stack) -> None:
    client, runtime = stack
    session_id = client.get("/api/v1/sessions").json()[0]["id"]
    mix = client.patch(
        f"/api/v1/sessions/{session_id}/mix",
        json={"sources": [{"source_id": "src_brown", "slider": 0.7, "enabled": True}], "master_slider": 0.8},
    )
    assert mix.status_code == 200
    assert mix.json()["sources"][0]["source_id"] == "src_brown"
    assert mix.json()["sources"][0]["slider"] == 0.7
    played = client.post(f"/api/v1/sessions/{session_id}/play", json={"destinations": ["media_player.leonardo"]})
    assert played.status_code == 200, played.text
    body = played.json()
    assert body["state"] in {"PLAYING", "DEGRADED"}
    pid = body["encoder_pid"]
    assert pid
    device = runtime.fleet.get("media_player.leonardo")
    deadline = time.monotonic() + 8
    level = 0.0
    while time.monotonic() < deadline:
        pcm = runtime.fleet.recent_pcm("media_player.leonardo")
        if pcm.size:
            level = float(np.sqrt(np.mean(np.square(pcm))))
        if device.samples > 8000 and level > 0.001:
            break
        time.sleep(0.1)
    assert device.http_status == 200
    assert device.content_type.startswith("audio/mpeg")
    assert device.content_length_present is False
    assert device.samples > 4000
    pcm = runtime.fleet.recent_pcm("media_player.leonardo")
    assert np.isfinite(pcm).all()
    assert level > 0.001
    changed = client.patch(
        f"/api/v1/sessions/{session_id}/mix",
        json={"sources": [{"source_id": "src_brown", "slider": 0.3, "enabled": True}], "master_slider": 0.8},
    )
    assert changed.status_code == 200
    assert changed.json()["encoder_pid"] == pid
    client.post(f"/api/v1/sessions/{session_id}/stop")
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and runtime.live[session_id].state != "STOPPED":
        time.sleep(0.05)
    assert runtime.live[session_id].state == "STOPPED"


def test_restart_does_not_resume(stack, tmp_path: Path) -> None:
    client, runtime = stack
    session_id = client.get("/api/v1/sessions").json()[0]["id"]
    client.patch(
        f"/api/v1/sessions/{session_id}/mix",
        json={"sources": [{"source_id": "src_pink", "slider": 0.5, "enabled": True}], "master_slider": 0.5},
    )
    client.post(f"/api/v1/sessions/{session_id}/play", json={"destinations": ["media_player.malena"]})
    data_dir = runtime.settings.data_dir
    stream_port = runtime.settings.stream_port
    client.post(f"/api/v1/sessions/{session_id}/stop")
    runtime.shutdown()
    restarted = Runtime(
        Settings(
            data_dir=data_dir,
            stream_host="127.0.0.1",
            stream_port=stream_port,
            dev_open_auth=True,
            use_simulator=True,
            ha_url="",
            fade_in_seconds=0.05,
            static_dir=tmp_path / "missing-ui",
        )
    )
    restarted.startup()
    try:
        assert all(live.state == "STOPPED" for live in restarted.live.values())
    finally:
        restarted.shutdown()


def test_unavailable_device_is_degraded_not_a_crash(stack) -> None:
    client, _runtime = stack
    session_id = client.get("/api/v1/sessions").json()[0]["id"]
    client.patch(
        f"/api/v1/sessions/{session_id}/mix",
        json={"sources": [{"source_id": "src_white", "slider": 0.4, "enabled": True}]},
    )
    played = client.post(
        f"/api/v1/sessions/{session_id}/play",
        json={"destinations": ["media_player.no_disponible"]},
    )
    assert played.status_code == 200
    assert played.json()["state"] == "DEGRADED"
    client.post(f"/api/v1/sessions/{session_id}/stop")


def test_circular_composite_is_rejected(stack) -> None:
    client, _runtime = stack
    created = client.post("/api/v1/sources", json={"name": "bucle", "type": "composite", "config": {"children": []}})
    assert created.status_code == 200
    source_id = created.json()["id"]
    rejected = client.patch(
        f"/api/v1/sources/{source_id}",
        json={"config": {"children": [{"source_id": source_id, "gain": 1.0}]}},
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "cycle"


def test_two_sessions_keep_separate_destinations(stack) -> None:
    client, _runtime = stack
    first = client.get("/api/v1/sessions").json()[0]["id"]
    second = client.post("/api/v1/sessions", json={"name": "Malena"}).json()["id"]
    client.patch(f"/api/v1/sessions/{first}/mix", json={"sources": [{"source_id": "src_brown", "slider": 0.5, "enabled": True}]})
    client.patch(f"/api/v1/sessions/{second}/mix", json={"sources": [{"source_id": "src_pink", "slider": 0.5, "enabled": True}]})
    assert client.post(f"/api/v1/sessions/{first}/play", json={"destinations": ["media_player.leonardo"]}).status_code == 200
    conflict = client.post(f"/api/v1/sessions/{second}/play", json={"destinations": ["media_player.leonardo"]})
    assert conflict.status_code == 409
    other = client.post(f"/api/v1/sessions/{second}/play", json={"destinations": ["media_player.malena"]})
    assert other.status_code == 200
    client.post(f"/api/v1/sessions/{first}/stop")
    client.post(f"/api/v1/sessions/{second}/stop")
