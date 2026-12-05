"""Client cloud EseeCloud (openapi.dvr163.com) — port Python de app/src/eseecloud.ts.

Sert uniquement à l'état « en ligne » (getDeviceState) et à lister les devices.
Stdlib uniquement (urllib + hashlib) → aucune dépendance à installer dans HA.
Signatures MD5 extraites de libencrypt.so (cf. SERVER_SIGN_KEYS).
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request

SERVER_SIGN_KEYS = [
    "fjklsd,.,ft",             # 0
    "928jkad1l3k>63by46izw5e", # 1
    "JaSfe.?>pa",              # 2
    "8oi2j^d#98LIU23",         # 3  (clé des DeviceApi / Dvas)
    "Japass^2>.j",             # 4  (sel login)
    "JApass>,.ltd",            # 5
]

DEFAULT_BASE = "https://openapi.dvr163.com"
APP_BUNDLE = "Wa5sQRJYB9Fq4eKlm74GvpF7"
REAL_BUNDLE = "pmcRczkOdz4SczkUdzwVdj4T"
UA = "okhttp/4.10.0"


def _md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _login_verify(nonce: str, user: str, request_id: str) -> str:
    return _md5(nonce.upper() + user.upper() + request_id.upper() + SERVER_SIGN_KEYS[4])


class CloudError(Exception):
    pass


class CloudClient:
    """Login + appels DeviceApi signés. Token gardé en mémoire (pas de cache disque)."""

    def __init__(self, user: str, password: str,
                 base_url: str = DEFAULT_BASE,
                 app_bundle: str = APP_BUNDLE,
                 real_bundle: str = REAL_BUNDLE,
                 phone_type: str = "LE2115",
                 phone_imei: str = "2f5191e5f4924e61a62f38213d36445e"):
        self.user = user
        self.password = password
        self.base_url = base_url.rstrip("/")
        self.app_bundle = app_bundle
        self.real_bundle = real_bundle
        self.phone_type = phone_type
        self.phone_imei = phone_imei
        self.cookie = ""
        self.token: str | None = None
        self.token_exp: float | None = None

    # ── HTTP bas niveau
    def _request(self, method: str, path: str, query: dict, form: dict | None = None,
                 timeout: float = 10.0):
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = urllib.parse.urlencode(form).encode() if form is not None else None
        headers = {"User-Agent": UA, "Accept-Encoding": "identity"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sc = resp.headers.get("Set-Cookie", "")
            if "PHPSESSID=" in sc:
                self.cookie = "PHPSESSID=" + sc.split("PHPSESSID=", 1)[1].split(";", 1)[0]
            body = resp.read().decode("utf-8", "replace")
        try:
            return resp.status, json.loads(body)
        except Exception:
            return resp.status, {"raw": body}

    def _nonce(self):
        _, j = self._request("GET", "/message/nonce", {"method": "get"})
        return j.get("nonce", ""), j.get("request_id", "")

    # ── Auth
    def login(self) -> None:
        nonce, request_id = self._nonce()
        verify = _login_verify(nonce, self.user, request_id)
        status, data = self._request("POST", "/user/user", {"app_bundle": self.app_bundle}, {
            "method": "login_v2",
            "user": self.user,
            "password": _md5(self.password),
            "verify": verify,
            "request_id": request_id,
            "real_bundle": self.real_bundle,
            "phone_type": self.phone_type,
            "phone_imei": self.phone_imei,
        })
        if status != 200 or data.get("error"):
            raise CloudError(f"login échoué: {status} {data}")
        self.token = data.get("access_token") or data.get("token")
        exp = data.get("expire_in") or data.get("expires_in") or 0
        self.token_exp = time.time() + exp if exp else None
        if not self.token:
            raise CloudError(f"pas de token: {data}")

    def _ensure_token(self):
        if self.token and (not self.token_exp or time.time() + 60 < self.token_exp):
            return
        self.login()

    # ── DeviceApi signé (sign = md5(concat name+value triés + KEY[3]))
    def device_api(self, api_name: str, fields: dict) -> dict:
        self._ensure_token()
        form = {k: str(v) for k, v in fields.items()}
        form.setdefault("accessToken", self.token)
        concat = "".join(k + form[k] for k in sorted(form))
        form["sign"] = _md5(concat + SERVER_SIGN_KEYS[3])
        status, data = self._request("POST", f"/NewAppApi/DeviceApi/{api_name}",
                                     {}, form)
        if status != 200:
            raise CloudError(f"{api_name} HTTP {status}: {data}")
        return data

    def get_device_state(self, eseeid: str) -> dict:
        """Renvoie le dict {'eseeid','status',...} ou lève. status 1=online, 0=offline."""
        data = self.device_api("getDeviceState", {
            "appBundle": self.app_bundle,
            "eseeids": json.dumps([eseeid]),
        })
        lst = (data.get("data") or {}).get("list") or []
        for item in lst:
            if str(item.get("eseeid")) == str(eseeid):
                return item
        raise CloudError(f"eseeid absent de la réponse: {data}")

    def is_online(self, eseeid: str) -> bool:
        return int(self.get_device_state(eseeid).get("status", 0)) == 1
