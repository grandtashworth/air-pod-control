"""Sending the computer's sound to the AirPods, and back again afterwards.

Uses pactl, which speaks to PipeWire and PulseAudio alike.
"""

import json
import logging
import os
import re
import subprocess
from pathlib import Path

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)
OUR_TEST = "air-pod-control-test"  # the microphone test names itself this
_MIC = ("bluez_input", "bluez_source")


def _pactl(*args):
    env = dict(os.environ, LC_ALL="C")
    try:
        return subprocess.run(["pactl", *args], env=env, capture_output=True, text=True, timeout=4, check=True).stdout
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("pactl %s: %s", " ".join(args), getattr(e, "stderr", None) or e)
        return ""


def _list(kind):
    try:
        return json.loads(_pactl("-f", "json", "list", kind) or "[]")
    except ValueError:
        return []


def _bare(text):
    return re.sub(r"[^0-9a-z]", "", text.lower())


def _belongs(name, address, prefixes):
    # bluez_output.AA_BB_..1 on PipeWire, bluez_sink.AA_BB_...a2dp_sink on
    # PulseAudio, and newer versions keep the colons.
    return name.startswith(prefixes) and _bare(address) in _bare(name)


def _is_unplugged(sink):
    """A socket with nothing in it. Built-in speakers say "availability unknown"."""
    port = next((p for p in sink.get("ports") or [] if p.get("name") == sink.get("active_port")), {})
    return port.get("availability") == "not available"


def _can_be_heard(sink):
    return not sink["name"].startswith("bluez_") and not _is_unplugged(sink)


class Router:
    def __init__(self, on_change):
        self.on_change = on_change
        self.moved = {}  # {stream: output} by route_back()
        self.stuck = set()  # streams gather() has tried
        self._events = None
        self._pending = 0
        state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
        self.folder = Path(state) / "air-pod-control"

    def sink(self, address):
        names = [s["name"] for s in _list("sinks")]
        return next((n for n in names if _belongs(n, address, ("bluez_output", "bluez_sink"))), None)

    def is_playing_to(self, address):
        return _belongs(self._default(), address, ("bluez_output", "bluez_sink"))

    def quality(self, address):
        """"music"; "call" while the microphone holds the telephone profile;
        "telephone" if that is the only one there is; None if there is no card."""
        for card in _list("cards"):
            if _belongs(card["name"], address, ("bluez_card",)):
                if card.get("active_profile", "").startswith("a2dp"):
                    return "music"
                good = [p for n, p in card.get("profiles", {}).items() if n.startswith("a2dp") and p.get("available", True)]
                return "call" if good else "telephone"
        return None

    def codecs(self, address):
        """({codec: profile} for music, the codec in use or None)."""
        for card in _list("cards"):
            if not _belongs(card["name"], address, ("bluez_card",)):
                continue
            found, now = {}, None
            for name, profile in card.get("profiles", {}).items():
                m = re.search(r"codec ([^)]+)\)", profile.get("description", ""))
                if m and name.startswith("a2dp") and profile.get("available", True):
                    active = name == card.get("active_profile")
                    if active or _bare(m[1]) not in found:
                        found[_bare(m[1])] = name
                    if active:
                        now = _bare(m[1])
            return found, now
        return {}, None

    def set_codec(self, address, codec):
        profile = self.codecs(address)[0].get(codec)
        for card in _list("cards"):
            if profile and _belongs(card["name"], address, ("bluez_card",)):
                _pactl("set-card-profile", card["name"], profile)

    def use_good_sound(self, address):
        """Leave the telephone-quality profile, if that is where it started."""
        for card in _list("cards"):
            if not _belongs(card["name"], address, ("bluez_card",)):
                continue
            if card.get("active_profile", "").startswith("a2dp"):
                return
            profiles = {
                n: p.get("priority", 0)
                for n, p in card.get("profiles", {}).items()
                if n.startswith("a2dp") and p.get("available", True)
            }
            if profiles:
                _pactl("set-card-profile", card["name"], max(profiles, key=profiles.get))

    def note_output(self):
        """Remember what is in use before the AirPods, whose output may become the
        default by itself: PulseAudio brings back the last choice."""
        before = self._default()
        if any(s["name"] == before and _can_be_heard(s) for s in _list("sinks")):
            self._remember(before)

    def route_to(self, address):
        """Make the AirPods the output. False if they have none yet."""
        target = self.sink(address)
        if not target:
            return False
        before = self._default()
        if before != target:
            self.note_output()
            self._switch(before, target)
        self.gather(address)
        return True

    def route_back(self):
        """Return to the output used before the AirPods."""
        now = self._default()
        good = [s["name"] for s in _list("sinks") if _can_be_heard(s)]
        # Where nothing is remembered, the sound server has often chosen already.
        target = next((n for n in (self._recall(), now, *good) if n in good), None)
        if target:  # even if already there: the AirPods may still be the saved choice
            self.moved = self._switch(now, target)
        self.stuck = set()

    def gather(self, address):
        """Bring along sound that was left behind: on a socket with nothing plugged
        in, or where route_back() put it. What someone sent elsewhere stays."""
        sinks = {s["index"]: s for s in _list("sinks")}
        target = next((s for s in sinks.values() if _belongs(s["name"], address, ("bluez_output", "bluez_sink"))), None)
        if not target:
            return
        for stream in _list("sink-inputs"):
            index, sink = stream["index"], sinks.get(stream.get("sink"))
            if not sink or sink is target or index in self.stuck:
                continue
            if _is_unplugged(sink) or self.moved.get(index) == sink["name"]:
                _pactl("move-sink-input", str(index), target["name"])
                self.stuck.add(index)  # once is enough: some programs refuse
                log.info("brought along a program from %s", sink["name"])
        self.moved = {}

    def _switch(self, before, target):
        """Change the default. Returns {stream: output} for what had to be moved."""
        # Only sound that was following the old default moves. A program someone
        # sent to a particular output on purpose stays there.
        sinks = {s["name"]: s["index"] for s in _list("sinks")}
        following = {i["index"] for i in _list("sink-inputs") if i.get("sink") == sinks.get(before)}
        _pactl("set-default-sink", target)
        # PulseAudio ties a program to the output it is moved to, for good. So leave
        # alone what went along by itself.
        late = [i["index"] for i in _list("sink-inputs") if i["index"] in following and i.get("sink") != sinks.get(target)]
        for stream in late:
            _pactl("move-sink-input", str(stream), target)
        log.info("output: %s -> %s", before, target)
        return dict.fromkeys(late, target)

    def _default(self):
        return _pactl("get-default-sink").strip()

    def _remember(self, name, what="previous-output"):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / what).write_text(name)
        except OSError as e:
            log.warning("cannot save the %s: %s", what, e)

    def _recall(self, what="previous-output"):
        try:
            return (self.folder / what).read_text().strip()
        except OSError:
            return None

    # -- the microphone
    #
    # Bluetooth cannot carry music and a microphone at once. WirePlumber 0.5 shows
    # a stand-in for the microphone during music, and changes mode when a program
    # opens it. Making that the default input is all that is needed. Elsewhere the
    # card has to be put in telephone mode for as long as the microphone is wanted.

    def mic(self, address):
        names = [s["name"] for s in _list("sources")]
        return next((n for n in names if _belongs(n, address, _MIC)), None)

    def mic_is_on(self, address):
        return _belongs(self._default_mic(), address, _MIC)

    def mic_on(self, address):
        """Make it the default input. False if there is none to use yet."""
        target, before = self.mic(address), self._default_mic()
        if target and before != target:
            if not before.startswith("bluez_"):
                self._remember(before, "previous-input")
            _pactl("set-default-source", target)
            log.info("input: %s -> %s", before, target)
        return bool(target)

    def mic_off(self):
        other = self.other_mic()
        if other:
            _pactl("set-default-source", other["name"])
            log.info("input: back to %s", other["name"])

    def other_mic(self):
        """The input to go back to."""
        real = [s for s in _list("sources") if not s["name"].startswith("bluez_") and not s["name"].endswith(".monitor")]
        before = self._recall("previous-input")
        return next((s for s in real if s["name"] == before), real[0] if real else None)

    def open_telephone(self, address):
        for card in _list("cards"):
            if _belongs(card["name"], address, ("bluez_card",)):
                found = {n: p.get("priority", 0) for n, p in card["profiles"].items() if n.startswith(("headset", "handsfree"))}
                if found:
                    _pactl("set-card-profile", card["name"], max(found, key=found.get))

    def listener(self, address):
        """The name of a program using the microphone now, or None."""
        ours = {s["index"] for s in _list("sources") if _belongs(s["name"], address, _MIC)}
        for stream in _list("source-outputs"):
            name = stream.get("properties", {}).get("application.name")
            if stream.get("source") in ours and name and name != OUR_TEST and not stream.get("corked"):
                return name
        return None

    def wants(self, what):
        """A choice kept between sessions: "microphone", "pausing" or "noticing"."""
        return self._recall(what) != "off"

    def set_wants(self, what, on):
        self._remember("on" if on else "off", what)

    def _default_mic(self):
        return _pactl("get-default-source").strip()

    # -- noticing when someone picks another output

    def watch(self, on):
        if on and not self._events:
            try:
                self._events = Gio.Subprocess.new(["pactl", "subscribe"], Gio.SubprocessFlags.STDOUT_PIPE)
            except GLib.Error as e:
                log.warning("cannot follow sound changes: %s", e.message)
                return
            self._read(self._events, Gio.DataInputStream.new(self._events.get_stdout_pipe()))
        elif not on and self._events:
            events, self._events = self._events, None
            events.force_exit()

    def _read(self, process, stream):
        def line(_stream, result):
            try:
                text = stream.read_line_finish_utf8(result)[0]
            except GLib.Error:
                text = None
            if process is not self._events:
                return
            if text is None:  # the sound server restarted
                self._events = None
                GLib.timeout_add_seconds(2, self._rewatch)
                return
            if any(w in text for w in ("on server", "on sink #", "on card", "on source", "'new' on sink-input")) and not self._pending:
                self._pending = GLib.timeout_add(250, self._notify)
            self._read(process, stream)

        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, line)

    def _rewatch(self):
        self.on_change()
        return False

    def _notify(self):
        self._pending = 0
        self.on_change()
        return False
