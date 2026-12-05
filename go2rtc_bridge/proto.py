"""Codecs bas niveau du protocole local EseeCloud/JUAN (kp2p over WebSocket relay).

Trois couches, toutes en clair (vérifiées contre une capture réelle) :
  1. WebSocket (trames binaires, client NON masqué comme le fait l'app).
  2. ARQ "abbccdde" : magic + 7×u32 LE [type, flag(=1), counter, sid, f4, f5, innerlen] + inner.
  3. kp2p : flux d'octets = messages P2PK (hdr 24o) + trames média NARF/MARF.

Réf : reverse_notes/SPEC_ngw_relay.md, SPEC_kp2p.md + capture live_awake.pcap.
"""
from __future__ import annotations

import struct

# --- magics ---
ARQ_MAGIC = b"\xab\xbc\xcd\xde"
P2PK_MAGIC = 0x4B503250          # "P2PK" en u32 LE
NARF_MAGIC = b"NARF"
MARF_MAGIC = b"MARF"

# --- types de trame ARQ ---
ARQ_REGISTER = 0x2D   # register canal contrôle (payload 80o : eseeid + nonce)
ARQ_OPEN     = 0x24   # ouverture canal média
ARQ_SETUP    = 0x14   # setup/flux (petit payload binaire)
ARQ_DATA_C2S = 0x2B   # données montantes (porte le flux kp2p)
ARQ_DATA_S2C = 0x13   # données descendantes (réponses + vidéo)

# --- opcodes P2PK (dans le flux kp2p) ---
OP_LOGIN      = 0x8C  # -> réponse 0x8D
OP_JSON       = 0x50  # requête JSON {"IPCam":...} -> réponse 0x51
OP_STREAM_PTZ = 0x14  # contrôle flux / PTZ        -> 0x15
OP_SDCARD     = 0x28  # carte SD / playback        -> 0x29
OP_AUDIO      = 0x3C  # intercom audio 2 voies
OP_STREAMINFO = 0x1E  # ouverture flux             -> 0x1F


# ======================= couche WebSocket =======================

def ws_encode(payload: bytes, opcode: int = 0x2) -> bytes:
    """Trame WebSocket binaire NON masquée (comme le client JUAN)."""
    hdr = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        hdr += bytes([n])
    elif n < 65536:
        hdr += bytes([126]) + struct.pack(">H", n)
    else:
        hdr += bytes([127]) + struct.pack(">Q", n)
    return hdr + payload


def ws_decode(buf: bytes):
    """Décode autant de trames WS complètes que possible depuis `buf`.
    Renvoie (frames[list[(opcode, payload)]], reste_non_consommé)."""
    frames = []
    i = 0
    n = len(buf)
    while i + 2 <= n:
        b0, b1 = buf[i], buf[i + 1]
        op = b0 & 0x0F
        masked = b1 & 0x80
        ln = b1 & 0x7F
        j = i + 2
        if ln == 126:
            if j + 2 > n:
                break
            ln = struct.unpack(">H", buf[j:j + 2])[0]; j += 2
        elif ln == 127:
            if j + 8 > n:
                break
            ln = struct.unpack(">Q", buf[j:j + 8])[0]; j += 8
        mask = b""
        if masked:
            if j + 4 > n:
                break
            mask = buf[j:j + 4]; j += 4
        if j + ln > n:
            break
        pl = bytearray(buf[j:j + ln])
        if masked:
            for k in range(ln):
                pl[k] ^= mask[k & 3]
        frames.append((op, bytes(pl)))
        i = j + ln
    return frames, buf[i:]


# ======================= couche ARQ =======================

def arq_encode(ftype: int, counter: int, sid: int, inner: bytes = b"",
               flag: int = 0x01000000, f4: int = 0, f5: int = 0) -> bytes:
    """Encode une trame ARQ `abbccdde` + 7×u32 LE + inner."""
    return ARQ_MAGIC + struct.pack("<7I", ftype, flag, counter, sid,
                                   f4, f5, len(inner)) + inner


def arq_decode(pl: bytes):
    """Décode une trame ARQ. Renvoie dict ou None si pas le bon magic."""
    if pl[:4] != ARQ_MAGIC or len(pl) < 32:
        return None
    ftype, flag, counter, sid, f4, f5, ilen = struct.unpack("<7I", pl[4:32])
    return {"type": ftype, "flag": flag, "counter": counter, "sid": sid,
            "f4": f4, "f5": f5, "ilen": ilen, "inner": pl[32:]}


# ======================= couche kp2p (P2PK) =======================

def p2pk_encode(opcode: int, payload: bytes, tick: int = 0) -> bytes:
    """Encode un message P2PK : magic, version=1, tick, opcode, reserved=0, len."""
    return struct.pack("<IIIIII", P2PK_MAGIC, 1, tick & 0xFFFFFFFF,
                       opcode, 0, len(payload)) + payload


def kp2p_iter(stream: bytes):
    """Parcourt un flux kp2p réassemblé : rend ('P2PK', opcode, tick, body)
    ou ('NARF', seq, None, frame). Resynchronise sur le prochain magic au besoin."""
    i = 0
    n = len(stream)
    while i + 8 <= n:
        if stream[i:i + 4] == b"P2PK":
            ver, tick, op, res, plen = struct.unpack("<IIIII", stream[i + 4:i + 24])
            body = stream[i + 24:i + 24 + plen]
            yield ("P2PK", op, tick, body)
            i += 24 + plen
        elif stream[i:i + 4] == NARF_MAGIC:
            nxt = _next_magic(stream, i + 4)
            yield ("NARF", stream[i + 4] if i + 4 < n else 0, None, stream[i:nxt])
            i = nxt
        else:
            nxt = _next_magic(stream, i + 1)
            if nxt == n and stream[nxt - 1:nxt] != b"":
                # plus de magic : on s'arrête
                if stream.find(b"P2PK", i) < 0 and stream.find(NARF_MAGIC, i) < 0:
                    break
            i = nxt


def _next_magic(stream: bytes, start: int) -> int:
    a = stream.find(b"P2PK", start)
    b = stream.find(NARF_MAGIC, start)
    cands = [x for x in (a, b) if x >= 0]
    return min(cands) if cands else len(stream)


def marf_extract(narf_frame: bytes):
    """Depuis une trame NARF, renvoie (dict_infos, payload_video_annexB) ou None.
    Le MARF contient un tag codec ASCII ('H265'/'H264') et la charge NAL commence
    par le start-code Annex-B 00 00 00 01."""
    mi = narf_frame.find(MARF_MAGIC)
    if mi < 0:
        return None
    hdr = narf_frame[mi:mi + 64]
    codec = "H265" if b"H265" in hdr else ("H264" if b"H264" in hdr else "?")
    payload = narf_frame[mi + 64:]
    # la charge utile commence au premier start-code Annex-B
    sc = payload.find(b"\x00\x00\x00\x01")
    if sc > 0:
        payload = payload[sc:]
    return {"codec": codec}, payload
