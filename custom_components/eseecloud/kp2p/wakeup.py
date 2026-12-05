"""Réveil d'une caméra batterie EseeCloud/JUAN via pm.dvr163.com (TLS).

Reconstruit depuis libIOTLink.c (voir refs reverse_notes/SPEC_wakeup.md) :
  TLS pm.dvr163.com:443 -> CONNECT (ARQ opcode 0) -> WAKEUP_LOGIN (ARQ opcode 400,
  payload 156 o = eseeid + version) -> réponse 0x191 WAKEUP_LOGIN_RES.

⚠️ Pas encore validé en live (caméra à plat au moment de l'écriture). Deux inconnues
   marquées ASSUMPTION ci-dessous ; se lèvent au 1er test caméra en ligne, ou via une
   capture PCAPdroid à déchiffrement TLS.
"""
from __future__ import annotations

import socket
import ssl
import struct
import time

from . import proto

WAKEUP_HOST = "pm.dvr163.com"
WAKEUP_PORT = 443
SDK_VERSION = "1.5.1.44"

OP_CONNECT = 0           # link connect/hello (FUN_0010f5a0)
OP_WAKEUP_LOGIN = 400    # 0x190  (FUN_0010fc5c)
OP_WAKEUP_LOGIN_RES = 0x191


def build_wakeup_payload(eseeid: str, version: str = SDK_VERSION) -> bytes:
    """Les 156 octets du WAKEUP_LOGIN (layout confirmé FUN_0010fc5c)."""
    buf = bytearray(0x9c)                      # 156 o, zéros
    e = eseeid.encode("ascii")[:31]
    buf[32:32 + len(e)] = e                    # [32:64] eseeid null-padded
    v = version.encode("ascii")[:59]
    buf[96:96 + len(v)] = v                    # [96:156] version null-padded
    return bytes(buf)


def _recv_arq(sock, timeout=6.0):
    """Lit une trame ARQ (32 o d'en-tête + inner) ; renvoie le dict proto.arq_decode."""
    sock.settimeout(timeout)
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            d = sock.recv(65536)
        except socket.timeout:
            break
        if not d:
            break
        buf += d
        # cherche le magic (le transport peut préfixer, p.ex. une trame WS)
        i = buf.find(proto.ARQ_MAGIC)
        if i >= 0 and len(buf) - i >= 32:
            a = proto.arq_decode(bytes(buf[i:]))
            if a and len(buf) - i >= 32 + a["ilen"]:
                return a
    return None


def wake(eseeid: str, host: str = WAKEUP_HOST, port: int = WAKEUP_PORT,
         verbose: bool = True) -> dict:
    """Tente de réveiller la caméra. Renvoie {'ok':bool, 'connect_ack':..., 'res':...}."""
    def log(*a):
        if verbose:
            print(*a, flush=True)

    ctx = ssl.create_default_context()
    # Le client natif ne vérifie pas le cert ; nous, on vérifie le vrai pm.dvr163.com
    # (connexion sortante standard). Si le SNI/cert pose problème, basculer en
    # CERT_NONE — mais par défaut on reste propre.
    raw = socket.create_connection((host, port), timeout=8)
    s = ctx.wrap_socket(raw, server_hostname=host)
    log(f"[tls] connecté {host}:{port} — {s.version()} {s.cipher()[0]}")

    sid = 0            # ASSUMPTION: 0 avant handshake (conn+0x14)
    counter = 0        # ASSUMPTION: 0 au départ (param_4)
    f5 = 0xffffffff    # f5 observé sur trames pré-session

    # 1) CONNECT (opcode 0, inner vide)
    s.sendall(proto.arq_encode(OP_CONNECT, counter, sid, b"", f5=f5))
    log("[wake] CONNECT (opcode 0) envoyé")
    ack = _recv_arq(s)
    if ack:
        log(f"[wake] CONNECT ack: type=0x{ack['type']:x} sid=0x{ack['sid']:08x} "
            f"ilen={ack['ilen']} inner={ack['inner'][:32].hex()}")
        if ack["sid"]:            # le serveur nous donne le sid de session
            sid = ack["sid"]
    else:
        log("[wake] pas de réponse au CONNECT (transport peut-être WS-over-TLS → à adapter)")

    # 2) WAKEUP_LOGIN (opcode 400, payload 156 o)
    payload = build_wakeup_payload(eseeid)
    counter += 1
    s.sendall(proto.arq_encode(OP_WAKEUP_LOGIN, counter, sid, payload, f5=f5))
    log(f"[wake] WAKEUP_LOGIN (opcode 400, {len(payload)} o, eseeid={eseeid}) envoyé")
    res = _recv_arq(s, timeout=8.0)
    ok = False
    if res:
        log(f"[wake] réponse: type=0x{res['type']:x} sid=0x{res['sid']:08x} "
            f"ilen={res['ilen']} inner={res['inner'][:48].hex()}")
        ok = res["type"] == OP_WAKEUP_LOGIN_RES
    else:
        log("[wake] pas de WAKEUP_LOGIN_RES")
    s.close()
    return {"ok": ok, "connect_ack": ack, "res": res, "sid": sid}


if __name__ == "__main__":
    import sys
    eid = sys.argv[1] if len(sys.argv) > 1 else "YOUR_ESEEID"
    r = wake(eid)
    print("\nRÉSULTAT réveil ok =", r["ok"])
