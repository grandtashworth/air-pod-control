"""Giving Bluetooth sound room to wait while the radio is busy.

PipeWire lets four packets, a tenth of a second, wait for the radio, and throws
away what does not fit: a gap of some 25 ms each time. In a room full of Wi-Fi
that was a gap every two seconds. With room for about a third of a second only one
long stall a minute got through. PipeWire has no setting for it, so this takes a
second handle on the socket it uses, which the system allows between one person's
own programs, and enlarges it.
"""

import ctypes
import logging
import os
import socket

log = logging.getLogger(__name__)

ROOM = 32736  # bytes as the kernel counts them, overhead included
_PROGRAMS = {"pipewire", "wireplumber"}
_PIDFD_GETFD = 438  # the same number on every processor
_AVDTP = 25  # the channel Bluetooth music travels on


def _borrow(process, number):
    """Another handle on a socket of one of our own programs."""
    libc = ctypes.CDLL(None, use_errno=True)
    handle = os.pidfd_open(process)
    try:
        fd = libc.syscall(_PIDFD_GETFD, handle, number, 0)
        if fd < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
        return socket.socket(fileno=fd)
    finally:
        os.close(handle)


def _sockets():
    """(process, number) for each socket the sound server holds."""
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/comm") as f:
                program = f.read().strip()
            if program not in _PROGRAMS or os.stat(f"/proc/{name}").st_uid != os.getuid():
                continue
            for fd in os.listdir(f"/proc/{name}/fd"):
                if os.readlink(f"/proc/{name}/fd/{fd}").startswith("socket:"):
                    yield int(name), int(fd)
        except OSError:
            continue


def _is_music(s, address):
    if s.family != socket.AF_BLUETOOTH or s.type != socket.SOCK_SEQPACKET:
        return False
    peer = s.getpeername()
    return peer[0].upper() == address.upper() and peer[1] == _AVDTP


def find_music(address, sockets=_sockets, borrow=_borrow):
    """A second handle on the socket carrying music to this device, or None.
    PermissionError where the system forbids it. Close it soon: while it is open,
    so is the channel."""
    for process, number in sockets():
        try:
            s = borrow(process, number)
        except PermissionError:
            raise
        except OSError:
            continue
        try:
            if _is_music(s, address):
                return s
        except OSError:
            pass
        s.close()
    return None


def give_room(address, find=find_music):
    """True once the music for this device has room to wait."""
    try:
        s = find(address)
    except PermissionError:
        log.info("this system does not allow a larger sound buffer")
        return False
    if not s:
        return False
    with s:
        before = s.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
        if before < ROOM:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, ROOM // 2)  # the kernel doubles it
            log.info("room for sound to wait: %d -> %d", before, s.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF))
    return True
