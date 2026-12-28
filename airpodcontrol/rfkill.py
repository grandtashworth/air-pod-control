"""Lifting the block that airplane mode, or another program, put on Bluetooth.

While a block is on, BlueZ refuses to turn the adapter on. The system lets the
person at the screen lift one made in software. A switch on the computer's case
is beyond any program.
"""

import logging
import struct
from pathlib import Path

log = logging.getLogger(__name__)

_CHANGE = 2  # one radio, not every radio of its kind


def unblock(adapter, classes=Path("/sys/class/bluetooth"), device="/dev/rfkill"):
    """Lift the software block on "hci0". True if there was one and it is gone."""
    for folder in (classes / adapter).glob("rfkill*"):
        try:
            if (folder / "soft").read_text().strip() != "1":
                continue
            number, kind = int((folder / "index").read_text()), 2  # 2 is Bluetooth
            with open(device, "wb", buffering=0) as f:
                f.write(struct.pack("=IBBBB", number, kind, _CHANGE, 0, 0))
            log.info("lifted the block on %s", adapter)
            return True
        except (OSError, ValueError) as e:
            log.info("block on %s stays: %s", adapter, e)
    return False
