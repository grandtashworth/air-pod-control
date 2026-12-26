"""Letting the sound server go first when the computer is busy.

PipeWire asks for real-time priority once, as it starts. Where it starts before
anyone has logged in, which "lingering" users have, the answer is no and it never
asks again. Sound then waits its turn behind every other program. This asks again
on its behalf, through the same service and within the same limits.
"""

import logging
import os
from pathlib import Path

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)

_PROGRAMS = {"pipewire", "wireplumber", "pipewire-pulse"}
_RTKIT = "org.freedesktop.RealtimeKit1"
_PRIORITY = 20  # the most RealtimeKit gives by default


def waiting(proc=Path("/proc"), policy=os.sched_getscheduler):
    """(process, thread) for each of our sound threads without the priority."""
    found = []
    for folder in proc.glob("[0-9]*"):
        try:
            if folder.stat().st_uid != os.getuid() or (folder / "comm").read_text().strip() not in _PROGRAMS:
                continue
            for task in (folder / "task").iterdir():
                if (task / "comm").read_text().startswith("data-loop"):
                    if policy(int(task.name)) & 0xFF == os.SCHED_OTHER:
                        found.append((int(folder.name), int(task.name)))
        except OSError:
            continue  # it has just ended
    return sorted(found)


def raise_sound(bus):
    for process, thread in waiting():

        def answered(bus, result, process=process):
            try:
                bus.call_finish(result)
                log.info("sound thread of process %d now has real-time priority", process)
            except GLib.Error as e:
                log.info("no real-time priority for sound: %s", e.message)

        args = GLib.Variant("(ttu)", (process, thread, _PRIORITY))
        bus.call(
            _RTKIT, "/org/freedesktop/RealtimeKit1", _RTKIT, "MakeThreadRealtimeWithPID",
            args, None, Gio.DBusCallFlags.NONE, 5000, None, answered,
        )  # fmt: skip
