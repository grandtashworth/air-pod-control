"""Routing on a real PulseAudio. Run it through tests/pulse.sh."""

import json
import os
import subprocess
import time
import unittest
from unittest import mock

from airpodcontrol.audio import Router, _pactl

assert os.environ.get("AIR_POD_TEST_PULSE"), "run tests/pulse.sh"
PODS = "bluez_sink.AA_BB.a2dp_sink"


class Pulse(unittest.TestCase):
    def setUp(self):
        # Sockets with nothing plugged in cannot be made without a sound card.
        patch = mock.patch("airpodcontrol.audio._is_unplugged", lambda sink: sink["name"] == "dead")
        patch.start()
        self.addCleanup(patch.stop)
        self.router = Router(None)

    def play(self, name, *where):
        player = subprocess.Popen(["pacat", "--playback", f"--client-name={name}", *where, "/dev/zero"])
        self.addCleanup(player.wait)
        self.addCleanup(player.terminate)
        end = time.time() + 5
        while name not in self.streams() and time.time() < end:
            time.sleep(0.05)
        self.assertIn(name, self.streams())

    def streams(self):
        sinks = {s["index"]: s["name"] for s in json.loads(_pactl("-f", "json", "list", "sinks"))}
        found = json.loads(_pactl("-f", "json", "list", "sink-inputs") or "[]")
        return {s["properties"]["application.name"]: sinks.get(s["sink"]) for s in found}

    def default(self):
        return _pactl("get-default-sink").strip()

    def test_coming_and_going(self):
        _pactl("set-default-sink", "speakers")
        self.play("browser")
        self.play("studio", "--device=desk")
        for turn in range(4):
            with self.subTest(turn=turn):
                self.router.note_output()
                module = _pactl("load-module", "module-null-sink", f"sink_name={PODS}").strip()
                self.assertTrue(self.router.route_to("AA:BB"))
                self.assertEqual(self.default(), PODS)
                self.assertEqual(self.streams(), {"browser": PODS, "studio": "desk"})
                if turn == 1:  # as 0.1.16 left it
                    _pactl("move-sink-input", self.index("browser"), "dead")
                    self.router.gather("AA:BB")
                    self.assertEqual(self.streams()["browser"], PODS)
                _pactl("unload-module", module)
                self.router.route_back()
                self.assertEqual(self.default(), "speakers")
                self.assertEqual(self.streams(), {"browser": "speakers", "studio": "desk"})

    def index(self, name):
        found = json.loads(_pactl("-f", "json", "list", "sink-inputs"))
        return str(next(s["index"] for s in found if s["properties"]["application.name"] == name))
