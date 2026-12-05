"""Poll SleepScape sessions."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN

SCAN_INTERVAL_SECONDS = 5


class SleepscapeCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, logger=_logger(), name=DOMAIN, update_interval=_interval())
        self.entry = entry

    def _base(self) -> str:
        data = self.entry.data
        return f"http://{data['host']}:{int(data.get('port', 8099))}/api/v1"

    def _headers(self) -> dict[str, str]:
        token = self.entry.data.get("token") or ""
        if not token:
            return {}
        return {"Authorization": f"Bearer {token}"}

    async def _async_update_data(self) -> list[dict[str, Any]]:
        session = async_get_clientsession(self.hass)
        try:
            response = await session.get(f"{self._base()}/sessions", headers=self._headers(), timeout=10)
            response.raise_for_status()
            payload = await response.json()
        except Exception as exc:
            raise UpdateFailed(str(exc)) from exc
        return list(payload)

    async def async_request(self, path: str, payload: dict[str, Any]) -> None:
        session = async_get_clientsession(self.hass)
        method = "post" if payload or path.endswith("/stop") or path.endswith("/play") or path.endswith("/skip") else "patch"
        if path.endswith("/mix"):
            method = "patch"
        response = await session.request(method, f"{self._base()}/{path}", headers=self._headers(), json=payload, timeout=15)
        response.raise_for_status()


def _logger():
    import logging

    return logging.getLogger(__name__)


def _interval():
    from datetime import timedelta

    return timedelta(seconds=SCAN_INTERVAL_SECONDS)
