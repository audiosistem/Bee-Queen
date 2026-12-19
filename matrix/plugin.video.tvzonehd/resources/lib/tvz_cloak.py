# -*- coding: utf-8 -*-
"""Decoder used by the current TVZoneHD web player."""

import base64
import json

CLOAK_KEY = "7c9e4b2a8f10d635e4a9c712b8d503fa"


def _imul(a, b):
    return (a * b) & 0xFFFFFFFF


def _seed(key, nonce):
    h1, h2 = 0x811C9DC5, 0x9E3779B9
    for i, ch in enumerate(key):
        h1 = _imul(h1 ^ ord(ch), 0x01000193)
        h2 = _imul(h2 ^ (ord(ch) + i), 0x85EBCA6B)
    for i, byte in enumerate(nonce):
        h1 = _imul(h1 ^ byte, 0x01000193)
        h2 = _imul(h2 ^ (byte + i * 17), 0xC2B2AE35)
    if not (h1 | h2):
        h1 = 0x6C078965
    return [h1, h2]


def _next_word(state):
    state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
    x = state[0]
    x = _imul(x ^ (x >> 15), x | 1)
    x = (x ^ ((x + _imul(x ^ (x >> 7), x | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
    state[1] = (state[1] + 0x9E3779B9) & 0xFFFFFFFF
    y = state[1]
    return ((x ^ (x >> 14)) ^ _imul(y ^ (y >> 16), 0x85EBCA6B)) & 0xFFFFFFFF


def xor_range(data, key, nonce, domain, start=0, length=None):
    if length is None:
        length = len(data) - start
    state = _seed(key + ":" + domain, nonce)
    offset = 0
    while offset < length:
        word = _next_word(state)
        for byte_index in range(4):
            if offset >= length:
                break
            data[start + offset] ^= (word >> (byte_index * 8)) & 0xFF
            offset += 1


def _v2_payload(obj, domain):
    nonce = bytes.fromhex(obj["n"])
    data = bytearray(base64.b64decode(obj["d"]))
    xor_range(data, CLOAK_KEY, nonce, domain)
    return data


def unmask_url(obj):
    if isinstance(obj, dict) and isinstance(obj.get("url"), str) and obj["url"]:
        return obj["url"]
    if isinstance(obj, dict) and obj.get("v") == 2 and obj.get("n") and obj.get("d"):
        try:
            return _v2_payload(obj, "u").decode("utf-8")
        except Exception:
            return ""
    return ""


def unmask_playlist(raw):
    try:
        obj = json.loads(raw)
    except Exception:
        return raw
    if not isinstance(obj, dict) or obj.get("v") != 2 or not obj.get("n") or not obj.get("d"):
        return raw
    try:
        return _v2_payload(obj, "pl").decode("utf-8")
    except Exception:
        return raw


def unmask_segment(raw, url, micro_cache=""):
    """Decode current streaming segments, with the site's older fallback."""
    if not raw:
        return raw
    if micro_cache.endswith("-S"):
        path = url.split("//", 1)[-1].split("/", 1)
        path = "/" + path[1].split("?", 1)[0].split("#", 1)[0] if len(path) > 1 else ""
        if path:
            head = bytearray(raw[:4096])
            xor_range(head, CLOAK_KEY, path.encode("ascii", "ignore"), "sm")
            return bytes(head) + raw[len(head):]
        return raw

    if len(raw) <= 16:
        return raw
    nonce = raw[:12]
    state = _seed(CLOAK_KEY + ":seg", nonce)
    tag = _next_word(state).to_bytes(4, "little")
    if raw[12:16] != tag:
        return raw
    payload = bytearray(raw[16:])
    xor_range(payload, CLOAK_KEY, nonce, "sh", 0, min(len(payload), 4096))
    if len(payload) > 4136:
        state = _seed(CLOAK_KEY + ":sy", nonce)
        # Match the web player's PRNG advancement across skipped bytes.
        for pos in range(4136, len(payload), 188):
            payload[pos] ^= _next_word(state) & 0xFF
    return bytes(payload)
