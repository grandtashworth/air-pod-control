"""The background service: watches Bluetooth, connects, and routes the sound.

It publishes one JSON document over D-Bus. The window in the notification area
only draws that document and calls the methods below.
"""

import json
import logging
import signal
import subprocess
import time

from gi.repository import Gio, GLib

from . import BUS_NAME, INTERFACE, OBJECT_PATH, __version__, aap, health, models
from .audio import Router
from .bluez import ADAPTER, DEVICE, Bluez, error_name
from .buffer import give_room
from .journey import Probe
from .link import Link
from .nearby import CaseWatch, Keys, undisturbed
from .players import Pauser
from .priority import raise_sound
from .rfkill import unblock

log = logging.getLogger(__name__)

XML = f"""<node><interface name="{INTERFACE}">
<method name="GetState"><arg type="s" direction="out"/></method>
<method name="PowerOn"/>
<method name="Scan"><arg type="b" name="on" direction="in"/></method>
<method name="Connect"><arg type="s" name="device" direction="in"/></method>
<method name="Disconnect"/>
<method name="Forget"><arg type="s" name="device" direction="in"/></method>
<method name="SetRouting"><arg type="b" name="on" direction="in"/></method>
<method name="SetNoiseMode"><arg type="s" name="mode" direction="in"/></method>
<method name="FreeAudio"/>
<method name="Measure"/>
<method name="SetMicrophone"><arg type="b" name="on" direction="in"/></method>
<method name="SetCodec"><arg type="s" name="codec" direction="in"/></method>
<method name="Reconnect"/>
<method name="SetPausing"><arg type="b" name="on" direction="in"/></method>
<method name="SetNoticing"><arg type="b" name="on" direction="in"/></method>
<signal name="StateChanged"><arg type="s"/></signal>
</interface></node>"""

SCAN_SECONDS = 180
SOUND_SECONDS = 15
ASK_AGAIN = (22, 10)  # half seconds left of those
JUDGE_SECONDS = 6  # the music channel can open a little after the telephone one
CLOSE_BY = -65  # dBm; a case further away is probably someone else's
# Shutting the empty case makes AirPods hang up on everybody. An iPhone calls
# straight back; so does this, but only this soon after connecting, since later
# on it is more likely that a phone has taken them.
FRESH_SECONDS = 90
CALL_BACK = (2, 3, 6)  # seconds before each try
BLUEALSA_UNITS = ("bluealsa-aplay", "bluealsa", "bluez-alsa-aplay", "bluez-alsa")


def explain(error):
    """A BlueZ failure as a code the window has words for."""
    name, message = error_name(error)
    text = (name + " " + message).lower()
    if "key-missing" in text:
        return "stale"
    if "authentication" in text or "rejected" in text:
        return "refused"
    if "profile-unavailable" in text or "protocol not available" in text:
        return "no-support"
    if any(w in text for w in ("timeout", "host is down", "timed out", "noreply", "attemptfailed", "doesnotexist", "unknownobject")):
        return "unreachable"
    return "failed"


class Daemon:
    def __init__(self, system_bus, session_bus):
        self.session = session_bus
        self.step = None  # pairing, linking or sound, while connecting
        self.target = None  # the device being connected
        self.attempt = 0  # goes up to abandon whatever is in flight
        self.connected = None  # path of the AirPods in use
        self.error = None
        self.scanning = False
        self.scan_owner = None
        self.scan_timer = 0
        self.routed = False
        self.battery = {}
        self.known = {}  # device -> the last level heard for each part
        self.quality = None
        self.blocked = False  # BlueALSA has the music channel
        self.mode = None
        self.codecs, self.codec = [], None
        self.health = None  # only while someone is looking
        self.probe = None
        self.mic = None  # what the window shows about it
        self.mic_tried = False  # once per connection; after that it is up to the person
        self.last = None
        self.places = {}  # left and right: ear, out or case
        self.since = 0.0  # when they connected
        self.parting = False  # we hung up, so do not call back
        self.calls = []  # waits left while calling back
        self.returns = []  # when that was needed, so it cannot go on for ever
        self.link = None
        self.said = None
        self.due = 0
        self.router = Router(self._sound_changed)
        self.pauser = Pauser(session_bus)
        self.pausing = self.router.wants("pausing")
        info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
        session_bus.register_object(OBJECT_PATH, info, self._method, None, None)
        session_bus.signal_subscribe(
            "org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", None, None, 0, self._owner_changed
        )
        self.bluez = Bluez(system_bus, self.changed)
        self.noticing = self.router.wants("noticing")
        self.keys = Keys(self.router.folder)
        self.case = CaseWatch(self.bluez, self.changed)
        self.bluez.on_advert = self.case.heard
        self.bluez.on_stream = self._streaming

    # -- what to show

    def changed(self):
        if not self.due:
            self.due = GLib.timeout_add(40, self._update)

    def _update(self):
        self.due = 0
        self._follow_connection()
        self.case.watch(self._keys_to_watch())
        state = json.dumps(self.state(), sort_keys=True)
        if state != self.said:
            self.said = state
            self.session.emit_signal(None, OBJECT_PATH, INTERFACE, "StateChanged", GLib.Variant("(s)", (state,)))
        return False

    def state(self):
        adapter, radio = self.bluez.adapter()
        devices = self.bluez.devices()
        paired = {p: d for p, d in devices.items() if d.get("Paired") and models.is_airpods(d)}
        found = self._found(devices)
        path = self.target or self.connected
        if not adapter:
            phase = "no-bluetooth"
        elif not radio.get("Powered"):
            phase = "off"
        elif self.step:
            phase = "connecting"
        elif self.scanning:
            phase, path = ("found", found) if found else ("setup", None)
        elif self.connected:
            phase = "connected"
        elif paired:
            phase, path = "ready", self._favourite(paired)
        else:
            phase = "setup"
        device = devices.get(path)
        live = phase == "connected"
        return {
            "version": __version__,
            "phase": phase,
            "step": self.step,
            "scanning": self.scanning,
            "nearby": self._nearby(devices) if self.scanning else None,
            "device": device
            and {
                "path": path,
                "name": device.get("Alias") or device.get("Name") or "AirPods",
                "model": models.model_name(device),
            },
            "paired": len(paired),
            "battery": self._battery(path) if live else {},
            "places": self.places if live else {},
            "modes": models.modes_for(device) if live and self.mode else [],
            "mode": self.mode if live else None,
            "routed": live and self.routed,
            "quality": self.quality if live else None,
            "blocked": live and self.blocked,
            "mic": self.mic if live else None,
            "codecs": self.codecs if live else [],
            "codec": self.codec if live else None,
            "health": self.health if live else None,
            "pausing": self.pausing,
            "noticing": self.noticing,
            "case_open": phase == "ready" and self.case.open,
            "error": self.error,
        }

    def _keys_to_watch(self):
        """The keys of the AirPods whose case to look out for, if any."""
        _, radio = self.bluez.adapter()
        devices = self.bluez.devices()
        if not self.noticing or not radio.get("Powered") or self.scanning or self.step or self.connected:
            return []
        if self.calls or not undisturbed(devices):
            return []
        keys = [self.keys.get(d.get("Address")) for p, d in sorted(devices.items()) if d.get("Paired")]
        return [k for k in keys if k]

    def _battery(self, path):
        if self.battery:
            return self.battery
        level = self.bluez.battery(path)
        return {} if level is None else {"both": {"level": level, "charging": False, "old": False}}

    def _favourite(self, paired):
        return self.last if self.last in paired else sorted(paired)[0]

    @staticmethod
    def _found(devices):
        """AirPods in pairing mode. RSSI means heard from in this scan; the icon
        means the audio side has answered, not only the Low Energy advert."""
        seen = [
            (d["RSSI"], p)
            for p, d in devices.items()
            if not d.get("Paired") and "RSSI" in d and d.get("Icon", "").startswith("audio-") and models.is_airpods(d)
        ]
        return max(seen)[1] if seen else None

    @staticmethod
    def _nearby(devices):
        adverts = [(d["RSSI"], models.parse_advert(d)) for d in devices.values() if d.get("RSSI", -999) >= CLOSE_BY]
        adverts = [(rssi, a) for rssi, a in adverts if a]
        return max(adverts, key=lambda a: a[0])[1]["model"] if adverts else None

    # -- looking for new AirPods

    def scan(self, on, owner=None):
        if on == self.scanning:
            self.scan_owner = owner if on else None
            return
        path, _ = self.bluez.adapter()
        if not path:
            return
        self.case.watch([])
        self.scanning = on
        self.scan_owner = owner if on else None
        if self.scan_timer:
            GLib.source_remove(self.scan_timer)
            self.scan_timer = 0
        if on:
            self.error = None
            quick = GLib.Variant("(a{sv})", ({"Transport": GLib.Variant("s", "auto")},))
            self.bluez.call(path, ADAPTER, "SetDiscoveryFilter", quick)
            self.bluez.call(path, ADAPTER, "StartDiscovery", None, self._scan_started)
            self.scan_timer = GLib.timeout_add_seconds(SCAN_SECONDS, self._scan_expired)
        else:
            self.bluez.call(path, ADAPTER, "StopDiscovery")
        self.changed()

    def _scan_started(self, _reply, error):
        if error and self.scanning and "InProgress" not in error_name(error)[0]:
            self.scan(False)
            self.error = "scan"
            self.changed()

    def _scan_expired(self):
        self.scan_timer = 0
        self.scan(False)
        return False

    def _owner_changed(self, _bus, _sender, _path, _iface, _signal, params):
        name, _old, new = params.unpack()
        if name == self.scan_owner and not new:
            self.scan(False)

    # -- connecting: pair, trust, connect, then wait for the sound output

    def connect(self, path):
        device = self.bluez.devices().get(path)
        if not device or self.step or not models.is_airpods(device):
            return
        self.attempt += 1
        attempt = self.attempt
        self.error, self.target = None, path
        paired = device.get("Paired")
        self.step = "linking" if paired else "pairing"
        # A radio that is still searching often misses the reply.
        pause = 600 if self.scanning or self.case.listening else 0
        self.case.watch([])
        self.scan(False)

        def begin():
            if attempt == self.attempt:
                self.parting = False
                self._link(attempt, path) if paired else self._pair(attempt, path)
            return False

        GLib.timeout_add(pause, begin)
        self.changed()

    def _pair(self, attempt, path):
        def paired(_reply, error):
            self.bluez.pairing = None
            if attempt != self.attempt:
                return
            if error and "AlreadyExists" not in error_name(error)[0]:
                self._fail(explain(error))
                return
            self.step = "linking"
            self.changed()
            self._link(attempt, path)

        self.bluez.pairing = path
        self.bluez.call(path, DEVICE, "Pair", None, paired, 60)

    def _link(self, attempt, path, tries=3):
        def linked(_reply, error):
            if attempt != self.attempt:
                return
            if error:
                name, message = error_name(error)
                if "AlreadyConnected" in name:
                    pass
                elif tries > 1 and ("InProgress" in name or "busy" in message):
                    GLib.timeout_add_seconds(2, again)
                    return
                else:
                    self._fail(explain(error))
                    return
            self._await_sound(attempt, path)

        def again():
            if attempt == self.attempt:
                self._link(attempt, path, tries - 1)
            return False

        # Trusted lets them reconnect by themselves when taken out of the case.
        self.bluez.set(path, DEVICE, "Trusted", GLib.Variant("b", True))
        self.bluez.call(path, DEVICE, "Connect", None, linked, 45)

    def _await_sound(self, attempt, path):
        self.step, self.target = "sound", path
        self.changed()
        address = self.bluez.devices().get(path, {}).get("Address", "")
        left = SOUND_SECONDS * 2

        def look():
            nonlocal left
            if attempt != self.attempt:
                return False
            if self.router.route_to(address):
                self.routed = True
                self._settle()
                return False
            left -= 1
            if left in ASK_AGAIN:
                # They can come back with everything but the music channel. Asking
                # for a connection once more opens what is missing.
                log.info("connected, but no sound output yet; asking again")
                self.bluez.call(path, DEVICE, "Connect", None, None, 45)
            if left % 6 == 0:
                self.router.use_good_sound(address)
            if left <= 0:
                self._no_sound(attempt)
                return False
            return True

        self.router.use_good_sound(address)
        if look():
            GLib.timeout_add(500, look)

    def _judge(self, path):
        """Say so if this is telephone quality, and whether BlueALSA is why."""
        device = self.bluez.devices().get(path)
        if not device or path != self.connected:
            return False
        self.quality = self.router.quality(device["Address"])
        found, self.codec = self.router.codecs(device["Address"])
        self.codecs = [c for c in ("sbc", "aac", "sbcxq") if c in found]
        if not self.mic_tried:
            self.mic_tried = True
            # Only where the mode changes by itself, or music would suffer all day.
            if self.router.wants("microphone") and self.quality != "telephone":
                self.router.mic_on(device["Address"])
        self._look_at_mic(device["Address"])
        if self.quality != "telephone":
            self.blocked = False
            self.changed()
            return False

        def answered(taken):
            if path == self.connected and self.quality == "telephone":
                self.blocked = taken
                self.changed()

        self._ask_bluealsa(answered)
        return False

    def _look_at_mic(self, address):
        if not self.router.mic(address) and self.mic and self.mic["on"] and self.quality != "music":
            return  # changing mode, or on their way out; _gone() needs to know it was on
        other = self.router.other_mic()
        self.mic = {
            "on": self.router.mic_is_on(address),
            "other": other and (other.get("description") or other["name"]),
            "app": self.router.listener(address),
        }

    def set_microphone(self, on):
        path = self.connected
        device = self.bluez.devices().get(path)
        if not device:
            return
        address, left = device["Address"], 10
        self.router.set_wants("microphone", on)
        if not on:
            self.router.mic_off()
            if self.quality == "call" and not self.router.listener(address):
                self.router.use_good_sound(address)
            self._judge(path)
            return
        if not self.router.mic(address):
            self.router.open_telephone(address)

        def use():
            nonlocal left
            left -= 1
            if path != self.connected:
                return False
            if self.router.mic_on(address):
                if self.routed:
                    self.router.route_to(address)
                self._judge(path)
                return False
            return left > 0

        if use():
            GLib.timeout_add(500, use)

    def _no_sound(self, attempt):
        def answered(taken):
            if attempt == self.attempt:
                self._fail("bluealsa" if taken else "no-sound")

        self._ask_bluealsa(answered)

    def _ask_bluealsa(self, then):
        def answered(bus, result):
            try:
                then(bus.call_finish(result).unpack()[0])
            except GLib.Error:
                then(False)

        self.bluez.bus.call(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
            GLib.Variant("(s)", ("org.bluealsa",)), None, 0, 2000, None, answered,
        )  # fmt: skip

    def _settle(self):
        self.last = self.target or self.connected
        self.calls = []
        raise_sound(self.bluez.bus)
        self._streaming(self.last, True)
        GLib.timeout_add_seconds(JUDGE_SECONDS, self._judge, self.last)
        self.step = self.target = None
        self.changed()

    def _streaming(self, path, flowing):
        """The sound server opens a new channel each time sound starts, and sets
        its size a moment after that."""
        if self.probe:
            self.probe.let_go()
        device = self.bluez.devices().get(path)
        if not flowing or not device or path not in (self.connected, self.target, self.last):
            return
        for wait in (150, 1000):
            GLib.timeout_add(wait, lambda: give_room(device["Address"]) and False)

    def _fail(self, code):
        if self.calls:
            path = self.target or self.last
            self.attempt += 1
            self.step = self.target = None
            self._call_back(path)
            self.changed()
            return
        log.warning("could not connect: %s", code)
        self.attempt += 1
        self.error = code
        self.step = self.target = None
        self.changed()

    # -- AirPods coming and going, whoever asked for it

    def _follow_connection(self):
        devices = self.bluez.devices()
        live = [p for p, d in devices.items() if d.get("Connected") and d.get("Paired") and models.is_airpods(d)]
        if self.connected and self.connected not in live:
            self._gone()
        if live and not self.connected:
            self._arrived(self.target if self.target in live else live[0])

    def _arrived(self, path):
        self.connected = path
        self.since = time.monotonic()
        self.parting = False
        self.battery, self.mode, self.places = {}, None, {}
        self.router.note_output()
        self.router.watch(True)
        self.link = Link(self.bluez.devices()[path]["Address"], self._message)
        if self.target != path:  # they connected by themselves
            self.scan(False)
            self.attempt += 1
            self.error = None
            self._await_sound(self.attempt, path)

    def _should_call_back(self):
        now = time.monotonic()
        self.returns = [t for t in self.returns if now - t < 180]
        put_away = set(self.places.values()) == {"case"}
        return not self.parting and not put_away and now - self.since < FRESH_SECONDS and len(self.returns) < 3

    def _call_back(self, path):
        attempt = self.attempt

        def call():
            if attempt == self.attempt and not self.connected and not self.scanning:
                self.connect(path)
            return False

        GLib.timeout_add_seconds(self.calls.pop(0), call)

    def _gone(self):
        path, back = self.connected, self._should_call_back()
        self.connected = self.quality = None
        self.pauser.forget()
        self.blocked = False
        self.battery, self.mode = {}, None
        self.codecs, self.codec, self.health = [], None, None
        if self.probe:
            self.probe.stop()
            self.probe = None
        self.router.watch(False)
        if self.link:
            self.link.close()
            self.link = None
        if self.routed:
            self.router.route_back()
        if self.mic and self.mic["on"]:
            self.router.mic_off()
        self.routed = self.mic_tried = False
        self.mic = None
        if back:
            log.info("they hung up just after connecting; calling back")
            self.returns.append(time.monotonic())
            self.attempt += 1
            self.step = self.target = None
            self.calls = list(CALL_BACK)
            self._call_back(path)
        elif self.step == "sound":
            self._fail("unreachable")

    def _message(self, kind, value):
        if kind == "battery":
            # The case speaks only through an AirPod that is in it, and an AirPod
            # only when it is awake. Keep the last word of the silent ones.
            known = self.known.setdefault(self.connected, {})
            known.update(value)
            nothing = {"level": None, "charging": False}
            self.battery = {
                part: {**value[part], "old": False} if part in value else {**known.get(part, nothing), "charging": False, "old": True}
                for part in ("left", "right", "case")
            }
        elif kind == "key":
            self.keys.put(self.bluez.devices()[self.connected]["Address"], value)
        elif kind == "places":
            if self.pausing and self.routed:
                self.pauser.moved(self.places, value)
            self.places = value
        else:
            self.mode = value
        self.changed()

    def _sound_changed(self):
        device = self.bluez.devices().get(self.connected)
        if device:
            self.router.watch(True)
            # No output at all means they are on their way out, not that someone
            # chose another one; _gone() still has to put the old one back.
            if self.router.sink(device["Address"]):
                self.routed = self.router.is_playing_to(device["Address"])
                if self.error in ("no-sound", "bluealsa") and not self.step:  # it came late
                    self.error = None
                    self.attempt += 1
                    self._await_sound(self.attempt, self.connected)
                    return
            if self.routed:
                self.router.gather(device["Address"])
            if self.mic_tried:  # judged once already, so keep it up to date
                self._judge(self.connected)
            self.changed()

    # -- requests

    def power_on(self):
        path, _ = self.bluez.adapter()
        if not path:
            return
        # BlueZ hears about a lifted block a moment later, and refuses until then.
        tries = 6 if unblock(path.rsplit("/", 1)[1]) else 1

        def turn(left):
            def done(_reply, error):
                if error and left > 1:
                    GLib.timeout_add(500, turn, left - 1)
                    return
                self.error = "power" if error else None
                self.changed()

            self.bluez.set(path, ADAPTER, "Powered", GLib.Variant("b", True), done)
            return False

        turn(tries)

    def disconnect(self):
        path = self.connected or self.target
        self.parting = True
        self.calls = []
        self.attempt += 1
        self.step = self.target = self.error = None
        if path:
            self.bluez.call(path, DEVICE, "Disconnect")
        self.changed()

    def forget(self, path):
        device = self.bluez.devices().get(path)
        if device and models.is_airpods(device):
            self.error, self.parting = None, True
            self.keys.drop(device["Address"])
            adapter = path.rsplit("/", 1)[0]
            self.bluez.call(adapter, ADAPTER, "RemoveDevice", GLib.Variant("(o)", (path,)))

    def set_routing(self, on):
        device = self.bluez.devices().get(self.connected)
        if not device:
            return
        if on and not self.router.route_to(device["Address"]):
            self.attempt += 1
            self.error = None
            self._await_sound(self.attempt, self.connected)
            return
        if not on:
            self.router.route_back()
        self._sound_changed()

    def set_mode(self, mode):
        if mode in aap.MODES.values() and self.link and self.link.send(aap.set_mode(mode)):
            self.mode = mode  # they confirm, or correct it, a moment later
            self.changed()

    def measure(self):
        """One reading. The window asks every few seconds while it shows them."""
        path = self.connected
        device = self.bluez.devices().get(path)
        if not device:
            return
        strength = health.signal(path.rsplit("/", 1)[0], device["Address"])
        self.probe = self.probe or Probe(device["Address"])
        self.probe.look(self.router.sink(device["Address"]))

        def counted(late):
            if path != self.connected or not self.probe:
                return
            self.probe.count_late(late)
            self.health = {"signal": strength, **self.probe.report()}
            self._judge(path)
            self.changed()

        health.count_late(counted)

    def set_codec(self, codec):
        path = self.connected
        device = self.bluez.devices().get(path)
        if not device or codec not in self.codecs:
            return
        routed, left = self.routed, 12
        self.router.set_codec(device["Address"], codec)

        def follow():  # the output is made anew, so take the sound back to it
            nonlocal left
            left -= 1
            if path != self.connected:
                return False
            if not routed or self.router.route_to(device["Address"]):
                self._judge(path)
                self._sound_changed()
                return False
            return left > 0

        GLib.timeout_add(500, follow)

    def set_pausing(self, on):
        self.pausing = on
        self.router.set_wants("pausing", on)
        self.pauser.forget()
        self.changed()

    def set_noticing(self, on):
        self.noticing = on
        self.router.set_wants("noticing", on)
        self.changed()

    def reconnect(self):
        path = self.connected
        if not path:
            return

        def again():
            self.connect(path)
            return False

        self.parting = True
        self.bluez.call(path, DEVICE, "Disconnect", None, lambda *_: GLib.timeout_add_seconds(2, again))

    def free_audio(self):
        """Turn BlueALSA off, with the desktop asking for a password."""
        units = [u for u in BLUEALSA_UNITS if subprocess.run(["systemctl", "-q", "is-active", u]).returncode == 0]
        path = self.connected
        if not units:
            return

        def done(process, result):
            if not process.wait_finish(result) or not process.get_successful():
                return
            self.error = None
            if path:
                # The AirPods have to reconnect to be offered to PipeWire.
                self.parting = True
                self.bluez.call(path, DEVICE, "Disconnect", None, lambda *_: GLib.timeout_add_seconds(2, again))

        def again():
            self.connect(path)
            return False

        try:
            process = Gio.Subprocess.new(["pkexec", "systemctl", "disable", "--now", *units], 0)
        except GLib.Error as e:
            log.warning("pkexec: %s", e.message)
            return
        process.wait_async(None, done)

    def _method(self, _bus, sender, _path, _iface, method, params, call):
        args = params.unpack()
        if method == "GetState":
            call.return_value(GLib.Variant("(s)", (json.dumps(self.state()),)))
            return
        call.return_value(None)
        if method == "Scan":
            self.scan(args[0], sender)
        else:
            {
                "PowerOn": self.power_on,
                "Connect": self.connect,
                "Disconnect": self.disconnect,
                "Forget": self.forget,
                "SetRouting": self.set_routing,
                "SetNoiseMode": self.set_mode,
                "FreeAudio": self.free_audio,
                "Measure": self.measure,
                "SetMicrophone": self.set_microphone,
                "SetCodec": self.set_codec,
                "Reconnect": self.reconnect,
                "SetPausing": self.set_pausing,
                "SetNoticing": self.set_noticing,
            }[method](*args)


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    loop = GLib.MainLoop()
    status = 0

    def taken(*_):
        nonlocal status
        log.error("already running, or no session bus")
        status = 1
        loop.quit()

    session = Gio.bus_get_sync(Gio.BusType.SESSION)
    daemon = Daemon(Gio.bus_get_sync(Gio.BusType.SYSTEM), session)
    Gio.bus_own_name_on_connection(session, BUS_NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, taken)
    for number in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    loop.run()
    if daemon.probe:
        daemon.probe.stop()
    daemon.case.watch([])
    daemon.scan(False)
    if daemon.link:
        daemon.link.close()
    daemon.router.watch(False)
    return status
