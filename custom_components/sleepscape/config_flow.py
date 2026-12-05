"""Config flow for a local SleepScape server."""

from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DEFAULT_PORT, DOMAIN

STEP_USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Optional(CONF_PORT, default=DEFAULT_PORT): int,
        probatio.Optional(CONF_TOKEN, default=""): str,
    }
)


class SleepscapeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Collect the admin URL of a SleepScape server."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            token = user_input.get(CONF_TOKEN, "")
            url = f"http://{host}:{port}/api/v1/health"
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            session = async_get_clientsession(self.hass)
            try:
                response = await session.get(url, headers=headers, timeout=10)
                response.raise_for_status()
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(f"{host}:{port}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"SleepScape {host}", data=user_input)
        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors)
