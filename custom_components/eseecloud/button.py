"""Boutons : réveil + PTZ (haut/bas/gauche/droite). PTZ ⚠️ non validé live."""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EseeEntity

_LOGGER = logging.getLogger(__name__)

PTZ_BUTTONS = [
    ("up", "PTZ haut", "mdi:arrow-up-bold"),
    ("down", "PTZ bas", "mdi:arrow-down-bold"),
    ("left", "PTZ gauche", "mdi:arrow-left-bold"),
    ("right", "PTZ droite", "mdi:arrow-right-bold"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[ButtonEntity] = [EseeWakeButton(coordinator)]
    entities += [EseePtzButton(coordinator, d, name, icon) for d, name, icon in PTZ_BUTTONS]
    async_add_entities(entities)


class EseeWakeButton(EseeEntity, ButtonEntity):
    _attr_name = "Réveiller"
    _attr_icon = "mdi:alarm"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_wake"

    async def async_press(self) -> None:
        ok = await self.coordinator.async_wake()
        _LOGGER.info("réveil caméra %s → ok=%s", self._eseeid, ok)
        await self.coordinator.async_request_refresh()


class EseePtzButton(EseeEntity, ButtonEntity):
    def __init__(self, coordinator, direction: str, name: str, icon: str):
        super().__init__(coordinator)
        self._direction = direction
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{self._eseeid}_ptz_{direction}"

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_ptz(self._direction)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("PTZ %s KO: %s", self._direction, err)
