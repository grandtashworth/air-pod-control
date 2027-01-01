"""The real daemon, a real sound server and a stand-in for bluetoothd.

Run it through tests/flow.sh, which makes a private bus and sound server.
"""

import json
import os
import random
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from gi.repository import Gio, GLib

from airpodcontrol import BUS_NAME, INTERFACE, OBJECT_PATH
from airpodcontrol.nearby import Keys
from tests.fake_bluez import ADAPTER, ADDRESS, HCI, MIC, PODS, SINK, FakeBluez

assert os.environ.get("AIR_POD_TEST_BUS"), "run tests/flow.sh"


def pactl(*args):
    return subprocess.check_output(["pactl", *args], text=True).strip()


class Flow(unittest.TestCase):
    def setUp(self):
        self.bluez = FakeBluez()
        # As if they had given it when they were connected before.
        key = bytes.fromhex("ec0234a357c8ad05341010a60a397d9b")
        Keys(Path.home() / ".local/state/air-pod-control").put(ADDRESS, key)
        self.daemon = subprocess.Popen([sys.executable, "-m", "airpodcontrol", "--daemon"])
        self.addCleanup(self.daemon.wait)
        self.addCleanup(self.daemon.terminate)
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.state = {}
        self.bus.signal_subscribe(
            None, INTERFACE, "StateChanged", None, None, 0, lambda *a: self.state.update(json.loads(a[5].unpack()[0]))
        )

    def until(self, what, condition, seconds=8):
        end = time.time() + seconds
        while not condition():
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)
            self.assertLess(time.time(), end, f"{what}: {self.state} {self.bluez.log[-5:]}")
        print("  ok", what, flush=True)

    def call(self, method, kind=None, *args, bus=None):
        values = GLib.Variant(kind, args) if kind else None
        (bus or self.bus).call(BUS_NAME, OBJECT_PATH, INTERFACE, method, values, None, 0, -1, None, None)

    def default(self):
        return pactl("get-default-sink")

    def player_is_on(self, name):
        index = next(s["index"] for s in json.loads(pactl("-f", "json", "list", "sinks")) if s["name"] == name)
        return [i["sink"] for i in json.loads(pactl("-f", "json", "list", "sink-inputs"))] == [index]

    def test_everything(self):
        phase = lambda p: lambda: self.state.get("phase") == p  # noqa: E731
        self.until("sees that Bluetooth is off", phase("off"))
        self.call("PowerOn")
        self.until("asks to set up AirPods", phase("setup"))

        # A window that goes away stops the search it started.
        address = os.environ["DBUS_SESSION_BUS_ADDRESS"]
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        window = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
        self.call("Scan", "(b)", True, bus=window)
        self.until("searches", lambda: self.state["scanning"] and "StartDiscovery" in self.bluez.log)
        window.close_sync(None)
        self.until("stops when the window is gone", lambda: "StopDiscovery" in self.bluez.log)

        self.call("Scan", "(b)", True)
        advert = {0x4C: bytes.fromhex("0719011420") + bytes(22)}
        self.bluez.add("/org/bluez/hci0/dev_CC", Address="CC:00:00:00:00:01", RSSI=-45, ManufacturerData=advert)
        self.until("notices a case nearby", lambda: self.state["nearby"] == "AirPods Pro 2")
        self.bluez.add("/org/bluez/hci0/dev_DD", Address="DD:00:00:00:00:01", RSSI=-30, Name="Beats Pill", Icon="audio-card")
        pods = {"Address": "AA:BB:CC:DD:EE:FF", "Name": "AirPods Pro", "Alias": "AirPods Pro", "Icon": "audio-headphones"}
        self.bluez.add(PODS, RSSI=-40, Modalias="bluetooth:v004Cp2014d0001", **pods)
        self.until("finds the AirPods, not the speaker", lambda: self.state["phase"] == "found" and self.state["device"]["path"] == PODS)

        self.bluez.fail["Pair"] = ("org.bluez.Error.AuthenticationFailed", "Authentication Failed")
        self.call("Connect", "(s)", PODS)
        self.until("explains a refusal", lambda: self.state["error"] == "refused")
        self.bluez.fail.clear()

        pactl("set-default-sink", "speakers")
        player = subprocess.Popen(["pacat", "--playback", "/dev/zero"])
        self.addCleanup(player.wait)
        self.addCleanup(player.terminate)
        self.until("a program is playing on the speakers", lambda: self.player_is_on("speakers"))
        self.call("Connect", "(s)", PODS)
        self.until("connects and routes", lambda: self.state["phase"] == "connected" and self.state["routed"])
        self.assertEqual(self.default(), SINK)
        self.until("the program moved over", lambda: self.player_is_on(SINK))
        self.assertEqual(self.bluez.agent_said, {"/org/bluez/hci0/dev_BB": "no", PODS: "yes"})
        self.assertTrue(self.bluez.objects[PODS]["org.bluez.Device1"]["Trusted"])

        self.call("SetRouting", "(b)", False)
        self.until("back to the speakers on request", lambda: not self.state["routed"] and self.player_is_on("speakers"))
        self.call("SetRouting", "(b)", True)
        self.until("and to the AirPods again", lambda: self.state["routed"] and self.player_is_on(SINK))
        pactl("set-default-sink", "other")
        self.until("notices another output being picked", lambda: not self.state["routed"])
        self.call("SetRouting", "(b)", True)
        self.until("takes it back", lambda: self.state["routed"])
        pactl("set-default-sink", "speakers")
        self.until("speakers picked by hand", lambda: not self.state["routed"])
        self.call("SetRouting", "(b)", True)
        self.until("AirPods again", lambda: self.state["routed"])

        # A player whose sound stops dead three times.
        noise = random.Random(1).randbytes(48000)
        web = subprocess.Popen(["pacat", "--playback", "--format=s16le", "--rate=48000", "--channels=1"], stdin=subprocess.PIPE)
        self.addCleanup(web.wait)
        self.addCleanup(web.terminate)
        feed = threading.Thread(target=lambda: [web.stdin.write(noise * 3 + bytes(9600)) for _ in range(6)] and web.stdin.close(), daemon=True)
        self.call("Measure")
        feed.start()
        asked = [time.time()]

        def sees_gaps():
            if time.time() - asked[0] > 1.5:
                asked[0] = time.time()
                self.call("Measure")
            health = self.state["health"]
            return health and health["playing"] and health["gaps"] >= 2

        self.until("finds gaps that were there before Bluetooth", sees_gaps, 15)
        self.assertEqual(self.state["health"]["full"] or 0, 0)

        mic = lambda: pactl("get-default-source")  # noqa: E731
        self.until("the microphone follows too", lambda: self.state["mic"] and self.state["mic"]["on"] and mic() == MIC, 12)
        call = subprocess.Popen(["parec", "--client-name=Meeting", "/dev/null"])
        self.addCleanup(call.wait)
        self.addCleanup(call.terminate)
        self.until("names the program that listens", lambda: self.state["mic"]["app"] == "Meeting")
        self.call("SetMicrophone", "(b)", False)
        self.until("back to the webcam on request", lambda: not self.state["mic"]["on"] and mic() == "webcam")
        self.call("SetMicrophone", "(b)", True)
        self.until("and to the AirPods again", lambda: self.state["mic"]["on"] and mic() == MIC)

        log = len(self.bluez.log)
        self.bluez.leave()
        self.until("they hang up when the case shuts", phase("ready"))
        self.until("and are called back", lambda: "Connect" in self.bluez.log[log:] and self.state["phase"] == "connected" and self.state["routed"])
        self.until("with the microphone", lambda: self.state["mic"] and self.state["mic"]["on"] and mic() == MIC, 12)
        self.call("Disconnect")
        self.until("AirPods put away", phase("ready"))
        self.until("the webcam is the microphone again", lambda: mic() == "webcam")
        self.until("sound returns to the speakers", lambda: self.default() == "speakers" and self.player_is_on("speakers"))
        self.bluez.arrive()
        self.until("they connect by themselves and sound follows", lambda: self.state["phase"] == "connected" and self.state["routed"] and self.player_is_on(SINK))
        self.call("Disconnect")
        self.until("put away again", phase("ready"))
        self.bluez.gives_sound = False
        self.bluez.arrive()
        self.until("they come back without the music channel", lambda: self.state["phase"] == "connecting" and self.state["step"] == "sound")
        self.bluez.gives_sound = True
        self.until("which is asked for", lambda: self.state["phase"] == "connected" and self.state["routed"] and self.player_is_on(SINK), 12)
        log = len(self.bluez.log)
        self.call("Disconnect")
        self.until("disconnects", phase("ready"))
        end = time.time() + 4
        while time.time() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)
        self.assertNotIn("Connect", self.bluez.log[log:])  # and is left alone
        self.assertEqual(self.default(), "speakers")

        self.until("listens for the case", lambda: "StartDiscovery" in self.bluez.log[log:])
        case = lambda lid: {0x4C: bytes.fromhex(f"07190127201588fa{lid}0000") + bytes(16)}  # noqa: E731
        self.bluez.add("/org/bluez/hci0/dev_EE", Address="70:81:94:0D:FB:AB", RSSI=-40, ManufacturerData=case("31"))
        ours = "/org/bluez/hci0/dev_FF"
        self.bluez.add(ours, Address="70:81:94:0D:FB:AA", RSSI=-60, ManufacturerData=case("39"))
        self.until("rests in between", lambda: self.bluez.log[-1] == "StopDiscovery")
        self.assertFalse(self.state["case_open"])  # a stranger's is open, ours is shut
        self.bluez.change(ours, ManufacturerData=case("31"))
        self.until("notices our case opening", lambda: self.state["case_open"])
        self.bluez.change(ours, ManufacturerData=case("39"))
        self.until("and closing", lambda: not self.state["case_open"])
        midi = "/org/bluez/hci0/dev_11"
        self.bluez.add(midi, Address="11:00:00:00:00:01", Name="MIDI keys", Connected=True)
        self.bluez.change(ours, ManufacturerData=case("31"))
        log, end = len(self.bluez.log), time.time() + 6
        while time.time() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)
        self.assertNotIn("StartDiscovery", self.bluez.log[log:])
        self.assertFalse(self.state["case_open"])
        self.bluez.change(midi, Connected=False)
        self.until("silent while a MIDI keyboard is connected, then listens again", lambda: "StartDiscovery" in self.bluez.log[log:])
        self.call("SetNoticing", "(b)", False)
        self.until("can be turned off", lambda: not self.state["noticing"] and self.bluez.log[-1] == "StopDiscovery")
        self.call("SetNoticing", "(b)", True)

        self.bluez.fail["Connect"] = ("org.bluez.Error.Failed", "br-connection-page-timeout")
        self.call("Connect", "(s)", PODS)
        self.until("explains AirPods out of reach", lambda: self.state["error"] == "unreachable")
        self.bluez.fail.clear()

        self.bluez.gives_sound = False
        self.bluez.own("org.bluealsa")
        self.call("Connect", "(s)", PODS)
        self.until("spots BlueALSA holding the sound", lambda: self.state["error"] == "bluealsa", 25)
        self.assertEqual(self.default(), "speakers")

        self.bluez.change(HCI, ADAPTER, Powered=False)
        self.until("Bluetooth switched off", phase("off"))
        self.assertIsNone(self.daemon.poll())


if __name__ == "__main__":
    unittest.main()
