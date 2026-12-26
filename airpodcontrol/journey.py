"""Where on its way to the AirPods is sound being lost?

It is checked at each step this computer can see: as it arrives from the player,
as PipeWire handles it (health.py), and as it waits for the radio. AirPods do not
report what they receive, so they can only be suspected once the rest is cleared.

Runs only while the connection page is open. The sound is looked at in memory for
sudden silences, and never stored or sent.
"""

import array
import fcntl
import logging
import socket
import struct
import termios
import time

from gi.repository import Gio, GLib

from .buffer import find_music

log = logging.getLogger(__name__)

RATE = 8000
SPAN = 60  # seconds that count as "now"
_LOUD = 150  # out of 32767: sound was going on just before
_SHORTEST, _LONGEST = RATE // 50, RATE * 2  # 20 ms; a longer silence is a pause
_BEFORE = RATE // 50
_SAMPLE_MS = 10
_HOLD_SECONDS = 2  # a borrowed socket keeps the channel open, so give it back
_IDLE_SECONDS = 7


class Recent:
    """How many times something happened in the last minute."""

    def __init__(self, clock=time.monotonic):
        self._clock, self._times = clock, []

    def add(self, count=1):
        self._times += [self._clock()] * min(count, 1000)

    def count(self):
        now = self._clock()
        self._times = [t for t in self._times if now - t < SPAN]
        return len(self._times)


class Gaps:
    """Finds sound that stops dead and carries on. Music fades and rooms hum, so
    exact silence right after loud sound means that some of it never came."""

    def __init__(self, on_gap):
        self.on_gap = on_gap
        self.playing = False
        self._left = b""
        self._silent = 0
        self._loud = 0  # above 0 for a moment after something loud

    def feed(self, data):
        data = self._left + data
        self._left = data[len(data) // 2 * 2 :]
        samples = array.array("h", data[: len(data) // 2 * 2])
        self.playing = any(samples)
        for x in samples:
            if x == 0:
                self._silent += 1
                continue
            if self._silent:
                if _SHORTEST <= self._silent <= _LONGEST and self._loud > 0:
                    self.on_gap()
                self._silent = 0
            self._loud = _BEFORE if abs(x) > _LOUD else self._loud - 1


class Probe:
    def __init__(self, address):
        self.address = address
        self.gaps, self.full, self.late = Recent(), Recent(), Recent()
        self._ear = Gaps(self.gaps.add)
        self._process = self._stop_reading = None
        self._music = None
        self._sees_radio = True
        self._was_full = False
        self._queue = self._worst = 0.0
        self._late_before = None
        self._timer = 0
        self._borrowed = self._touched = 0.0

    def look(self, sink):
        """Keep going for a few more seconds. Called while someone is looking."""
        self._touched = time.monotonic()
        self._queue, self._worst = self._worst, 0.0
        if sink and not self._process:
            self._listen(sink)
        self._borrow()
        if not self._timer:
            self._timer = GLib.timeout_add(_SAMPLE_MS, self._sample)

    def count_late(self, total):
        if total is not None and self._late_before is not None and total > self._late_before:
            self.late.add(total - self._late_before)
        self._late_before = total

    def report(self):
        playing = bool(self._process) and self._ear.playing
        return {
            "playing": playing,
            "gaps": self.gaps.count(),
            "late": self.late.count(),
            "full": self.full.count() if self._sees_radio else None,
            "queue": round(max(self._queue, self._worst), 1) if self._sees_radio else None,
        }

    # -- as it arrives

    def _listen(self, sink):
        args = ["parec", "--client-name=air-pod-control-check", "-d", sink + ".monitor", "--format=s16le",
                f"--rate={RATE}", "--channels=1", "--latency-msec=100"]  # fmt: skip
        try:
            self._process = Gio.Subprocess.new(args, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            log.info("cannot listen: %s", e.message)
            return
        self._ear = Gaps(self.gaps.add)
        self._stop_reading = Gio.Cancellable()
        self._read(self._process, self._stop_reading)

    def _read(self, process, stop):
        def got(stream, result):
            try:
                data = stream.read_bytes_finish(result).get_data()
            except GLib.Error:
                data = None
            if stop.is_cancelled():
                return
            if data:
                self._ear.feed(data)
                self._read(process, stop)
            else:
                self._process = None  # the output was remade; look() starts again

        process.get_stdout_pipe().read_bytes_async(4096, GLib.PRIORITY_DEFAULT, stop, got)

    # -- as it waits for the radio

    def _borrow(self):
        self.let_go()
        try:
            self._music = find_music(self.address)
            self._borrowed = time.monotonic()
        except PermissionError:
            self._sees_radio = False

    def let_go(self):
        if self._music:
            self._music.close()
            self._music = None

    def _sample(self):
        now = time.monotonic()
        if now - self._touched > _IDLE_SECONDS:
            self._timer = 0
            self.stop()
            return False
        if self._music and now - self._borrowed > _HOLD_SECONDS:
            self.let_go()
        if self._music:
            try:
                size = self._music.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
                # On Bluetooth sockets this is the room left.
                room = struct.unpack("i", fcntl.ioctl(self._music, termios.TIOCOUTQ, bytes(4)))[0]
            except OSError:
                self.let_go()
                return True
            self.waiting(1 - room / size)
        return True

    def waiting(self, part):
        """How full the queue for the radio is. Sound that finds it full is lost."""
        self._worst = max(self._worst, part)
        if part >= 1 and not self._was_full:
            self.full.add()
        self._was_full = part >= 1

    def stop(self):
        self.let_go()
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._process:
            self._stop_reading.cancel()
            self._process.force_exit()
            self._process = None
