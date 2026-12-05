"""SleepScape session control for Home Assistant."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN, PLATFORMS
from .coordinator import SleepscapeCoordinator

type SleepscapeConfigEntry = ConfigEntry[SleepscapeCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SleepscapeConfigEntry) -> bool:
    coordinator = SleepscapeCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SleepscapeConfigEntry) -> bool:
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    if not hass.config_entries.async_entries(DOMAIN):
        hass.services.async_remove(DOMAIN)
    return True


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "play"):
        return

    async def _call(path: str, payload: dict[str, Any] | None = None) -> None:
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        coordinator: SleepscapeCoordinator = entry.runtime_data
        await coordinator.async_request(path, payload or {})
        await coordinator.async_request_refresh()

    async def play(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/play", {"destinations": call.data.get("destinations", [])})

    async def stop(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/stop")

    async def set_preset(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/preset", {"preset_id": call.data["preset_id"]})

    def _merged(call: ServiceCall, source_id: str, slider: float, enabled: bool) -> dict[str, Any]:
        session = _session(hass, call.data["session_id"])
        sources = []
        found = False
        for item in session.get("sources", []):
            row = {
                "source_id": item["source_id"],
                "slider": item["slider"],
                "enabled": item["enabled"],
                "muted": item.get("muted", False),
                "solo": item.get("solo", False),
            }
            if item["source_id"] == source_id:
                row["slider"] = slider
                row["enabled"] = enabled
                found = True
            sources.append(row)
        if not found:
            sources.append({"source_id": source_id, "slider": slider, "enabled": enabled})
        return {"sources": sources, "master_slider": session.get("master_slider")}

    async def set_source_volume(call: ServiceCall) -> None:
        body = _merged(call, call.data["source_id"], float(call.data["slider"]), True)
        await _call(f"sessions/{call.data['session_id']}/mix", body)

    async def enable_source(call: ServiceCall) -> None:
        body = _merged(call, call.data["source_id"], float(call.data.get("slider", 0.4)), True)
        await _call(f"sessions/{call.data['session_id']}/mix", body)

    async def disable_source(call: ServiceCall) -> None:
        body = _merged(call, call.data["source_id"], 0.0, False)
        await _call(f"sessions/{call.data['session_id']}/mix", body)

    async def set_master_volume(call: ServiceCall) -> None:
        session = _session(hass, call.data["session_id"])
        sources = [
            {
                "source_id": item["source_id"],
                "slider": item["slider"],
                "enabled": item["enabled"],
            }
            for item in session.get("sources", [])
        ]
        await _call(
            f"sessions/{call.data['session_id']}/mix",
            {"master_slider": call.data["slider"], "sources": sources},
        )

    async def set_timer(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/timer", {"seconds": call.data["seconds"]})

    async def fade_out(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/stop")

    async def skip_track(call: ServiceCall) -> None:
        await _call(f"sessions/{call.data['session_id']}/skip")

    services = {
        "play": play,
        "stop": stop,
        "set_preset": set_preset,
        "set_source_volume": set_source_volume,
        "enable_source": enable_source,
        "disable_source": disable_source,
        "set_master_volume": set_master_volume,
        "set_timer": set_timer,
        "fade_out": fade_out,
        "skip_track": skip_track,
    }
    for name, handler in services.items():
        hass.services.async_register(DOMAIN, name, handler)


def _session(hass: HomeAssistant, session_id: str) -> dict[str, Any]:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    for item in entry.runtime_data.data or []:
        if item.get("id") == session_id:
            return item
    return {"id": session_id, "sources": [], "master_slider": 0.4}
