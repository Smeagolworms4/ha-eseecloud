"""Faux serveur « pm.dvr163.com » local — réveil 100% local (sans cloud).

Principe (conforme à la contrainte « rien de cassé ») : le firmware de la caméra **ne
vérifie aucun certificat** → un certificat **auto-signé** est accepté. On présente donc,
sur le LAN, un serveur qui se fait passer pour `pm.dvr163.com:443`. Il faut pour cela que
la **caméra** résolve `pm.dvr163.com` vers CETTE machine (redirection DNS locale :
routeur / Pi-hole / AdGuard / dnsmasq).

Phase 1 (CE script) : **capture**. On termine le TLS avec notre cert et on LOGGE tout ce
que la caméra envoie, en clair, en tentant de décoder les trames ARQ (`abbccdde`). Ça
permet de reverser le protocole côté device (enregistrement/keepalive/push) SANS déchiffrer
quoi que ce soit sur le téléphone.

Phase 2 (à coder une fois le protocole vu) : répondre pour maintenir la connexion et
envoyer l'ordre de réveil à la demande (HTTP local / fichier trigger).

⚠️ Écoute sur le port privilégié 443 → lancer en root (ou --port 8443 derrière une redir).
⚠️ Tant que la redirection DNS est active, la caméra ne joint plus le vrai pm (prévoir un
   split-DNS si tu veux garder le réveil via l'appli officielle en parallèle).

Usage :
    sudo python3 fake_pm.py                 # génère le cert au besoin, écoute :443
    sudo python3 fake_pm.py --port 8443 --log /tmp/pm_capture.log
"""
from __future__ import annotations

import argparse
import datetime
import os
import socket
import ssl
import subprocess
import sys
import threading

import proto

HOST_CN = "pm.dvr163.com"


def log(msg, path=None):
    line = f"{datetime.datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line, file=sys.stderr, flush=True)
    if path:
        with open(path, "a") as f:
            f.write(line + "\n")


def ensure_cert(certfile: str, keyfile: str):
    """Génère un cert auto-signé pm.dvr163.com via openssl si absent."""
    if os.path.exists(certfile) and os.path.exists(keyfile):
        return
    cmd = [
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", keyfile, "-out", certfile, "-days", "3650",
        "-subj", f"/CN={HOST_CN}",
        "-addext", f"subjectAltName=DNS:{HOST_CN},DNS:*.dvr163.com",
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    log(f"[cert] auto-signé généré pour {HOST_CN}")


def _dump(buf: bytes, logpath):
    """Dumpe un bloc reçu : hex court + tentative de décodage ARQ."""
    log(f"  <<< {len(buf)} o  hex[:64]={buf[:64].hex()}", logpath)
    # cherche des trames ARQ 'abbccdde'
    off = 0
    while True:
        i = buf.find(proto.ARQ_MAGIC, off)
        if i < 0 or len(buf) - i < 32:
            break
        a = proto.arq_decode(bytes(buf[i:]))
        if not a:
            break
        log(f"      ARQ type=0x{a['type']:x} (={a['type']}) counter={a['counter']} "
            f"sid=0x{a['sid']:08x} ilen={a['ilen']} inner={a['inner'][:48].hex()}", logpath)
        off = i + 32 + max(0, a["ilen"])
    # texte lisible éventuel
    try:
        t = buf.decode("utf-8")
        printable = sum(c.isprintable() or c in "\r\n\t" for c in t)
        if printable > len(t) * 0.7:
            log(f"      texte: {t[:200]!r}", logpath)
    except Exception:
        pass


def handle(conn, addr, logpath):
    log(f"[conn] ★ connexion de {addr[0]}:{addr[1]} ★", logpath)
    try:
        conn.settimeout(120)
        while True:
            data = conn.recv(65536)
            if not data:
                log(f"[conn] {addr[0]} fermée", logpath)
                break
            _dump(data, logpath)
            # Phase 1 : on ne répond pas encore (capture pure).
            # Phase 2 : répondre ici (ACK CONNECT opcode 0, etc.) pour garder la session.
    except Exception as e:  # noqa: BLE001
        log(f"[conn] {addr[0]} erreur: {e}", logpath)
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=443)
    ap.add_argument("--certdir", default=".")
    ap.add_argument("--log", default=None, help="fichier de capture en plus de stderr")
    args = ap.parse_args()

    certfile = os.path.join(args.certdir, "pm_cert.pem")
    keyfile = os.path.join(args.certdir, "pm_key.pem")
    ensure_cert(certfile, keyfile)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile, keyfile)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", args.port))
    srv.listen(8)
    log(f"[pm] faux pm.dvr163.com en écoute sur :{args.port} (TLS auto-signé). "
        f"Redirige le DNS de la caméra: {HOST_CN} → cette machine.", args.log)

    while True:
        raw, addr = srv.accept()
        try:
            conn = ctx.wrap_socket(raw, server_side=True)
        except ssl.SSLError as e:
            log(f"[tls] handshake KO de {addr[0]}: {e}", args.log)
            raw.close()
            continue
        threading.Thread(target=handle, args=(conn, addr, args.log), daemon=True).start()


if __name__ == "__main__":
    main()
