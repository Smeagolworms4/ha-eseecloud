"""Config flow UI de l'intégration eseecloud."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import (
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USER,
    CONF_ESEEID,
    CONF_HASH,
    CONF_RTSP_URL,
    DEFAULT_RTSP,
    DOMAIN,
)


class EseeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            eseeid = user_input[CONF_ESEEID].strip()
            await self.async_set_unique_id(eseeid)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Caméra {eseeid}",
                data={
                    CONF_ESEEID: eseeid,
                    CONF_HASH: user_input[CONF_HASH].strip(),
                    CONF_RTSP_URL: user_input[CONF_RTSP_URL].strip(),
                    CONF_CLOUD_USER: user_input.get(CONF_CLOUD_USER, "").strip(),
                    CONF_CLOUD_PASSWORD: user_input.get(CONF_CLOUD_PASSWORD, ""),
                },
            )

        schema = vol.Schema({
            vol.Required(CONF_ESEEID): str,
            vol.Required(CONF_HASH): str,
            vol.Required(CONF_RTSP_URL, default=DEFAULT_RTSP): str,
            vol.Optional(CONF_CLOUD_USER, default=""): str,
            vol.Optional(CONF_CLOUD_PASSWORD, default=""): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
