"""Coordinator : interroge l'état cloud (en ligne) et relaie les commandes kp2p."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USER,
    CONF_ESEEID,
    CONF_HASH,
    DEFAULT_HASH,
    DOMAIN,
    SCAN_INTERVAL_SECONDS,
)
from .kp2p.client import EseeClient
from .kp2p.cloud import CloudClient

_LOGGER = logging.getLogger(__name__)


class EseeCoordinator(DataUpdateCoordinator):
    """Garde l'état (online, batterie, signal) et sérialise les commandes."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.data[CONF_ESEEID]}",
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.entry = entry
        self.eseeid = entry.data[CONF_ESEEID]
        self.hash = entry.data.get(CONF_HASH, DEFAULT_HASH)
        self.client = EseeClient(self.eseeid, self.hash)
        self._cloud: CloudClient | None = None
        user = entry.data.get(CONF_CLOUD_USER)
        pwd = entry.data.get(CONF_CLOUD_PASSWORD)
        if user and pwd:
            self._cloud = CloudClient(user, pwd)

    async def _async_update_data(self) -> dict:
        """Rafraîchit l'état en ligne via le cloud (si configuré)."""
        data = dict(self.data or {})
        if self._cloud is None:
            # pas de cloud : on ne connaît pas l'état hors d'une session active
            data.setdefault("online", None)
            return data
        try:
            item = await self.hass.async_add_executor_job(
                self._cloud.get_device_state, self.eseeid
            )
        except Exception as err:  # noqa: BLE001
            # une panne cloud ne doit pas rendre la caméra (go2rtc) indisponible
            _LOGGER.warning("état cloud indisponible: %s", err)
            data["online"] = None
            return data
        data["online"] = int(item.get("status", 0)) == 1
        if "log_time" in item:
            data["last_seen"] = item.get("log_time")
        # batterie/signal si le cloud les expose un jour
        for k_src, k_dst in (("battery", "battery"), ("elec", "battery"),
                             ("signal", "signal"), ("csq", "signal")):
            if k_src in item:
                data[k_dst] = item[k_src]
        return data

    # ── commandes (exécutées hors event loop) ────────────────────────────────
    async def async_wake(self) -> bool:
        return await self.hass.async_add_executor_job(self.client.wake)

    async def async_set_light(self, on: bool, dur_sec: int = 30):
        return await self.hass.async_add_executor_job(
            self.client.set_light, on, dur_sec
        )

    async def async_ptz(self, direction: str):
        return await self.hass.async_add_executor_job(self.client.ptz, direction)

    async def async_channel_status(self):
        return await self.hass.async_add_executor_job(self.client.channel_status)
