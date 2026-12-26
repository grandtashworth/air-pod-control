"""The window's view of the daemon."""

import json
import logging

from gi.repository import Gio, GLib

from . import BUS_NAME, INTERFACE, OBJECT_PATH

log = logging.getLogger(__name__)
STARTING = {"phase": "starting", "error": None}


class Client:
    def __init__(self, on_state):
        self.on_state = on_state
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.bus.signal_subscribe(BUS_NAME, INTERFACE, "StateChanged", OBJECT_PATH, None, 0, self._changed)
        # AUTO_START has D-Bus launch the daemon, so there is nothing to enable.
        Gio.bus_watch_name_on_connection(
            self.bus, BUS_NAME, Gio.BusNameWatcherFlags.AUTO_START, lambda *_: self._ask(), lambda *_: self._lost()
        )

    def _ask(self):
        self.call("GetState", done=lambda reply: self.on_state(json.loads(reply[0])))

    def _lost(self):
        self.on_state(dict(STARTING))
        GLib.timeout_add_seconds(3, self._revive)

    def _revive(self):
        self._ask()
        return False

    def _changed(self, _bus, _sender, _path, _iface, _signal, params):
        self.on_state(json.loads(params.unpack()[0]))

    def call(self, method, *args, done=None):
        kinds = {bool: "b", str: "s"}
        values = GLib.Variant("(" + "".join(kinds[type(a)] for a in args) + ")", args) if args else None

        def finished(bus, result):
            try:
                reply = bus.call_finish(result).unpack()
            except GLib.Error as e:
                log.warning("%s: %s", method, e.message)
                return
            if done:
                done(reply)

        self.bus.call(BUS_NAME, OBJECT_PATH, INTERFACE, method, values, None, 0, 5000, None, finished)
