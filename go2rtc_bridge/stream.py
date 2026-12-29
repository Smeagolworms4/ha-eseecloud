"""go2rtc exec source: connect an EseeCloud / JUAN battery camera and write the
**H.264/H.265 Annex-B** elementary stream to stdout (logs go to stderr).
The camera's codec (H.264 or H.265) is detected and logged; ffmpeg downstream
auto-detects it too, so no `-f` hint is needed in the go2rtc exec pipeline.

Usage (standalone, inside the go2rtc container):
    python3 stream.py <ESEEID> --hash <LOGIN_HASH> --stream 1

go2rtc.yaml (pipe through ffmpeg → RTSP, the reliable path):
    streams:
      camera:
        - 'exec:sh -c "cd /config && python3 stream.py <ESEEID> --hash <HASH> --stream 1
           | ffmpeg -framerate 15 -f hevc -i pipe:0 -c:v copy -rtsp_transport tcp -f rtsp {output}"'

Proven pipeline: NGW -> ctrl WS + register -> media WS -> open 0x24 (ACK 0x25)
-> setup 0x14 -> login 0x8c -> open_stream 0x1e -> NARF/MARF H.265. If the camera
is asleep, --wake tries the TLS wake-up first (wakeup.py).

The login hash and eseeid are YOUR camera's identifiers — pass them as arguments
or via the ESEE_ESEEID / ESEE_HASH environment variables. Nothing is hard-coded.
"""
from __future__ import annotations

import argparse
import base64
import os
import random
import socket
import struct
import sys
import time

import ngw
import proto

HASH = ""  # réglé depuis --hash / $ESEE_HASH


def log(*a):
    print("[stream]", *a, file=sys.stderr, flush=True)


def detect_codec(annexb: bytes):
    """Devine le codec d'une trame Annex-B (start code 00 00 00 01).

    H.265/HEVC : en-tête NAL sur 2 octets, type = (b0>>1)&0x3F ; VPS/SPS/PPS = 32..34.
    H.264/AVC  : en-tête NAL sur 1 octet,  type =  b0    &0x1F ; SPS/PPS    = 7..8.
    Renvoie "h265", "h264" ou None si indéterminé. Purement informatif : le flux
    reste copié tel quel (`-c:v copy`) et ffmpeg détecte le codec de son côté.
    """
    i = annexb.find(b"\x00\x00\x00\x01")
    if i < 0 or i + 4 >= len(annexb):
        return None
    b0 = annexb[i + 4]
    if (b0 >> 1) & 0x3F in (32, 33, 34):
        return "h265"
    if b0 & 0x1F in (7, 8):
        return "h264"
    return None


def ws_connect(ip, port, conv, timeout=8):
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


def _login_msg():
    buf = bytearray(2048)
    buf[0:5] = b"admin"
    buf[1024:1024 + 32] = HASH.encode()
    return proto.p2pk_encode(0x8c, bytes(buf))


def _open_stream_msg(channel, stream, op=2):
    return proto.p2pk_encode(0x1e, struct.pack("<III", channel, stream, op),
                             tick=random.randint(1, 2**31))


def _parse(buf):
    i, n, ev = 0, len(buf), []
    while i + 24 <= n:
        if buf[i:i + 4] == b"P2PK":
            plen = struct.unpack("<I", buf[i + 20:i + 24])[0]
            if i + 24 + plen > n:
                break
            op = struct.unpack("<I", buf[i + 12:i + 16])[0]
            ev.append(("P", op, buf[i + 24:i + 24 + plen]))
            i += 24 + plen
        elif buf[i:i + 4] == b"NARF":
            a = buf.find(b"P2PK", i + 4)
            b = buf.find(b"NARF", i + 4)
            cand = [x for x in (a, b) if x >= 0]
            if not cand:
                break
            nx = min(cand)
            ev.append(("N", 0, bytes(buf[i:nx])))
            i = nx
        else:
            a = buf.find(b"P2PK", i + 1)
            b = buf.find(b"NARF", i + 1)
            cand = [x for x in (a, b) if x >= 0]
            if not cand:
                break
            i = min(cand)
    return ev, i


def stream_once(eseeid, channel, stream_id, out):
    rv = ngw.get_rendezvous(eseeid)
    ip, port = rv["ipv4"], int(rv["tcpport"])
    apconv, amconv, sid = rv["apconv"], rv["amconv"], rv["sid"]
    cnt = 0x10000

    cs = ws_connect(ip, port, apconv)
    reg = (b"\x00\x00\x00\x00" + os.urandom(4) + eseeid.encode()
           + b"\x00" * 22 + b"\x01\x00\x00\x00\x01\x00\x00\x00")
    cs.sendall(proto.ws_encode(proto.arq_encode(0x2d, cnt, sid, reg))); cnt += 1
    fr, _ = proto.ws_decode(cs.recv(4096))
    mip = None
    for op, pl in fr:
        a = proto.arq_decode(pl)
        if a and a["type"] == 0x10:
            inn = a["inner"]
            for j in range(3, len(inn)):
                if inn[j] == 0xac and inn[j - 1] in range(230, 245):
                    b = inn[j - 3:j + 1]
                    mip = f"{b[3]}.{b[2]}.{b[1]}.{b[0]}"
                    break
    if not mip:
        raise RuntimeError("pas d'IP relais média dans l'ACK")
    log(f"media relay = {mip}")

    ms = ws_connect(mip, 19999, amconv)
    ms.settimeout(3)
    got25 = False
    buf = bytearray()
    for _ in range(10):
        ms.sendall(proto.ws_encode(proto.arq_encode(0x24, cnt, sid, b"", f5=0xffffffff))); cnt += 1
        t0 = time.time()
        while time.time() - t0 < 2:
            try:
                d = ms.recv(65536)
            except socket.timeout:
                break
            if not d:
                break
            buf += d
            frs, rem = proto.ws_decode(bytes(buf)); buf[:] = rem
            for op, pl in frs:
                a = proto.arq_decode(pl)
                if a and a["type"] == 0x25:
                    got25 = True
        if got25:
            break
    if not got25:
        raise RuntimeError("pas d'open-ACK 0x25 (caméra endormie ?)")
    log("open-ACK 0x25 OK")

    ms.sendall(proto.ws_encode(proto.arq_encode(0x14, 0, sid,
               struct.pack("<I", sid) + b"\x10\x00\x00\x00")))
    ms.sendall(proto.ws_encode(proto.arq_encode(0x2b, cnt, sid, _login_msg()))); cnt += 1
    log("login envoyé")
    time.sleep(0.6)
    ms.sendall(proto.ws_encode(proto.arq_encode(0x2b, cnt, sid,
               _open_stream_msg(channel, stream_id)))); cnt += 1
    log(f"open_stream ch{channel} stream{stream_id}")

    kp2p = bytearray()
    frames = 0
    codec_logged = False
    last = time.time()
    ms.settimeout(5)
    while True:
        try:
            d = ms.recv(65536)
        except socket.timeout:
            if time.time() - last > 15:
                log("silence > 15 s, reconnexion")
                break
            continue
        if not d:
            log("connexion fermée")
            break
        last = time.time()
        buf += d
        frs, rem = proto.ws_decode(bytes(buf)); buf[:] = rem
        for op, pl in frs:
            a = proto.arq_decode(pl)
            if a and a["type"] in (0x13, 0x2b):
                kp2p += a["inner"]
        ev, used = _parse(bytes(kp2p)); del kp2p[:used]
        for kind, op, body in ev:
            if kind == "N":
                r = proto.marf_extract(body)
                if r and r[1][:4] == b"\x00\x00\x00\x01":
                    if not codec_logged:
                        codec = detect_codec(r[1])
                        if codec:
                            log(f"codec={codec}")
                            codec_logged = True
                    out.write(r[1]); out.flush()
                    frames += 1
                    if frames % 100 == 0:
                        log(f"{frames} frames")
    cs.close(); ms.close()


def main():
    global HASH
    ap = argparse.ArgumentParser()
    ap.add_argument("eseeid", nargs="?", default=os.environ.get("ESEE_ESEEID", ""))
    ap.add_argument("--hash", default=os.environ.get("ESEE_HASH", ""),
                    help="hash de login admin (ou $ESEE_HASH)")
    ap.add_argument("--stream", type=int, default=1, help="0=HD, 1=sub 800x448")
    ap.add_argument("--channel", type=int, default=0)
    ap.add_argument("--wake", action="store_true", help="tenter wakeup.py si échec")
    args = ap.parse_args()
    if not args.eseeid or not args.hash:
        ap.error("eseeid et --hash sont requis (ou $ESEE_ESEEID / $ESEE_HASH)")
    HASH = args.hash
    out = sys.stdout.buffer
    while True:
        try:
            stream_once(args.eseeid, args.channel, args.stream, out)
        except Exception as e:
            log(f"session KO: {e}")
            if args.wake:
                try:
                    import wakeup
                    log("tentative de réveil (wakeup.py)...")
                    wakeup.wake(args.eseeid, verbose=False)
                except Exception as e2:
                    log(f"wake KO: {e2}")
        time.sleep(3)


if __name__ == "__main__":
    main()
