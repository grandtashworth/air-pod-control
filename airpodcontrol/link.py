"""The side channel to connected AirPods: battery and noise control."""

import errno
import logging
import os
import socket

from gi.repository import GLib

from . import aap

log = logging.getLogger(__name__)
_RETRIES = 5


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
            # They ignore anything sent before the handshake has sunk in.
            GLib.timeout_add(400, self._subscribe),
        ]
        self.send(aap.HANDSHAKE)
        return False

    def _subscribe(self):
        self._sources = self._sources[:1]
        self.send(aap.FEATURES)
        self.send(aap.NOTIFY)
        return False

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
        message = aap.parse(packet)
        if message:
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
