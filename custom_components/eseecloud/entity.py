"""Base commune : lie toutes les entités au même appareil HA."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EseeCoordinator


class EseeEntity(CoordinatorEntity[EseeCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EseeCoordinator):
        super().__init__(coordinator)
        self._eseeid = coordinator.eseeid

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._eseeid)},
            name=f"EseeCloud {self._eseeid}",
            manufacturer="EseeCloud / JUAN",
            model="WiFi battery camera",
        )
