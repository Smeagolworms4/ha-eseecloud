"""Entité caméra : flux live servi par le conteneur go2rtc (RTSP/WebRTC)."""
from __future__ import annotations

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_RTSP_URL, DEFAULT_RTSP, DOMAIN
from .entity import EseeEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([EseeCamera(coordinator, entry)])


class EseeCamera(EseeEntity, Camera):
    _attr_name = None  # nom = nom de l'appareil
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator, entry: ConfigEntry):
        EseeEntity.__init__(self, coordinator)
        Camera.__init__(self)
        self.entry = entry
        self._attr_unique_id = f"{self._eseeid}_camera"

    @property
    def use_stream_for_still_image(self) -> bool:
        return True

    async def stream_source(self) -> str | None:
        return self.entry.data.get(CONF_RTSP_URL, DEFAULT_RTSP)

    @property
    def available(self) -> bool:
        # la caméra reste « disponible » ; le flux s'ouvre à la demande via go2rtc
        return True
