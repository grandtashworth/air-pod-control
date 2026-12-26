"""Pausing whatever is playing when an AirPod comes out, and carrying on when it
goes back. Any player with media controls on the desktop will do (MPRIS)."""

import logging

from gi.repository import GLib

log = logging.getLogger(__name__)

_PREFIX = "org.mpris.MediaPlayer2."
_PATH = "/org/mpris/MediaPlayer2"
_PLAYER = "org.mpris.MediaPlayer2.Player"
_IGNORE = ("playerctld",)  # repeats another player, which would be paused twice


def worn(places):
    return sum(place == "ear" for place in places.values())


class Pauser:
    def __init__(self, bus):
        self.bus = bus
        self.paused = []  # players we stopped, and so may start again
        self.worn_then = 0  # how many were worn when we did
        self.turn = 0  # goes up at every change, to drop answers that come late

    def moved(self, before, after):
        """The AirPods went from one set of places to another."""
        if len(before) < 2 or len(after) < 2 or worn(before) == worn(after):
            return
        if worn(after) < worn(before):
            self.turn += 1
            if not self.paused:
                self.worn_then = worn(before)
                self._pause_all(self.turn)
        elif self.paused and worn(after) >= self.worn_then:
            self.turn += 1
            players, self.paused = self.paused, []
            for name in players:
                # Someone may have pressed play, or stop, in the meantime.
                self._status(name, lambda status, name=name: status == "Paused" and self._tell(name, "Play"))

    def forget(self):
        """They are gone. What is paused stays paused."""
        self.turn += 1
        self.paused = []

    def _pause_all(self, turn):
        def listed(names):
            for name in names[0] if names else []:
                if name.startswith(_PREFIX) and not name[len(_PREFIX) :].startswith(_IGNORE):
                    self._status(name, lambda status, name=name: pause(name, status))

        def pause(name, status):
            if status == "Playing" and turn == self.turn:
                self.paused.append(name)
                self._tell(name, "Pause")

        self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, listed)

    def _status(self, name, then):
        args = GLib.Variant("(ss)", (_PLAYER, "PlaybackStatus"))
        self._call(name, _PATH, "org.freedesktop.DBus.Properties", "Get", args, lambda reply: then(reply and reply[0]))

    def _tell(self, name, what):
        log.info("%s %s", what.lower(), name[len(_PREFIX) :].split(".")[0])
        self._call(name, _PATH, _PLAYER, what, None, lambda _: None)

    def _call(self, name, path, interface, method, args, then):
        def finished(bus, result):
            try:
                reply = bus.call_finish(result).unpack()
            except GLib.Error as e:
                log.debug("%s: %s", name, e.message)
                reply = None
            then(reply)

        self.bus.call(name, path, interface, method, args, None, 0, 2000, None, finished)
