"""Couche NGW : rendez-vous P2P EseeCloud/JUAN (réveil de la caméra).

Reverse depuis une capture réseau + libIOTLink.so (link_ngw_sign4app @001187bc).
Le NGW est en **HTTP pur (port 80, pas de TLS)** → entièrement reproductible.

Flux :
  1. GET http://ngw-cli-4.dvr163.com/address/clientV2?id=<eseeid>&ch_count=N&extconv=3
       &timestamp=<ts>&sign=<sign>&r=<rand>   (User-Agent: KP2P)
     -> JSON { ipv4, udpport, tcpport, sslport, apconv/adconv/amconv, extconv[],
               stun{ipv4,port}, sid, forcetcp, double_channel }
  2. Connexion au relais <ipv4>:<tcpport> en **WebSocket** :
       GET /index.html?key=<apconv>&version=2&timeout=60  (header clientid: <apconv>)
     puis trames WebSocket binaires portant le protocole ARQ/kp2p (magic ab bc cd de).
     (étape 2 : en cours de reverse, voir reverse_notes/SPEC_ngw_relay.md)

Le `sign` (link_ngw_sign4app) — VÉRIFIÉ exact contre capture :
  q    = UPPER("ch_count=%d&extconv=%d&id=%s&r=%u&timestamp=%u")  (ordre alpha)
  s1   = md5_hex(q)
  off  = timestamp % 10 ; ln = (timestamp//10)%10 + 1
  sign = md5_hex( s1[off:off+ln] + "9an-ngw$app&*<timestamp>" )
"""
from __future__ import annotations

import hashlib
import http.client
import json
import random
import time

NGW_HOST = "ngw-cli-4.dvr163.com"


def _md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def ngw_sign(eseeid: str, ch_count: int, extconv: int, r: int, timestamp: int) -> str:
    q = f"ch_count={ch_count}&extconv={extconv}&id={eseeid}&r={r}&timestamp={timestamp}".upper()
    s1 = _md5(q)
    off = timestamp % 10
    ln = (timestamp // 10) % 10 + 1
    return _md5(s1[off : off + ln] + f"9an-ngw$app&*{timestamp}")


def get_rendezvous(eseeid: str, ch_count: int = 4, host: str = NGW_HOST, timeout: float = 10.0) -> dict:
    """Appelle le NGW et renvoie l'adresse de rendez-vous P2P (dict JSON).

    N'a PAS besoin que la caméra soit réveillée (c'est un serveur cloud).
    """
    ts = int(time.time())
    r = random.randint(10_000_000, 99_999_999)
    sign = ngw_sign(eseeid, ch_count, 3, r, ts)
    path = (
        f"/address/clientV2?id={eseeid}&ch_count={ch_count}"
        f"&extconv=3&timestamp={ts}&sign={sign}&r={r}"
    )
    conn = http.client.HTTPConnection(host, 80, timeout=timeout)
    conn.request("GET", path, headers={"User-Agent": "KP2P", "Accept": "*/*", "Connection": "close"})
    resp = conn.getresponse()
    body = resp.read().decode("utf-8", "replace")
    conn.close()
    if resp.status != 200:
        raise RuntimeError(f"NGW HTTP {resp.status}: {body[:200]}")
    return json.loads(body)


if __name__ == "__main__":
    import sys
    eid = sys.argv[1] if len(sys.argv) > 1 else "YOUR_ESEEID"
    print(json.dumps(get_rendezvous(eid), indent=2))
