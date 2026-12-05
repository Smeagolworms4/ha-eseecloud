"""Client kp2p synchrone pour piloter la caméra (hors flux vidéo, géré par go2rtc).

Réutilise la poignée de main prouvée en live (NGW → ctrl register → relais média →
open 0x24/0x25 → setup 0x14 → login 0x8c) puis envoie des commandes :
  - JSON op 0x50  : état (ChannelStatus → batterie/signal), lumière (R/LightManCtrl)
  - cmd 0x14      : PTZ
  - réveil        : wakeup.wake (TLS pm.dvr163.com)

Tout est SYNCHRONE et bloquant → à appeler depuis un executor côté Home Assistant.
Les chemins non encore validés en live sont marqués « ⚠️ non validé ».
"""
from __future__ import annotations

import base64
import json
import os
import random
import socket
import struct
import time

from . import ngw, proto
from .wakeup import wake as _wake

HASH = ""  # hash login (fourni par la config de l'intégration)


def _ws_connect(ip, port, conv, timeout=8):
    key = base64.b64encode(os.urandom(16)).decode()
    host = ip.replace(".", "-") + ".kp2p.dvr163.com"
    req = (f"GET /index.html?key={conv}&version=2&timeout=60&TEST=true HTTP/1.1\r\n"
           f"Connection: Upgrade\r\nHost: {host}\r\nOrigin: http://{ip}\r\n"
           f"Sec-WebSocket-Extensions: x-webkit-deflate-frame\r\n"
           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
           f"Upgrade: websocket\r\nclientid: {conv}\r\n\r\n").encode()
    s = socket.create_connection((ip, port), timeout=timeout)
    s.settimeout(4)
    s.sendall(req)
    r = s.recv(4096)
    if b"101" not in r.split(b"\r\n")[0]:
        raise RuntimeError("WS upgrade KO: " + r[:80].decode("latin1"))
    return s


def _parse_kp2p(buf):
    """Messages kp2p complets de buf -> (events[(op,body)], octets_consommés)."""
    i, n, ev = 0, len(buf), []
    while i + 24 <= n:
        if buf[i:i + 4] == b"P2PK":
            plen = struct.unpack("<I", buf[i + 20:i + 24])[0]
            if i + 24 + plen > n:
                break
            op = struct.unpack("<I", buf[i + 12:i + 16])[0]
            ev.append((op, buf[i + 24:i + 24 + plen]))
            i += 24 + plen
        else:
            a = buf.find(b"P2PK", i + 1)
            if a < 0:
                break
            i = a
    return ev, i


class Session:
    """Session kp2p ouverte (relais média + login). Utilisable comme context manager."""

    def __init__(self, eseeid: str, hash_: str = HASH):
        self.eseeid = eseeid
        self.hash = hash_
        self.cs = None
        self.ms = None
        self.sid = 0
        self.cnt = 0x10000
        self._buf = bytearray()
        self._kp2p = bytearray()

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *a):
        self.close()

    def _login_msg(self):
        buf = bytearray(2048)
        buf[0:5] = b"admin"
        buf[1024:1024 + 32] = self.hash.encode()
        return proto.p2pk_encode(0x8c, bytes(buf))

    def _send(self, p2pk_msg):
        self.ms.sendall(proto.ws_encode(proto.arq_encode(0x2b, self.cnt, self.sid, p2pk_msg)))
        self.cnt += 1

    def connect(self, open_timeout=16):
        """Poignée de main complète jusqu'au login. Lève si la caméra n'est pas prête."""
        rv = ngw.get_rendezvous(self.eseeid)
        ip, port = rv["ipv4"], int(rv["tcpport"])
        apconv, amconv, self.sid = rv["apconv"], rv["amconv"], rv["sid"]

        cs = _ws_connect(ip, port, apconv)
        reg = (b"\x00\x00\x00\x00" + os.urandom(4) + self.eseeid.encode()
               + b"\x00" * 22 + b"\x01\x00\x00\x00\x01\x00\x00\x00")
        cs.sendall(proto.ws_encode(proto.arq_encode(0x2d, self.cnt, self.sid, reg)))
        self.cnt += 1
        fr, _ = proto.ws_decode(cs.recv(4096))
        mip = None
        for _op, pl in fr:
            a = proto.arq_decode(pl)
            if a and a["type"] == 0x10:
                inn = a["inner"]
                for j in range(3, len(inn)):
                    if inn[j] == 0xac and inn[j - 1] in range(230, 245):
                        b = inn[j - 3:j + 1]
                        mip = f"{b[3]}.{b[2]}.{b[1]}.{b[0]}"
                        break
        if not mip:
            cs.close()
            raise RuntimeError("pas d'IP relais média (caméra hors ligne ?)")
        self.cs = cs

        ms = _ws_connect(mip, 19999, amconv)
        ms.settimeout(3)
        self.ms = ms
        got25 = False
        t_end = time.time() + open_timeout
        while time.time() < t_end and not got25:
            ms.sendall(proto.ws_encode(proto.arq_encode(0x24, self.cnt, self.sid, b"", f5=0xffffffff)))
            self.cnt += 1
            t0 = time.time()
            while time.time() - t0 < 2:
                try:
                    d = ms.recv(65536)
                except socket.timeout:
                    break
                if not d:
                    break
                self._buf += d
                frs, rem = proto.ws_decode(bytes(self._buf))
                self._buf[:] = rem
                for _op, pl in frs:
                    a = proto.arq_decode(pl)
                    if a and a["type"] == 0x25:
                        got25 = True
        if not got25:
            self.close()
            raise RuntimeError("pas d'open-ACK 0x25 (caméra endormie ?)")

        ms.sendall(proto.ws_encode(proto.arq_encode(0x14, 0, self.sid,
                   struct.pack("<I", self.sid) + b"\x10\x00\x00\x00")))
        self._send(self._login_msg())
        time.sleep(0.6)

    def send_json(self, obj, wait=2.5):
        """Envoie une requête JSON op 0x50 et renvoie le 1er JSON 0x51 reçu (ou None)."""
        txt = json.dumps(obj).encode()
        self._send(proto.p2pk_encode(0x50, struct.pack("<I", len(txt)) + txt))
        t_end = time.time() + wait
        self.ms.settimeout(1.5)
        while time.time() < t_end:
            try:
                d = self.ms.recv(65536)
            except socket.timeout:
                continue
            if not d:
                break
            self._buf += d
            frs, rem = proto.ws_decode(bytes(self._buf))
            self._buf[:] = rem
            for _op, pl in frs:
                a = proto.arq_decode(pl)
                if a and a["type"] in (0x13, 0x2b):
                    self._kp2p += a["inner"]
            ev, used = _parse_kp2p(bytes(self._kp2p))
            del self._kp2p[:used]
            for op, body in ev:
                if op == 0x51:
                    try:
                        j = body[4:].split(b"\x00", 1)[0].decode("utf-8", "replace")
                        return json.loads(j)
                    except Exception:
                        return {"raw": body[4:120].hex()}
        return None

    def _auth(self):
        return {"Verify": "", "username": "admin", "password": self.hash}

    def get_channel_status(self):
        """ChannelStatus → batterie/signal (⚠️ réponse 0x51 à fiabiliser en live)."""
        return self.send_json({
            "IPCam": {"ChannelStatus": [], "DeviceInfo": {}},
            "Version": "2.0.0", "Method": "get", "Authorization": self._auth(),
        })

    def set_light(self, on: bool, dur_sec: int = 30):
        """Projecteur ON/OFF via R/LightManCtrl (⚠️ non validé live)."""
        return self.send_json({
            "IPCam": {"R/LightManCtrl": {"Operate": 1 if on else 0, "DurSec": int(dur_sec)}},
            "Version": "2.0.0", "Method": "set", "Authorization": self._auth(),
        })

    # Directions PTZ (cmd 0x14). ⚠️ format du corps non validé live.
    PTZ = {"up": 0, "down": 1, "left": 2, "right": 3, "stop": 4}

    def ptz(self, direction: str, speed: int = 4):
        code = self.PTZ.get(direction)
        if code is None:
            raise ValueError(f"direction PTZ inconnue: {direction}")
        stop = 1 if direction == "stop" else 0
        body = struct.pack("<IIII", 0, code, int(speed), stop)  # channel, cmd, speed, stop
        self._send(proto.p2pk_encode(0x14, body, tick=random.randint(1, 2**31)))
        time.sleep(0.2)

    def close(self):
        for s in (self.cs, self.ms):
            try:
                if s:
                    s.close()
            except Exception:
                pass
        self.cs = self.ms = None


# ── Façade « one-shot » : ouvre une session, fait l'action, ferme. ───────────────
class EseeClient:
    def __init__(self, eseeid: str, hash_: str = HASH):
        self.eseeid = eseeid
        self.hash = hash_

    def wake(self) -> bool:
        try:
            return bool(_wake(self.eseeid, verbose=False).get("ok"))
        except Exception:
            return False

    def channel_status(self):
        with Session(self.eseeid, self.hash) as s:
            return s.get_channel_status()

    def set_light(self, on: bool, dur_sec: int = 30):
        with Session(self.eseeid, self.hash) as s:
            return s.set_light(on, dur_sec)

    def ptz(self, direction: str, speed: int = 4):
        with Session(self.eseeid, self.hash) as s:
            s.ptz(direction, speed)
