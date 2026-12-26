"""The messages AirPods exchange over Bluetooth once connected.

Written from the protocol notes published by the LibrePods project. They cover
battery levels and noise control; sound itself travels over ordinary A2DP.
"""

PSM = 0x1001

HANDSHAKE = bytes.fromhex("00000400010002000000000000000000")
FEATURES = bytes.fromhex("040004004d00ff00000000000000")
# AirPods Pro 3 leave battery levels out if any of these bits is clear.
NOTIFY = bytes.fromhex("040004000f00ffffffff")

ASK_KEYS = bytes.fromhex("0400040030000500")

READY = bytes.fromhex("01000400")  # how their answer to the handshake starts

_HEADER = bytes.fromhex("04000400")
_BATTERY = _HEADER + b"\x04\x00"
_CONTROL = _HEADER + b"\x09\x00"
_PLACES = _HEADER + b"\x06\x00"
_KEYS = _HEADER + b"\x31\x00"
_LISTENING_MODE = 0x0D
_IDENTITY = 0x01

_PARTS = {0x04: "left", 0x02: "right", 0x08: "case"}
_CHARGING, _DISCONNECTED = 0x01, 0x04

PLACES = {0x00: "ear", 0x01: "out", 0x02: "case"}
MODES = {0x01: "off", 0x02: "cancel", 0x03: "transparency", 0x04: "adaptive"}


def set_mode(mode):
    code = next(k for k, v in MODES.items() if v == mode)
    return _CONTROL + bytes([_LISTENING_MODE, code, 0, 0, 0])


def order(packet):
    """Which AirPod a battery message names first. Places come in that order,
    without saying whose they are."""
    if not packet.startswith(_BATTERY) or len(packet) < 7:
        return None
    parts = [_PARTS.get(packet[7 + i * 5]) for i in range(packet[6]) if 7 + i * 5 < len(packet)]
    sides = [p for p in parts if p in ("left", "right")]
    return sides if len(sides) == 2 else None


def _identity(packet):
    """The key their changing addresses are made with. Sent last byte first."""
    at = 7
    for _ in range(packet[6]):
        kind, size = packet[at], packet[at + 2]
        key = packet[at + 4 : at + 4 + size]
        if kind == _IDENTITY and len(key) == 16:
            return key[::-1]
        at += 4 + size
    return None


def parse(packet):
    """Return ("battery", {...}), ("mode", name), ("places", [one for each AirPod]),
    ("key", bytes), or None for anything else."""
    if packet.startswith(_KEYS) and len(packet) > 6:
        try:
            key = _identity(packet)
        except IndexError:
            key = None
        return ("key", key) if key else None
    if packet.startswith(_BATTERY) and len(packet) > 6:
        found = {}
        for i in range(packet[6]):
            entry = packet[7 + i * 5 : 12 + i * 5]
            if len(entry) < 5:
                break
            part, _, level, status, _ = entry
            if part in _PARTS and status != _DISCONNECTED and level <= 100:
                found[_PARTS[part]] = {"level": level, "charging": status == _CHARGING}
        return "battery", found
    if packet.startswith(_PLACES) and len(packet) >= 8:
        return "places", [PLACES.get(b) for b in packet[6:8]]
    if packet.startswith(_CONTROL) and len(packet) >= 8 and packet[6] == _LISTENING_MODE:
        mode = MODES.get(packet[7])
        return ("mode", mode) if mode else None
    return None
