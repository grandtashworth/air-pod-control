"""The side channel to connected AirPods: battery and noise control."""

import errno
import logging
import os
import socket

from gi.repository import GLib

from . import aap

log = logging.getLogger(__name__)
_RETRIES = 5
_ASK_AGAIN = 3  # seconds
_ASKS = 6


def _open(address):
    s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
    s.setblocking(False)
    code = s.connect_ex((address, aap.PSM))
    if code not in (0, errno.EINPROGRESS, errno.EAGAIN):
        s.close()
        raise OSError(code, os.strerror(code))
    return s


class Link:
    """on_message(kind, value) gets what aap.parse returns. Loss is not fatal:
    sound does not depend on this, so it retries a few times and gives up."""

    def __init__(self, address, on_message, opener=_open):
        self.address = address
        self.on_message = on_message
        self._opener = opener
        self._socket = None
        self._sources = []
        self._tries = 0
        self._closed = False
        self._order = ["right", "left"]
        self._start()

    def _start(self):
        self._sources = []
        if self._closed:
            return False
        try:
            self._socket = self._opener(self.address)
        except OSError as e:
            self._lost(e)
            return False
        flags = GLib.IOCondition.OUT | GLib.IOCondition.ERR | GLib.IOCondition.HUP
        self._sources = [GLib.io_add_watch(self._socket.fileno(), GLib.PRIORITY_DEFAULT, flags, self._connected)]
        return False

    def _connected(self, _fd, _condition):
        self._sources = []
        code = self._socket.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if code:
            self._lost(OSError(code, os.strerror(code)))
            return False
        flags = GLib.IOCondition.IN | GLib.IOCondition.ERR | GLib.IOCondition.HUP
        self._sources = [
            GLib.io_add_watch(self._socket.fileno(), GLib.PRIORITY_DEFAULT, flags, self._readable),
            GLib.timeout_add_seconds(_ASK_AGAIN, self._ask_again),
        ]
        self._ready = self._told = False
        self._asks = 0
        self.send(aap.HANDSHAKE)
        return False

    def _ask(self):
        self.send(aap.FEATURES)
        self.send(aap.NOTIFY)

    def _ask_again(self):
        """Fresh from the case they can miss a request, so repeat it until the
        battery levels come, which they send at once when they have heard."""
        self._asks += 1
        if self._told or self._asks > _ASKS:
            self._sources = self._sources[:1]
            return False
        if not self._ready:
            self.send(aap.HANDSHAKE)
        self._ask()
        return True

    def _readable(self, _fd, _condition):
        try:
            packet = self._socket.recv(2048)
        except BlockingIOError:
            return True
        except OSError as e:
            packet, error = b"", e
        else:
            error = OSError("closed by the AirPods")
        if not packet:
            self._sources = self._sources[1:]
            self._lost(error)
            return False
        self._tries = 0
        if packet.startswith(aap.READY) and not self._ready:
            self._ready = True
            self._ask()  # they ignore anything sent before this
        message = aap.parse(packet)
        self._order = aap.order(packet) or self._order
        if message and message[0] == "places":
            message = "places", dict(zip(self._order, message[1]))
        if message:
            if message[0] == "battery" and not self._told:
                self._told = True
                self.send(aap.ASK_KEYS)
            self.on_message(*message)
        return True

    def send(self, packet):
        try:
            self._socket.send(packet)
            return True
        except (OSError, AttributeError) as e:
            log.info("send: %s", e)
            return False

    def _lost(self, error):
        log.info("side channel: %s", error)
        self._drop()
        self._tries += 1
        if not self._closed and self._tries <= _RETRIES:
            self._sources = [GLib.timeout_add_seconds(2 * self._tries, self._start)]

    def _drop(self):
        for source in self._sources:
            GLib.source_remove(source)
        self._sources = []
        if self._socket:
            self._socket.close()
            self._socket = None

    def close(self):
        self._closed = True
        self._drop()
