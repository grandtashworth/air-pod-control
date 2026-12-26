"""Pausing real MPRIS players on a private bus. Run through tests/flow.sh."""

import os
import time
import unittest

from gi.repository import Gio, GLib

from airpodcontrol.players import Pauser

assert os.environ.get("AIR_POD_TEST_BUS"), "run tests/flow.sh"

XML = """<node><interface name="org.mpris.MediaPlayer2.Player"><method name="Pause"/><method name="Play"/>
<property name="PlaybackStatus" type="s" access="read"/></interface></node>"""
BOTH, ONE, NONE = ({"left": a, "right": b} for a, b in (("ear", "ear"), ("out", "ear"), ("out", "case")))


class Player:
    def __init__(self, name, status):
        self.status, self.told = status, []
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        self.bus = Gio.DBusConnection.new_for_address_sync(os.environ["DBUS_SESSION_BUS_ADDRESS"], flags, None, None)
        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        self.bus.register_object("/org/mpris/MediaPlayer2", info, self.called, lambda *_: GLib.Variant("s", self.status), None)
        args = GLib.Variant("(su)", ("org.mpris.MediaPlayer2." + name, 4))
        self.bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "RequestName", args, None, 0, -1, None)

    def called(self, _bus, _sender, _path, _iface, method, _params, call):
        self.told.append(method)
        self.status = {"Pause": "Paused", "Play": "Playing"}[method]
        call.return_value(None)


class Pausing(unittest.TestCase):
    def setUp(self):
        self.music = Player("music.instance1", "Playing")
        self.film = Player("film", "Paused")
        self.copy = Player("playerctld", "Playing")
        self.pauser = Pauser(Gio.bus_get_sync(Gio.BusType.SESSION))
        for player in (self.music, self.film, self.copy):
            self.addCleanup(player.bus.close_sync, None)

    def move(self, before, after):
        self.pauser.moved(before, after)
        end = time.time() + 0.4
        while time.time() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.002)

    def test_out_and_back(self):
        self.move({}, BOTH)  # just connected
        self.assertEqual(self.music.told, [])
        self.move(BOTH, ONE)
        self.assertEqual(self.music.status, "Paused")
        self.move(ONE, NONE)
        self.move(NONE, ONE)  # one back is not enough
        self.assertEqual(self.music.status, "Paused")
        self.move(ONE, BOTH)
        self.assertEqual(self.music.told, ["Pause", "Play"])
        self.assertEqual(self.film.told, [])  # was not playing, so not ours
        self.assertEqual(self.copy.told, [])

    def test_with_one_worn_all_along(self):
        self.move(ONE, NONE)
        self.move(NONE, ONE)
        self.assertEqual(self.music.told, ["Pause", "Play"])

    def test_a_change_of_mind(self):
        self.move(BOTH, ONE)
        self.music.status = "Stopped"  # someone stopped it by hand
        self.move(ONE, BOTH)
        self.assertEqual(self.music.told, ["Pause"])

    def test_put_away(self):
        self.move(BOTH, ONE)
        self.pauser.forget()
        self.move(ONE, BOTH)
        self.assertEqual(self.music.told, ["Pause"])


if __name__ == "__main__":
    unittest.main()
