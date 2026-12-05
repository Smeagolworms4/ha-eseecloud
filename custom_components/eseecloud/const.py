"""Constantes de l'intégration eseecloud."""
from __future__ import annotations

DOMAIN = "eseecloud"

# clés de config entry
CONF_ESEEID = "eseeid"
CONF_HASH = "login_hash"
CONF_RTSP_URL = "rtsp_url"
CONF_CLOUD_USER = "cloud_user"
CONF_CLOUD_PASSWORD = "cloud_password"

DEFAULT_RTSP = "rtsp://127.0.0.1:18654/camera"
DEFAULT_HASH = ""

# intervalle de rafraîchissement de l'état en ligne (cloud), en secondes
SCAN_INTERVAL_SECONDS = 120

PLATFORMS = ["camera", "binary_sensor", "sensor", "light", "button"]
