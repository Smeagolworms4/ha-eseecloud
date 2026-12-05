"""Capteurs : batterie, signal, dernière connexion (best-effort, selon dispo)."""
from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import EseeEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        EseeBattery(coordinator),
        EseeSignal(coordinator),
        EseeLastSeen(coordinator),
    ])


class EseeBattery(EseeEntity, SensorEntity):
    _attr_name = "Batterie"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_battery"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("battery")


class EseeSignal(EseeEntity, SensorEntity):
    _attr_name = "Signal"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_signal"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("signal")


class EseeLastSeen(EseeEntity, SensorEntity):
    _attr_name = "Dernière connexion"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._eseeid}_last_seen"

    @property
    def native_value(self):
        ts = (self.coordinator.data or {}).get("last_seen")
        if not ts:
            return None
        try:
            return datetime.fromtimestamp(int(ts), tz=timezone.utc)
        except (ValueError, OSError):
            return None
