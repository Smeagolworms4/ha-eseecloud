"""Projecteur / lumière de la caméra (R/LightManCtrl). ⚠️ non validé live."""
from __future__ import annotations

import logging

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EseeEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([EseeLight(coordinator)])


class EseeLight(EseeEntity, LightEntity):
    _attr_name = "Projecteur"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_light"
        self._is_on = False

    @property
    def is_on(self) -> bool:
        return self._is_on

    async def async_turn_on(self, **kwargs) -> None:
        res = await self.coordinator.async_set_light(True)
        _LOGGER.debug("light ON → %s", res)
        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        res = await self.coordinator.async_set_light(False)
        _LOGGER.debug("light OFF → %s", res)
        self._is_on = False
        self.async_write_ha_state()
