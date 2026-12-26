"""Noticing that your own AirPods case has been opened.

AirPods change their Low Energy address all the time, so a neighbour's look like
yours. Once connected they give out the key those addresses are made with. It is
kept in a file only its owner can read, and is never shown, logged or sent.
"""

import json
import logging
import os
import time

from gi.repository import GLib

from . import models
from .bluez import ADAPTER, error_name

log = logging.getLogger(__name__)

# Listen in short turns: a case is noticed within about six seconds, and the
# radio is left alone for most of the time.
LISTEN_MS, REST_MS = 1600, 4000
FORGET_SECONDS = 15  # an open case that has gone quiet
WEAKEST = -88  # dBm, measured from a case across the desk with its lid closing
# Listening adds a few milliseconds to everything else on Bluetooth. A mouse does
# not mind; music, a MIDI keyboard or a game controller might.
PATIENT = {"input-keyboard", "input-mouse", "input-tablet"}


def _sbox():
    def times(a, b):
        out = 0
        while b:
            out ^= a if b & 1 else 0
            a, b = (a << 1) ^ (0x11B if a & 0x80 else 0), b >> 1
        return out

    box = []
    for x in range(256):
        inverse = next((y for y in range(256) if times(x, y) == 1), 0)
        turned = inverse
        for shift in range(1, 5):
            turned ^= ((inverse << shift) | (inverse >> (8 - shift))) & 0xFF
        box.append(turned ^ 0x63)
    return box


_S = []


def aes(key, block):
    """One block of AES-128. The Python library has none, and this is all that
    is needed: a few blocks a minute, to compare three bytes."""
    if not _S:
        _S.extend(_sbox())
    twice = lambda a: ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF  # noqa: E731
    words, step = [list(key[i : i + 4]) for i in range(0, 16, 4)], 1
    for i in range(4, 44):
        word = list(words[-1])
        if i % 4 == 0:
            word = [_S[b] for b in word[1:] + word[:1]]
            word[0] ^= step
            step = twice(step)
        words.append([a ^ b for a, b in zip(word, words[i - 4])])
    keys = [sum(words[i : i + 4], []) for i in range(0, 44, 4)]
    state = [a ^ b for a, b in zip(block, keys[0])]
    for turn in range(1, 11):
        state = [_S[state[(i + 4 * (i % 4)) % 16]] for i in range(16)]
        if turn < 10:
            mixed = []
            for c in range(0, 16, 4):
                col = state[c : c + 4]
                every = col[0] ^ col[1] ^ col[2] ^ col[3]
                mixed += [col[i] ^ every ^ twice(col[i] ^ col[(i + 1) % 4]) for i in range(4)]
            state = mixed
        state = [a ^ b for a, b in zip(state, keys[turn])]
    return bytes(state)


def made_with(key, address):
    """Whether this changing address was made with that key."""
    raw = bytes.fromhex(address.replace(":", ""))
    return raw[0] >> 6 == 1 and aes(key, bytes(13) + raw[:3])[-3:] == raw[3:]


class Keys:
    def __init__(self, folder):
        self._path = folder / "keys.json"
        try:
            self._keys = {a: bytes.fromhex(k) for a, k in json.loads(self._path.read_text()).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            self._keys = {}

    def get(self, address):
        return self._keys.get(address)

    def put(self, address, key):
        if self._keys.get(address) == key:
            return
        self._keys[address] = key
        self._save()

    def drop(self, address):
        if self._keys.pop(address, None):
            self._save()

    def _save(self):
        fresh = self._path.with_suffix(".new")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fresh.unlink(missing_ok=True)
            with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                json.dump({a: k.hex() for a, k in self._keys.items()}, f)
            fresh.replace(self._path)
        except OSError as e:
            log.warning("cannot save the key: %s", e.strerror)


def undisturbed(devices):
    """Whether listening now would be in nobody's way."""
    return all(d.get("Icon") in PATIENT for d in devices.values() if d.get("Connected"))


class CaseWatch:
    def __init__(self, bluez, on_change):
        self.bluez = bluez
        self.on_change = on_change
        self.open = False
        self.listening = False
        self._keys = []  # empty while there is no reason, or no leave, to listen
        self._mine = {}  # address -> whether it is ours
        self._heard = 0.0
        self._timer = 0
        self._turn = 0

    def watch(self, keys):
        """Listen for the case these keys belong to; none means stop."""
        if keys == self._keys:
            return
        self._keys, self._mine = keys, {}
        if keys:
            if not self._timer:
                self._listen()
            return
        self._turn += 1
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._hush()
        self._say(False)

    def heard(self, device):
        address = device.get("Address", "")
        lid = models.lid_open(device) if self._keys and "RSSI" in device else None
        if lid is None:
            return
        if address not in self._mine:
            if len(self._mine) > 500:
                self._mine.clear()
            self._mine[address] = any(made_with(k, address) for k in self._keys)
        if self._mine[address]:
            self._heard = time.monotonic()
            self._say(lid)

    def _say(self, is_open):
        if is_open != self.open:
            self.open = is_open
            self.on_change()

    def _listen(self):
        if self.open and time.monotonic() - self._heard > FORGET_SECONDS:
            self._say(False)
        path, _ = self.bluez.adapter()
        if path:
            quiet = {"Transport": GLib.Variant("s", "le"), "RSSI": GLib.Variant("n", WEAKEST)}
            self.bluez.call(path, ADAPTER, "SetDiscoveryFilter", GLib.Variant("(a{sv})", (quiet,)))
            self.bluez.call(path, ADAPTER, "StartDiscovery")
            self.listening = True
        self._timer = GLib.timeout_add(LISTEN_MS, self._rest)
        return False

    def _rest(self):
        self._hush()
        self._timer = GLib.timeout_add(REST_MS, self._listen)
        return False

    def _hush(self):
        path, _ = self.bluez.adapter()
        if self.listening and path:
            self._stop(path, self._turn)
        self.listening = False

    def _stop(self, path, turn):
        def stopped(_reply, error):
            # Too soon after the start. Never leave the radio searching.
            if error and "InProgress" in error_name(error)[0]:
                GLib.timeout_add(500, again)

        def again():
            if turn == self._turn and not self.listening:
                self._stop(path, turn)
            return False

        self.bluez.call(path, ADAPTER, "StopDiscovery", None, stopped)
