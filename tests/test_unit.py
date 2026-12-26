"""python3 -m unittest tests.test_unit"""

import os
import socket
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gi.repository import GLib

from airpodcontrol import aap, models
from airpodcontrol.audio import Router
from airpodcontrol.link import Link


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
        self.spin(hear)
        self.assertEqual(sent, [aap.HANDSHAKE, aap.FEATURES, aap.NOTIFY])
        theirs.send(aap.set_mode("cancel"))
        self.spin(lambda: got)
        self.assertEqual(got, [("mode", "cancel")])
        theirs.close()
        self.spin(lambda: len(opened) == 2)  # tried again
        self.assertFalse(link.send(b"x"))
        link.close()


class Window(unittest.TestCase):
    def test_every_state_fits_and_every_button_acts(self):
        from PyQt6.QtWidgets import QApplication

        from airpodcontrol.panel import PROBLEMS, Panel
        from tests.shots import BASE, SHOTS

        self.app = QApplication.instance() or QApplication([])
        calls = []

        class Client:
            def call(self, *args):
                calls.append(args)

        panel = Panel(Client())
        states = [extra for extra, _ in SHOTS.values()]
        states += [{"phase": p, "error": e} for e in PROBLEMS for p in ("setup", "off", "ready", "connected")]
        for extra in states:
            panel.present({**BASE, **extra})
            panel.show()
            self.app.processEvents()
            shown = [w for w in panel.children() if w.isWidgetType() and w.isVisible() and w is not panel.cross]
            for a in shown:
                self.assertGreaterEqual(a.height(), a.minimumSizeHint().height(), extra)
                for b in shown:
                    self.assertFalse(a is not b and a.geometry().intersects(b.geometry()), extra)
            for button in (panel.main, panel.second, panel.link):
                if button.isVisible():
                    seen = lambda: (len(calls), panel.steps[1].text(), panel.title.text())  # noqa: E731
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
