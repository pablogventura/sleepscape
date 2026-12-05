"""One sensor per SleepScape room."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import SleepscapeCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: SleepscapeCoordinator = entry.runtime_data
    known: set[str] = set()

    def _add() -> None:
        fresh = []
        for session in coordinator.data or []:
            if session["id"] in known:
                continue
            known.add(session["id"])
            fresh.append(SessionSensor(coordinator, session["id"]))
        if fresh:
            async_add_entities(fresh)

    coordinator.async_add_listener(_add)
    _add()


class SessionSensor(SensorEntity):
    def __init__(self, coordinator: SleepscapeCoordinator, session_id: str) -> None:
        self.coordinator = coordinator
        self._session_id = session_id
        self._attr_unique_id = f"sleepscape_{session_id}"
        self._attr_has_entity_name = True

    @property
    def name(self) -> str:
        return self._session().get("name", self._session_id)

    @property
    def native_value(self) -> str:
        return str(self._session().get("state", "unknown"))

    @property
    def extra_state_attributes(self) -> dict:
        session = self._session()
        return {
            "stream_path": session.get("stream_path"),
            "clients": session.get("clients"),
            "encoder_restarts": session.get("encoder_restarts"),
        }

    def _session(self) -> dict:
        for item in self.coordinator.data or []:
            if item.get("id") == self._session_id:
                return item
        return {}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))
