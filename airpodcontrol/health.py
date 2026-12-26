"""Is it the radio or the computer? Two measurements, neither needing root."""

import array
import fcntl
import select
import socket
import struct

from gi.repository import Gio, GLib

_GET_CONNECTION = 0x800448D5  # HCIGETCONNINFO
_READ_RSSI = 0x1405


def signal(adapter, address):
    """"strong", "fair", "weak", or None if the adapter will not say.

    For a classic connection this is 0 while the strength is in the range the
    radio likes best, and counts down below it."""
    try:
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI) as s:
            s.bind((int(adapter.rsplit("hci", 1)[1]),))
            request = array.array("B", bytes(int(x, 16) for x in reversed(address.split(":"))) + bytes([1, 0]) + bytes(16))
            fcntl.ioctl(s.fileno(), _GET_CONNECTION, request, True)
            handle = struct.unpack_from("<H", request, 8)[0]
            only_our_answer = struct.pack("<IIIH2x", 1 << 4, 1 << 0x0E, 0, _READ_RSSI)
            s.setsockopt(socket.SOL_HCI, socket.HCI_FILTER, only_our_answer)
            s.send(struct.pack("<BHBH", 1, _READ_RSSI, 2, handle))
            if not select.select([s], [], [], 0.3)[0]:
                return None
            answer = s.recv(64)
    except (OSError, ValueError, IndexError, AttributeError):
        return None
    if len(answer) < 10 or answer[6]:
        return None
    return grade(struct.unpack("b", answer[9:10])[0])


def grade(rssi):
    return "strong" if rssi >= -4 else "fair" if rssi >= -12 else "weak"


def late(table):
    """How often the AirPods' output ran dry, from pw-top's last table. None if
    it is not listed."""
    count = None
    for line in table.splitlines():
        words = line.split()
        if len(words) > 8 and words[-1].startswith("bluez_output"):
            numbers = [w for w in words[2:9] if w.isdigit()]
            count = int(numbers[-1]) if numbers else count
    return count


def count_late(then):
    """Ask PipeWire, which takes a second or so. PulseAudio cannot say."""

    def finished(process, result):
        try:
            text = process.communicate_utf8_finish(result)[1]
        except GLib.Error:
            text = ""
        then(late(text or ""))

    try:
        flags = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
        process = Gio.Subprocess.new(["pw-top", "-b", "-n", "2"], flags)
    except GLib.Error:
        then(None)
        return
    process.communicate_utf8_async(None, None, finished)
