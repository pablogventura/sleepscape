"""Home Assistant media player client, or the in-process simulator."""

import time

import httpx

from sleepscape.homeassistant.simulator import CastFleet, DeviceError


def clamped_device_volume(reported: float | None, cap: float) -> float:
    """Cast often comes back at 1.0 when a session starts. That is not a chosen level."""
    limit = min(1.0, max(0.0, cap))
    if reported is None or reported > limit:
        return limit
    return max(0.0, reported)


def play_payload(entity_id: str, url: str, title: str) -> dict:
    return {
        "entity_id": entity_id,
        "media_content_id": url,
        "media_content_type": "audio/mp3",
        "extra": {
            "stream_type": "LIVE",
            "title": title,
            "metadata": {"metadataType": 3, "title": title, "artist": "SleepScape"},
        },
    }


class HomeAssistantClient:
    """Uses the simulator when no URL is configured. Otherwise calls the Core API."""

    def __init__(self, base_url: str = "", token: str = "", fleet: CastFleet | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.fleet = fleet
        self.http = httpx.Client(timeout=10.0)

    def close(self) -> None:
        self.http.close()

    def _headers(self) -> dict[str, str]:
        if not self.token:
            return {}
        return {"Authorization": f"Bearer {self.token}"}

    def media_players(self) -> list[dict]:
        if self.fleet is not None and not self.base_url:
            return self.fleet.snapshot()
        response = self.http.get(f"{self.base_url}/states", headers=self._headers())
        response.raise_for_status()
        players = []
        for state in response.json():
            entity_id = state.get("entity_id", "")
            if not entity_id.startswith("media_player."):
                continue
            attributes = state.get("attributes", {})
            players.append(
                {
                    "entity_id": entity_id,
                    "name": attributes.get("friendly_name", entity_id),
                    "state": state.get("state", "unknown"),
                    "volume": attributes.get("volume_level"),
                    "compatible": True,
                    "group": bool(attributes.get("group_members")),
                    "external": False,
                    "simulated": False,
                }
            )
        return players

    def play_media(self, entity_id: str, url: str, title: str) -> bool:
        """Start playback. True when the device is actually playing."""
        payload = play_payload(entity_id, url, title)
        if self.fleet is not None and not self.base_url:
            self.fleet.play_media(entity_id, url, payload["media_content_type"])
            return False
        response = self.http.post(
            f"{self.base_url}/services/media_player/play_media",
            headers=self._headers(),
            json=payload,
        )
        if response.status_code >= 400:
            raise DeviceError("ha_error", response.text[:200])
        return self._nudge_if_buffering(entity_id)

    def _nudge_if_buffering(self, entity_id: str) -> bool:
        """Cast holds a live MP3 in buffering until a large chunk arrives.

        media_play tells it to start with the audio already in that buffer.
        """
        nudges = 0
        playing_since: float | None = None
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and nudges < 3:
            try:
                state = self.entity_state(entity_id)
            except httpx.HTTPError:
                return False
            now = time.monotonic()
            if state == "playing":
                if nudges:
                    return True
                if playing_since is None:
                    playing_since = now
                elif now - playing_since >= 2:
                    return True
            else:
                playing_since = None
                if state == "buffering":
                    try:
                        self.http.post(
                            f"{self.base_url}/services/media_player/media_play",
                            headers=self._headers(),
                            json={"entity_id": entity_id},
                        )
                    except httpx.HTTPError:
                        return False
                    nudges += 1
                    time.sleep(0.4)
                    continue
            time.sleep(0.25)
        return False

    def stop(self, entity_id: str) -> None:
        if self.fleet is not None and not self.base_url:
            self.fleet.stop(entity_id)
            return
        self.http.post(
            f"{self.base_url}/services/media_player/media_stop",
            headers=self._headers(),
            json={"entity_id": entity_id},
        )

    def set_volume(self, entity_id: str, volume: float) -> None:
        if self.fleet is not None and not self.base_url:
            self.fleet.set_volume(entity_id, volume)
            return
        self.http.post(
            f"{self.base_url}/services/media_player/volume_set",
            headers=self._headers(),
            json={"entity_id": entity_id, "volume_level": volume},
        )

    def volume_level(self, entity_id: str) -> float | None:
        if self.fleet is not None and not self.base_url:
            return self.fleet.get(entity_id).volume
        response = self.http.get(f"{self.base_url}/states/{entity_id}", headers=self._headers())
        if response.status_code == 404:
            return None
        response.raise_for_status()
        value = response.json().get("attributes", {}).get("volume_level")
        if value is None:
            return None
        return float(value)

    def entity_state(self, entity_id: str) -> str:
        if self.fleet is not None and not self.base_url:
            return self.fleet.get(entity_id).state
        response = self.http.get(f"{self.base_url}/states/{entity_id}", headers=self._headers())
        if response.status_code == 404:
            return "unknown"
        response.raise_for_status()
        return str(response.json().get("state", "unknown"))
