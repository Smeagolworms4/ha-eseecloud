"""Découverte LAN directe d'une caméra EseeCloud / JUAN (protocole « SOUP », UDP 9015).

But : trouver la caméra **sur le réseau local** (sans passer par le rendez-vous cloud
NGW), pour ouvrir le flux en direct. La caméra réveillée fait tourner un serveur de
découverte type SSDP sur UDP 9015 (`iot_broadcast_server_init(0x2337)`). On diffuse une
requête `search` et on écoute les réponses (elles contiennent l'eseeid + l'IP/les ports).

⚠️ À valider **caméra réveillée + sur le même sous-réseau que cette machine**. Ce script
est surtout une SONDE : il dumpe TOUTES les réponses brutes pour figer le format exact,
puis on câblera la connexion directe dans stream.py.

Usage :
    python3 lan_discover.py                 # scanne 8 s, affiche tout
    python3 lan_discover.py --eseeid 69771… # met en évidence la caméra cible
    python3 lan_discover.py --broadcast 192.168.0.255 --time 15
"""
from __future__ import annotations

import argparse
import json
import random
import socket
import sys
import time

PORT = 9015


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def _requests(eseeid: str | None):
    """Quelques variantes de requête 'search' (le format exact sera figé au 1er live)."""
    ticket = random.randint(1, 2**31)
    variants = [
        {"version": "1.0", "method": "search", "uid": eseeid or "", "ticket": ticket},
        {"version": "1.0", "method": "search", "uid": "", "ticket": ticket},
        {"method": "search", "uid": eseeid or ""},
    ]
    return [json.dumps(v).encode() for v in variants]


def _broadcast_addrs(explicit: str | None):
    addrs = ["255.255.255.255"]
    if explicit:
        addrs.insert(0, explicit)
    return addrs


def discover(eseeid: str | None, broadcast: str | None, seconds: float):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind(("", 0))
    s.settimeout(1.0)

    reqs = _requests(eseeid)
    addrs = _broadcast_addrs(broadcast)
    for a in addrs:
        for r in reqs:
            try:
                s.sendto(r, (a, PORT))
            except OSError as e:
                log(f"[warn] envoi {a}:{PORT} KO: {e}")
    log(f"[lan] requêtes 'search' diffusées vers {addrs}:{PORT} — écoute {seconds:.0f}s…")

    found = {}
    t_end = time.time() + seconds
    resend = time.time() + 2
    while time.time() < t_end:
        if time.time() > resend:  # re-diffuse périodiquement
            for a in addrs:
                try:
                    s.sendto(reqs[0], (a, PORT))
                except OSError:
                    pass
            resend = time.time() + 2
        try:
            data, src = s.recvfrom(65535)
        except socket.timeout:
            continue
        txt = data.decode("utf-8", "replace")
        log(f"\n[réponse] de {src[0]}:{src[1]} ({len(data)} o)")
        log("  brut:", txt[:400].replace("\n", " "))
        info = _extract(txt)
        if info:
            log("  → parsé:", info)
            eid = info.get("eseeid") or info.get("uid")
            if eid:
                found[eid] = {**info, "src_ip": src[0]}
                if eseeid and str(eid) == str(eseeid):
                    log("  ★ C'EST LA CAMÉRA CIBLE ★")
    s.close()
    return found


def _extract(txt: str) -> dict:
    """Essaie JSON puis XML/SOUP pour en tirer eseeid/ip/ports."""
    out = {}
    try:
        j = json.loads(txt)
        for k in ("eseeid", "uid", "ip", "tcpport", "udpport", "port", "mac", "name"):
            if k in j:
                out[k] = j[k]
        if out:
            return out
    except Exception:
        pass
    import re
    for key in ("eseeid", "uid", "ip", "tcpport", "udpport", "port", "mac", "name"):
        m = re.search(rf'{key}\s*=\s*"([^"]*)"', txt) or re.search(rf'"{key}"\s*:\s*"?([^",}}]+)', txt)
        if m:
            out[key] = m.group(1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eseeid", default=None, help="eseeid cible à mettre en évidence")
    ap.add_argument("--broadcast", default=None, help="adresse de broadcast du sous-réseau, ex 192.168.0.255")
    ap.add_argument("--time", type=float, default=8.0, help="durée d'écoute (s)")
    args = ap.parse_args()
    found = discover(args.eseeid, args.broadcast, args.time)
    log("\n=== BILAN ===")
    if not found:
        log("Aucune caméra n'a répondu sur UDP 9015.")
        log("→ Soit la caméra est endormie/hors-ligne, soit elle n'est pas sur ce sous-réseau,")
        log("  soit le broadcast n'est pas reçu (VLAN/SSID différent). Réessayer réveillée.")
    else:
        for eid, info in found.items():
            log(f"  {eid}: {info}")


if __name__ == "__main__":
    main()
