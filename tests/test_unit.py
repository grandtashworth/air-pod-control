"""python3 -m unittest tests.test_unit"""

import array
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gi.repository import Gio, GLib

from airpodcontrol import aap, health, models
from airpodcontrol.audio import Router
from airpodcontrol.battery import Watcher
from airpodcontrol.bluez import ADAPTER, DEVICE, Bluez
from airpodcontrol.buffer import _borrow as borrow
from airpodcontrol.buffer import find_music, give_room
from airpodcontrol.journey import Gaps, Probe, Recent
from airpodcontrol.link import Link
from airpodcontrol.nearby import CaseWatch, Keys, aes, made_with, undisturbed
from airpodcontrol.priority import waiting
from airpodcontrol.rfkill import unblock
from airpodcontrol.search import Search


class Protocol(unittest.TestCase):
    def test_battery(self):
        packet = bytes.fromhex("0400040004000302016402010401630101080111 0201".replace(" ", ""))
        self.assertEqual(aap.parse(packet), ("battery", {
            "right": {"level": 100, "charging": False},
            "left": {"level": 99, "charging": True},
            "case": {"level": 17, "charging": False},
        }))  # fmt: skip

    def test_airpods_pro_3_in_the_ears(self):
        packet = bytes.fromhex("04000400040003020161020104016202010801000401")
        self.assertEqual(aap.parse(packet), ("battery", {
            "right": {"level": 97, "charging": False},
            "left": {"level": 98, "charging": False},
        }))  # fmt: skip

    def test_a_missing_part_is_left_out(self):
        packet = bytes.fromhex("04000400040002 0201500201 0801000401".replace(" ", ""))
        self.assertEqual(aap.parse(packet), ("battery", {"right": {"level": 80, "charging": False}}))

    def test_short_or_strange_packets(self):
        whole = bytes.fromhex("04000400040003020164020104016301010801110201")
        for n in range(len(whole)):
            aap.parse(whole[:n])
        self.assertIsNone(aap.parse(b"\xff" * 40))
        self.assertIsNone(aap.parse(bytes.fromhex("040004000900280100 0000".replace(" ", ""))))

    def test_where_they_are(self):
        self.assertEqual(aap.parse(bytes.fromhex("0400040006000002")), ("places", ["ear", "case"]))
        self.assertIsNone(aap.parse(bytes.fromhex("040004000600")))

    def test_mode_round_trip(self):
        for mode in aap.MODES.values():
            self.assertEqual(aap.parse(aap.set_mode(mode)), ("mode", mode))


class Models(unittest.TestCase):
    def test_modalias_and_advert_agree(self):
        self.assertEqual(models.model_name({"Modalias": "bluetooth:v004Cp2014dB087"}), "AirPods Pro 2")
        self.assertEqual(models.model_name({"Modalias": "bluetooth:v004Cp2027d0001"}), "AirPods Pro 3")
        advert = bytes.fromhex("0719011420") + bytes(22)
        self.assertEqual(
            models.parse_advert({"ManufacturerData": {0x4C: advert}}), {"model": "AirPods Pro 2", "pairing": False}
        )

    def test_only_airpods(self):
        self.assertFalse(models.is_airpods({"Name": "Beats Pill", "Modalias": "bluetooth:v004Cp1120d0001"}))
        self.assertFalse(models.is_airpods({}))
        self.assertTrue(models.is_airpods({"Name": "Sam's airpods"}))
        self.assertTrue(models.is_airpods({"Name": "Renamed", "UUIDs": [models.SERVICE]}))

    def test_noise_control_choices(self):
        choices = lambda p: models.modes_for({"Modalias": f"bluetooth:v004Cp{p}d0001"})  # noqa: E731
        self.assertEqual(choices("2013"), [])  # AirPods 3
        self.assertNotIn("adaptive", choices("200E"))  # AirPods Pro
        self.assertIn("adaptive", choices("20FE"))  # not in the table yet
        self.assertTrue((models.BUTTON_CASES | models.TAP_CASES) <= set(models.MODELS.values()))

    def test_other_apple_adverts(self):
        for data in (b"", b"\x10\x05\x01", b"\x07\x19", bytes(30), bytes.fromhex("0719011120") + bytes(22)):
            self.assertIsNone(models.parse_advert({"ManufacturerData": {0x4C: data}}))


class Batteries(unittest.TestCase):
    def test_the_case_keeps_its_place(self):
        from airpodcontrol.daemon import Daemon

        d = Daemon.__new__(Daemon)
        d.connected, d.known, d.changed = "/pods", {}, lambda: None
        pod = {"level": 95, "charging": False}
        d._message("battery", {"left": pod, "right": pod})
        self.assertEqual(d.battery["case"], {"level": None, "charging": False, "old": True})
        d._message("battery", {"left": pod, "case": {"level": 64, "charging": True}})
        self.assertEqual(d.battery["case"], {"level": 64, "charging": True, "old": False})
        self.assertTrue(d.battery["right"]["old"])
        d._message("battery", {"left": pod, "right": pod})  # both in the ears again
        self.assertEqual(d.battery["case"], {"level": 64, "charging": False, "old": True})


class Places(unittest.TestCase):
    def test_which_is_which(self):
        # From a real AirPods Pro 3, right named first; the left was taken out.
        battery = bytes.fromhex("0400040004000302015f020104015f02010801000401")
        self.assertEqual(aap.order(battery), ["right", "left"])
        swapped = bytes.fromhex("04000400040003" "04015f0201" "02015f0401" "0801000401")  # fmt: skip
        self.assertEqual(aap.order(swapped), ["left", "right"])  # even with one asleep
        self.assertIsNone(aap.order(aap.NOTIFY))
        link, got = Link.__new__(Link), []
        link._order, link._ready, link._told, link._tries = ["right", "left"], True, False, 0
        link.on_message = lambda *m: got.append(m)
        for packet in (battery, "0400040006000001", swapped, "0400040006000001"):
            packet = packet if isinstance(packet, bytes) else bytes.fromhex(packet)
            link._socket = mock.Mock(recv=lambda _, p=packet: p)
            link._readable(None, None)
        self.assertEqual(got[1], ("places", {"right": "ear", "left": "out"}))
        self.assertEqual(got[3], ("places", {"left": "ear", "right": "out"}))

    def test_words(self):
        from airpodcontrol.panel import whereabouts

        self.assertIsNone(whereabouts({}))
        self.assertIsNone(whereabouts({"left": "ear", "right": "ear"}))
        self.assertEqual(whereabouts({"left": "out", "right": "ear"}), "Left is out")
        self.assertEqual(whereabouts({"left": "out", "right": "case"}), "Left is out, right is in the case")
        self.assertEqual(whereabouts({"left": "case", "right": "case"}), "Both are in the case")


class Following(unittest.TestCase):
    """Which output is chosen, and which programs come along. The sockets are those
    of a laptop on PulseAudio, where this went wrong: three for monitors, all empty."""

    PODS = "bluez_sink.AA_BB.a2dp_sink"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.router = Router(None)
        self.router.folder = Path(folder.name)
        self.sinks = {"hdmi": (0, "not available"), "speaker": (3, "availability unknown"), "desk": (4, None)}
        self.streams, self.default = {}, "speaker"
        for name, stand_in in (("_pactl", self.pactl), ("_list", self.list)):
            patch = mock.patch(f"airpodcontrol.audio.{name}", stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def list(self, kind):
        if kind == "sink-inputs":
            return [{"index": i, "sink": self.sinks[s][0]} for i, s in self.streams.items()]
        ports = lambda says: [{"name": "out", "availability": says}] if says else []  # noqa: E731
        return [{"name": n, "index": i, "ports": ports(says), "active_port": "out" if says else None} for n, (i, says) in self.sinks.items()]

    def pactl(self, what, *args):
        if what == "set-default-sink":
            self.default = args[0]
        elif what == "move-sink-input":
            self.streams[int(args[0])] = args[1]
        return self.default if what == "get-default-sink" else ""

    def arrive(self):
        """PulseAudio makes them the default before we get to it."""
        self.sinks[self.PODS] = (9, None)
        self.default = self.PODS
        self.assertTrue(self.router.route_to("AA:BB"))

    def leave(self):
        del self.sinks[self.PODS]
        self.default = "speaker"
        self.streams = {i: "speaker" if s == self.PODS else s for i, s in self.streams.items()}
        self.router.route_back()

    def test_a_program_on_an_empty_socket_comes_along(self):
        self.streams = {1: "hdmi", 2: "desk"}
        self.arrive()
        self.assertEqual(self.streams, {1: self.PODS, 2: "desk"})

    def test_so_does_one_started_later(self):
        self.arrive()
        self.streams = {1: "hdmi"}
        self.router.gather("AA:BB")
        self.assertEqual(self.streams, {1: self.PODS})

    def test_back_to_what_can_be_heard(self):
        self.arrive()
        self.leave()
        self.assertEqual(self.default, "speaker")

    def test_a_remembered_socket_that_is_empty_now(self):
        self.router._remember("hdmi")
        self.arrive()
        self.leave()
        self.assertEqual(self.default, "speaker")

    def test_back_to_the_one_in_use_before(self):
        self.default = "desk"
        self.router.note_output()
        self.arrive()
        self.leave()
        self.assertEqual(self.default, "desk")

    def test_coming_and_going(self):
        self.default = "desk"
        self.router.note_output()
        self.sinks["hall"] = (5, None)
        self.streams = {1: "desk", 2: "hall"}
        self.sinks[self.PODS] = (9, None)
        self.router.route_to("AA:BB")  # here the default had not changed yet
        for _ in range(3):
            self.assertEqual(self.streams, {1: self.PODS, 2: "hall"})
            self.leave()
            self.arrive()
        self.assertEqual(self.streams[1], self.PODS)

    def test_a_program_that_refuses_is_asked_once(self):
        self.arrive()
        self.streams = {1: "hdmi"}
        with mock.patch("airpodcontrol.audio._pactl", return_value="") as asked:
            self.router.gather("AA:BB")
            self.router.gather("AA:BB")
        self.assertEqual(asked.call_count, 1)

    def test_nothing_can_be_heard(self):
        self.sinks = {"hdmi": (0, "not available")}
        self.default = "hdmi"
        self.router.route_back()
        self.assertEqual(self.default, "hdmi")


class Searching(unittest.TestCase):
    """A radio that is busy calling somebody answers late."""

    CASE, PAIRING = {"Transport": "le"}, {"Transport": "auto"}

    def setUp(self):
        self.asked, self.answers = [], []
        self.search = Search(mock.Mock(adapter=lambda: ("/hci0", {}), call=self.call))

    def call(self, _path, _interface, method, _args=None, done=None):
        if done:
            self.asked.append(method)
            self.answers.append(done)

    def start(self, kind, failed=None):
        with mock.patch("airpodcontrol.search.GLib.Variant"):
            self.search.start(kind, failed)

    def answer(self, name=None):
        error = name and Gio.DBusError.new_for_dbus_error(f"org.bluez.Error.{name}", "")
        with mock.patch("airpodcontrol.search.GLib.Variant"):
            self.answers.pop(0)(None, error)

    def test_does_not_ask_to_stop_what_has_not_begun(self):
        self.start(self.CASE)
        for _ in range(20):
            self.search.stop()
            self.start(self.CASE)
        self.search.stop()
        self.assertEqual(self.asked, ["StartDiscovery"])
        self.answer()
        self.answer()
        self.assertEqual(self.asked, ["StartDiscovery", "StopDiscovery"])
        self.assertFalse(self.answers)

    def test_pairing_is_not_stopped_by_a_late_answer(self):
        self.start(self.CASE)
        self.search.stop()
        self.start(self.PAIRING)
        while self.answers:
            self.answer()
        self.assertEqual(self.asked, ["StartDiscovery", "StopDiscovery", "StartDiscovery"])
        self.assertEqual(self.search._have, ("/hci0", self.PAIRING))

    def test_never_leaves_the_radio_searching(self):
        self.start(self.CASE)
        self.answer()
        self.search.stop()
        with mock.patch("airpodcontrol.search.GLib.timeout_add") as later:
            self.answer("InProgress")
        later.call_args[0][1]()
        self.answer()
        self.assertEqual(self.asked, ["StartDiscovery", "StopDiscovery", "StopDiscovery"])
        self.assertIsNone(self.search._have)

    def test_says_so_when_it_cannot_search(self):
        failed = mock.Mock()
        self.start(self.PAIRING, failed)
        self.answer("NotReady")
        failed.assert_called_once()
        self.assertEqual(self.asked, ["StartDiscovery"])


class Block(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.classes, self.device = Path(folder.name), Path(folder.name) / "device"
        self.device.touch()
        self.radio = self.classes / "hci1" / "rfkill7"
        self.radio.mkdir(parents=True)
        (self.radio / "index").write_text("7\n")

    def lift(self, soft):
        (self.radio / "soft").write_text(soft)
        return unblock("hci1", self.classes, self.device)

    def test_lifts_this_one_only(self):
        self.assertTrue(self.lift("1\n"))
        self.assertEqual(self.device.read_bytes(), bytes([7, 0, 0, 0, 2, 2, 0, 0]))

    def test_leaves_an_open_one(self):
        self.assertFalse(self.lift("0\n"))
        self.assertEqual(self.device.read_bytes(), b"")

    def test_not_allowed(self):
        self.device = self.classes  # opening a folder fails as a refusal does
        self.assertFalse(self.lift("1\n"))


class TwoAdapters(unittest.TestCase):
    OLD, NEW = "/org/bluez/hci0", "/org/bluez/hci1"

    def setUp(self):
        self.bluez = Bluez.__new__(Bluez)
        pods = {"Modalias": "bluetooth:v004Cp2027d0000", "Paired": True, "Connected": False}
        self.bluez.objects = {
            self.OLD: {ADAPTER: {"Powered": True, "Version": 8}},
            self.OLD + "/dev_A": {DEVICE: dict(pods)},
            self.NEW: {ADAPTER: {"Powered": True, "Version": 10}},
            self.NEW + "/dev_A": {DEVICE: dict(pods)},
        }

    def uses(self, adapter):
        self.assertEqual(self.bluez.adapter()[0], adapter)
        self.assertEqual(list(self.bluez.devices()), [adapter + "/dev_A"])  # and nothing the other one knows

    def test_the_newer_where_both_are_paired(self):
        self.uses(self.NEW)

    def test_the_paired_one_before_the_newer(self):
        self.bluez.objects[self.NEW + "/dev_A"][DEVICE]["Paired"] = False
        self.uses(self.OLD)

    def test_never_leaves_a_connection(self):
        self.bluez.objects[self.OLD + "/dev_A"][DEVICE]["Connected"] = True
        self.uses(self.OLD)

    def test_the_other_one_when_the_first_is_off(self):
        self.bluez.objects[self.NEW][ADAPTER]["Powered"] = False
        self.uses(self.OLD)

    def test_neither_paired(self):
        for path in (self.OLD, self.NEW):
            self.bluez.objects[path + "/dev_A"][DEVICE]["Paired"] = False
        self.uses(self.NEW)

    def test_an_older_bluez_does_not_say_the_version(self):
        for path in (self.OLD, self.NEW):
            del self.bluez.objects[path][ADAPTER]["Version"]
        self.uses(self.OLD)

    def test_no_adapter(self):
        self.bluez.objects = {}
        self.assertEqual(self.bluez.adapter(), (None, {}))
        self.assertEqual(self.bluez.devices(), {})


class LowBattery(unittest.TestCase):
    def test_says_each_step_once(self):
        watcher = Watcher()

        def look(left, right=80, charging=False, case=None):
            part = lambda n: {"level": n, "charging": charging, "old": False}  # noqa: E731
            return watcher.look({"left": part(left), "right": part(right), "case": {"level": case, "charging": False, "old": True}})

        self.assertEqual(look(21), (None, None))
        self.assertEqual(look(20), ("low", "Left AirPod is at 20%"))
        self.assertEqual(look(19), ("low", None))
        self.assertEqual(look(21), (None, None))
        self.assertEqual(look(20), ("low", None))  # hovering is not news
        self.assertEqual(look(10), ("critical", "Left AirPod is at 10%"))
        self.assertEqual(look(9), ("critical", None))
        self.assertEqual(look(9, charging=True), (None, None))
        self.assertEqual(look(18, 18), ("low", "Both AirPods are at 18%"))
        self.assertEqual(look(9, 8), ("critical", "AirPods are at 8% and 9%"))
        self.assertEqual(look(80, case=5), (None, None))  # an old reading

    def test_the_case_and_other_makes(self):
        self.assertEqual(Watcher().look({"case": {"level": 7, "charging": False, "old": False}})[1], "The case is at 7%")
        self.assertEqual(Watcher().look({"both": {"level": 20, "charging": False}})[1], "AirPods are at 20%")
        self.assertEqual(Watcher().look({}), (None, None))


class TheCase(unittest.TestCase):
    # The example in the Bluetooth specification.
    KEY = bytes.fromhex("ec0234a357c8ad05341010a60a397d9b")
    OURS, THEIRS = "70:81:94:0D:FB:AA", "70:81:94:0D:FB:AB"

    @staticmethod
    def advert(status, lid, address=OURS, model="2720"):
        data = bytes.fromhex(f"071901{model}{status:02x}88fa{lid:02x}0000") + bytes(16)
        return {"Address": address, "RSSI": -60, "ManufacturerData": {models.APPLE: data}}

    def test_cipher(self):
        key, plain = bytes(range(16)), bytes.fromhex("00112233445566778899aabbccddeeff")
        self.assertEqual(aes(key, plain).hex(), "69c4e0d86a7b0430d8cdb78070b4c55a")  # FIPS 197
        self.assertTrue(made_with(self.KEY, self.OURS))
        self.assertFalse(made_with(self.KEY, self.THEIRS))
        self.assertFalse(made_with(self.KEY, "F0" + self.OURS[2:]))

    def test_lid(self):
        # Status and lid as a real AirPods Pro 3 case sent them.
        for status, lid, is_open in (
            (0x14, 0x38, False), (0x15, 0x31, True), (0x75, 0x31, True), (0x75, 0x39, False),
            (0x71, 0x32, False), (0x0B, 0x11, False), (0x53, 0x31, False),
        ):  # fmt: skip
            self.assertIs(models.lid_open(self.advert(status, lid)), is_open, (hex(status), hex(lid)))
        self.assertIsNone(models.lid_open(self.advert(0x14, 0x31, model="1a20")))  # not AirPods
        self.assertIsNone(models.lid_open({}))

    def test_only_our_own(self):
        watch = CaseWatch(mock.Mock(), mock.Mock())
        watch.heard(self.advert(0x15, 0x31))
        self.assertFalse(watch.open)  # not asked to
        watch.watch([self.KEY])
        watch.heard(self.advert(0x15, 0x31, self.THEIRS))
        self.assertFalse(watch.open)
        watch.heard(self.advert(0x15, 0x31))
        self.assertTrue(watch.open)
        watch.heard(self.advert(0x15, 0x39))
        self.assertFalse(watch.open)
        watch.heard(self.advert(0x15, 0x31))
        watch.watch([])
        self.assertFalse(watch.open or watch.listening)
        watch.search.stop.assert_called_once()

    def test_keeps_out_of_the_way(self):
        mouse, midi = {"Connected": True, "Icon": "input-mouse"}, {"Connected": True}
        self.assertTrue(undisturbed({}))
        self.assertTrue(undisturbed({"a": mouse, "b": {**midi, "Connected": False}}))
        self.assertFalse(undisturbed({"a": mouse, "b": midi}))
        self.assertFalse(undisturbed({"a": {"Connected": True, "Icon": "audio-headset"}}))

    def test_key_from_the_airpods(self):
        other = "04001000" + "11" * 16
        packet = bytes.fromhex("04000400310002" + "01001000" + self.KEY[::-1].hex() + other)
        self.assertEqual(aap.parse(packet), ("key", self.KEY))
        for cut in range(7, 26):
            self.assertIsNone(aap.parse(packet[:cut]))
        self.assertIsNone(aap.parse(bytes.fromhex("04000400310001" + other)))

    def test_key_is_kept_private(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "new"
            Keys(folder).put(self.OURS, self.KEY)
            self.assertEqual((folder / "keys.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual(Keys(folder).get(self.OURS), self.KEY)
            Keys(folder).drop(self.OURS)
            self.assertIsNone(Keys(folder).get(self.OURS))
            (folder / "keys.json").write_text("[1")
            self.assertIsNone(Keys(folder).get(self.OURS))


class Room(unittest.TestCase):
    @staticmethod
    def music(size, address="AA:BB:CC:DD:EE:FF", channel=25, family=socket.AF_BLUETOOTH):
        s = mock.MagicMock(family=family, type=socket.SOCK_SEQPACKET)
        s.__enter__.return_value = s
        s.getpeername.return_value = (address, channel)
        s.getsockopt.return_value = size
        return s

    def give(self, *found):
        find = lambda a: find_music(a, lambda: [(1, i) for i in range(len(found))], lambda _, i: found[i])  # noqa: E731
        return give_room("aa:bb:cc:dd:ee:ff", find)

    def test_only_the_music_of_these_airpods(self):
        other = self.music(8184, "11:22:33:44:55:66")
        control, plain, ours = self.music(8184, channel=23), self.music(8184, family=socket.AF_UNIX), self.music(8184)
        self.assertTrue(self.give(other, control, plain, ours))
        ours.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_SNDBUF, 16368)
        for s in (other, control, plain):
            s.setsockopt.assert_not_called()
            s.close.assert_called_once()
        self.assertFalse(self.give(other))

    def test_never_makes_it_smaller(self):
        ours = self.music(60000)
        self.assertTrue(self.give(ours))
        ours.setsockopt.assert_not_called()

    def test_where_it_is_not_allowed(self):
        self.assertFalse(give_room("AA", mock.Mock(side_effect=PermissionError)))

    def test_borrows_a_real_socket(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with ours, theirs:
            try:
                copy = borrow(os.getpid(), ours.fileno())
            except PermissionError:
                self.skipTest("containers do not allow this")
            with copy:
                ours.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 5000)
                self.assertEqual(copy.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF), 10000)


class TheJourney(unittest.TestCase):
    @staticmethod
    def gaps(*parts, piece=333):
        """Count gaps in (milliseconds, loudness) parts, fed in odd-sized pieces."""
        sound = array.array("h", (v * (-1) ** i for ms, v in parts for i in range(ms * 8))).tobytes()
        found = []
        ear = Gaps(lambda: found.append(1))
        for i in range(0, len(sound), piece):
            ear.feed(sound[i : i + piece])
        return len(found)

    def test_gaps(self):
        loud = (300, 5000)
        self.assertEqual(self.gaps(loud, (25, 0), loud, (150, 0), loud), 2)
        self.assertEqual(self.gaps((500, 0), loud, (500, 0)), 0)  # begins and ends
        self.assertEqual(self.gaps(loud, (3000, 0), loud), 0)  # paused
        self.assertEqual(self.gaps(loud, (5, 0), loud), 0)
        self.assertEqual(self.gaps(loud, (200, 20), (100, 0), loud), 0)  # faded out first

    def test_counts_only_the_last_minute(self):
        now = [0.0]
        recent = Recent(lambda: now[0])
        recent.add(3)
        now[0] = 50
        recent.add()
        self.assertEqual(recent.count(), 4)
        now[0] = 70
        self.assertEqual(recent.count(), 1)

    def test_radio_and_computer(self):
        probe = Probe("AA")
        for part in (0.1, 1, 1, 1, 0.4, 1, 0):
            probe.waiting(part)
        for total in (100, 100, 104, 2):  # starts again when the output is remade
            probe.count_late(total)
        self.assertEqual(probe.report(), {"playing": False, "gaps": 0, "late": 4, "full": 2, "queue": 1})

    def test_blames_the_right_one(self):
        from airpodcontrol.panel import stages, verdict

        good = {"signal": "strong", "late": 0, "gaps": 0, "full": 0, "queue": 0.1, "playing": True}
        for change, word, bad in (
            ({}, "suspect the AirPods", []),
            ({"gaps": 5}, "already has gaps", ["Player"]),
            ({"late": 9}, "too busy", ["Computer"]),
            ({"full": 3}, "being lost", ["Radio"]),
            ({"full": None, "queue": None}, "can’t be checked", []),
            ({"playing": False}, "Play something", []),
            ({"queue": 0.8}, "none was lost", []),
        ):
            state = {"quality": "music", "health": {**good, **change}}
            self.assertIn(word, verdict(state))
            self.assertEqual([n for n, how in stages(state) if how == "bad"], bad)


class Priority(unittest.TestCase):
    def test_finds_only_sound_threads_without_it(self):
        with tempfile.TemporaryDirectory() as root:
            for process, program, threads in (
                (10, "wireplumber", {10: "wireplumber", 11: "data-loop.0", 12: "gmain"}),
                (20, "pipewire", {20: "pipewire", 21: "data-loop.0"}),
                (30, "game", {31: "data-loop.0"}),
            ):
                for thread, name in threads.items():
                    task = Path(root, str(process), "task", str(thread))
                    task.mkdir(parents=True)
                    (task / "comm").write_text(name + "\n")
                Path(root, str(process), "comm").write_text(program + "\n")
            # 21 has it already, with the "not for children" flag set.
            policy = {11: os.SCHED_OTHER, 21: os.SCHED_RR | 0x40000000}
            self.assertEqual(waiting(Path(root), policy.__getitem__), [(10, 11)])


class CallingBack(unittest.TestCase):
    def test_only_when_it_makes_sense(self):
        from airpodcontrol.daemon import Daemon

        def would(places=("ear", "ear"), age=6, parting=False, returns=()):
            d, now = Daemon.__new__(Daemon), time.monotonic()
            d.places, d.since, d.parting, d.returns = dict(zip(("left", "right"), places)), now - age, parting, [now - r for r in returns]
            return d._should_call_back()

        self.assertTrue(would())
        self.assertTrue(would(places=("out", "case")))
        self.assertTrue(would(places=()))  # dropped before they could say
        self.assertFalse(would(places=("case", "case")))  # put away
        self.assertFalse(would(age=600))  # a phone may have them
        self.assertFalse(would(parting=True))  # asked to disconnect
        self.assertFalse(would(returns=(5, 20, 40)))  # it keeps happening


class Reporting(unittest.TestCase):
    def test_the_form_never_names_the_airpods(self):
        from airpodcontrol.tray import report_form

        device = {"path": "/org/bluez/hci0/dev_AA_BB", "name": "Sam’s AirPods", "model": "AirPods 4"}
        address = report_form({"device": device})
        self.assertIn("model=AirPods+4", address)
        self.assertNotIn("Sam", address)
        self.assertNotIn("AA_BB", address)
        self.assertNotIn("model", report_form({"device": None}))


class Quality(unittest.TestCase):
    def judge(self, active, *names):
        card = {"name": "bluez_card.AA_BB", "active_profile": active, "profiles": {n: {"available": True} for n in names}}
        with mock.patch("airpodcontrol.audio._list", return_value=[{"name": "alsa_card.x"}, card]):
            return Router(None).quality("AA:BB")

    def test_what_the_card_offers(self):
        self.assertEqual(self.judge("a2dp-sink-aac", "off", "a2dp-sink-aac", "headset-head-unit"), "music")
        self.assertEqual(self.judge("headset-head-unit", "off", "a2dp-sink", "headset-head-unit"), "call")
        # What PipeWire really showed with BlueALSA holding the music channel.
        self.assertEqual(self.judge("headset-head-unit", "off", "headset-head-unit-cvsd", "headset-head-unit"), "telephone")


    def test_codecs(self):
        text = "High Fidelity Playback (A2DP Sink, codec {})"
        profiles = {
            "off": {"description": "Off"},
            "a2dp-sink-sbc": {"description": text.format("SBC")},
            "a2dp-sink-sbc_xq": {"description": text.format("SBC-XQ")},
            "a2dp-sink": {"description": text.format("AAC")},
            "headset-head-unit": {"description": "Headset Head Unit (HSP/HFP, codec mSBC)"},
        }
        card = {"name": "bluez_card.AA_BB", "active_profile": "a2dp-sink", "profiles": profiles}
        with mock.patch("airpodcontrol.audio._list", return_value=[card]):
            found, now = Router(None).codecs("AA:BB")
        self.assertEqual(found, {"sbc": "a2dp-sink-sbc", "sbcxq": "a2dp-sink-sbc_xq", "aac": "a2dp-sink"})
        self.assertEqual(now, "aac")

    def test_late_sound(self):
        head = "S   ID  QUANT   RATE    WAIT    BUSY   W/Q   B/Q  ERR FORMAT           NAME\n"
        row = "R  161   1024  48000 112.4us  54.1us  0.01  0.00    {}    S16LE 1 16000 bluez_output.AA_BB.1\n"
        self.assertEqual(health.late(head + row.format(0) + head + row.format(7)), 7)
        self.assertIsNone(health.late(head))
        self.assertIsNone(health.late(""))

    def test_signal_without_an_adapter(self):
        self.assertIsNone(health.signal("/org/bluez/hci99", "AA:BB:CC:DD:EE:FF"))
        self.assertEqual([health.grade(r) for r in (0, -8, -20)], ["strong", "fair", "weak"])


class SideChannel(unittest.TestCase):
    def spin(self, until, seconds=3):
        end = GLib.get_monotonic_time() + seconds * 1000000
        while not until() and GLib.get_monotonic_time() < end:
            GLib.MainContext.default().iteration(False)
        self.assertTrue(until())

    def test_handshake_then_messages_then_loss(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        ours.setblocking(False)
        theirs.setblocking(False)
        sent, got, opened = [], [], []

        def hear():
            try:
                sent.append(theirs.recv(100))
            except BlockingIOError:
                pass
            return len(sent) == 3

        def opener(address):
            opened.append(address)
            if len(opened) > 1:
                raise OSError("gone")
            return ours

        link = Link("AA", lambda *m: got.append(m), opener)
        self.spin(lambda: hear() or sent)
        self.assertEqual(sent, [aap.HANDSHAKE])
        theirs.send(aap.READY + bytes(14))
        self.spin(hear)
        self.assertEqual(sent, [aap.HANDSHAKE, aap.FEATURES, aap.NOTIFY])
        theirs.send(aap.set_mode("cancel"))
        self.spin(lambda: got)
        self.assertEqual(got, [("mode", "cancel")])
        theirs.close()
        self.spin(lambda: len(opened) == 2)  # tried again
        self.assertFalse(link.send(b"x"))
        link.close()


    def test_airpods_that_miss_the_first_request(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        ours.setblocking(False)
        theirs.setblocking(False)
        battery = bytes.fromhex("04000400040003020161020104016202010801000401")
        asked, got = [], []

        def pods():
            try:
                packet = theirs.recv(100)
            except BlockingIOError:
                return bool(got)
            if packet == aap.HANDSHAKE:
                theirs.send(aap.READY + bytes(14))
            elif packet == aap.NOTIFY:
                asked.append(packet)
                if len(asked) == 2:  # the first one fell on deaf ears
                    theirs.send(battery)
            return bool(got)

        with mock.patch("airpodcontrol.link._ASK_AGAIN", 1):
            link = Link("AA", lambda *m: got.append(m), lambda _: ours)
            self.spin(pods)
        self.assertEqual(got[0][0], "battery")
        link.close()


class Window(unittest.TestCase):
    def test_every_state_fits_and_every_button_acts(self):
        from PyQt6.QtWidgets import QApplication

        from airpodcontrol.panel import PROBLEMS, Panel
        from tests.shots import BASE, SHOTS, turn_to

        self.app = QApplication.instance() or QApplication([])
        calls = []

        class Client:
            def call(self, *args):
                calls.append(args)

        panel = Panel(Client())
        states = [extra for extra, _ in SHOTS.values()]
        states += [{"phase": p, "error": e} for e in PROBLEMS for p in ("setup", "off", "ready", "connected")]
        for extra in states:
            turn_to(panel, extra)
            panel.present({**BASE, **extra})
            panel.show()
            self.app.processEvents()
            shown = [w for w in panel.children() if w.isWidgetType() and w.isVisible() and w not in (panel.cross, panel.bars, panel.capsule)]
            for a in shown:
                self.assertGreaterEqual(a.height(), a.minimumSizeHint().height(), extra)
                for b in shown:
                    self.assertFalse(a is not b and a.geometry().intersects(b.geometry()), extra)
            for button in (panel.main, panel.second, panel.link):
                if button.isVisible():
                    seen = lambda: (len(calls), panel.steps[1].text(), panel.title.text(), panel.second.text())  # noqa: E731
                    before = seen()
                    button.click()
                    self.assertNotEqual(seen(), before, extra)
        panel.hide()

    def test_the_instructions_fit_the_case(self):
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QApplication

        from airpodcontrol.panel import Panel
        from tests.shots import BASE, Quiet

        self.app = QApplication.instance() or QApplication([])
        QSettings("air-pod-control", "window").clear()
        setup = {**BASE, "phase": "setup", "scanning": True, "device": None, "paired": 0}
        panel = Panel(Quiet())
        panel.present(setup)
        self.assertIn("Double-tap", panel.steps[1].text())
        panel.link.click()
        self.assertIn("button", panel.steps[1].text())
        self.assertTrue(Panel(Quiet()).has_button)  # remembered
        panel.present({**setup, "nearby": "AirPods 4"})
        self.assertIn("Double-tap", panel.steps[1].text())
        panel.present({**setup, "nearby": "AirPods Pro 2"})
        self.assertIn("button", panel.steps[1].text())


if __name__ == "__main__":
    unittest.main()
