"""Capteur binaire : caméra en ligne (via cloud getDeviceState)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EseeEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([EseeOnline(coordinator)])


class EseeOnline(EseeEntity, BinarySensorEntity):
    _attr_name = "En ligne"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_online"

    @property
    def is_on(self) -> bool | None:
        return (self.coordinator.data or {}).get("online")

    @property
    def available(self) -> bool:
        return (self.coordinator.data or {}).get("online") is not None
