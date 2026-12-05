"""Cast stays silent in buffering until something sends media_play."""

import httpx

from sleepscape.homeassistant.client import HomeAssistantClient, clamped_device_volume


def test_buffering_cast_receives_media_play() -> None:
    states = ["playing", "buffering", "playing"]
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if path.endswith("/play_media"):
            return httpx.Response(200, json=[])
        if path.endswith("/media_play"):
            return httpx.Response(200, json=[])
        if "/states/" in path:
            state = states.pop(0) if states else "playing"
            return httpx.Response(200, json={"state": state})
        return httpx.Response(404)

    client = HomeAssistantClient("http://ha.local/api", "token")
    client.http = httpx.Client(transport=httpx.MockTransport(handler))
    client.play_media("media_player.oficina", "http://192.168.100.20:8098/stream/token/audio.mp3", "Dormitorio")
    client.close()
    assert any(path.endswith("/media_play") for path in calls)
    assert states == []


def test_full_scale_cast_volume_is_pulled_down_to_the_cap() -> None:
    assert clamped_device_volume(1.0, 0.4) == 0.4
    assert clamped_device_volume(None, 0.4) == 0.4
    assert clamped_device_volume(0.25, 0.4) == 0.25
