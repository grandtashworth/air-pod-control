"""Searching, for whoever wants it: one request at a time.

BlueZ answers a request to search only when the radio is free, which takes many
seconds while it calls a device that is switched off. Until then it refuses to
stop. So this waits for each answer, and then does what is wanted by that time.
"""

import logging

from gi.repository import GLib

from .bluez import ADAPTER, error_name

log = logging.getLogger(__name__)

AGAIN_MS = 500


class Search:
    def __init__(self, bluez):
        self.bluez = bluez
        self._want = None  # the filter to search with, or None for no search
        self._have = None  # (adapter, filter) of the search that runs
        self._busy = False  # a request has not been answered yet
        self._failed = None

    def start(self, filters, failed=None):
        self._want, self._failed = filters, failed
        self._go()

    def stop(self):
        self._want = self._failed = None
        self._go()

    def _go(self):
        if self._busy:
            return
        if self._have and self._have[1] != self._want:
            self._busy = True
            self.bluez.call(self._have[0], ADAPTER, "StopDiscovery", None, self._stopped)
        elif self._want is not None and not self._have:
            path, _ = self.bluez.adapter()
            if not path:
                return
            self._busy = True
            asked = (path, self._want)
            self.bluez.call(path, ADAPTER, "SetDiscoveryFilter", GLib.Variant("(a{sv})", (self._want,)))
            self.bluez.call(path, ADAPTER, "StartDiscovery", None, lambda _reply, error: self._started(asked, error))

    def _started(self, asked, error):
        self._busy = False
        name = error_name(error)[0] if error else ""
        # No answer in time has no BlueZ name. It may still begin, so stop it later.
        if not name or "InProgress" in name or "NoReply" in name:
            self._have = asked
        elif self._want is asked[1]:
            failed, self._want, self._failed = self._failed, None, None
            if failed:
                failed()
        self._go()

    def _stopped(self, _reply, error):
        if error and "InProgress" in error_name(error)[0]:
            GLib.timeout_add(AGAIN_MS, self._again)
            return
        self._busy, self._have = False, None
        self._go()

    def _again(self):
        self._busy = False
        self._go()
        return False
