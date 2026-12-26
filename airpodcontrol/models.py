"""Recognising AirPods, connected or merely nearby."""

import re

APPLE = 0x004C
SERVICE = "74ec2172-0bad-4d01-8f77-997b2be0722a"

MODELS = {
    0x0220: "AirPods",
    0x0F20: "AirPods 2",
    0x1320: "AirPods 3",
    0x1920: "AirPods 4",
    0x1B20: "AirPods 4 ANC",
    0x0E20: "AirPods Pro",
    0x1420: "AirPods Pro 2",
    0x2420: "AirPods Pro 2",
    0x2720: "AirPods Pro 3",
    0x0A20: "AirPods Max",
    0x1F20: "AirPods Max",
}
_NO_ADAPTIVE = {0x0E20, 0x0A20, 0x1F20}
# Newer cases are double-tapped on the front instead.
BUTTON_CASES = {"AirPods", "AirPods 2", "AirPods 3", "AirPods Pro", "AirPods Pro 2"}
TAP_CASES = {"AirPods 4", "AirPods 4 ANC", "AirPods Pro 3"}
_NO_NOISE_CONTROL = {0x0220, 0x0F20, 0x1320, 0x1920}


def product_id(device):
    """The model number from a BlueZ device's Modalias, or None."""
    m = re.match(r"bluetooth:v004Cp([0-9A-F]{4})", device.get("Modalias", ""), re.I)
    if not m:
        return None
    value = int(m[1], 16)
    # Modalias says 0x2014 where the advert says 14 20.
    return ((value & 0xFF) << 8) | (value >> 8)


def is_airpods(device):
    return (
        "airpods" in device.get("Name", "").lower()
        or SERVICE in [u.lower() for u in device.get("UUIDs", [])]
        or product_id(device) in MODELS
    )


def model_name(device):
    return MODELS.get(product_id(device), "AirPods")


def modes_for(device):
    """Noise control choices. A model not listed is newer than this table, so it
    gets them all; AirPods answer with another mode if they lack the one asked."""
    product = product_id(device)
    if product in _NO_NOISE_CONTROL:
        return []
    modes = ["off", "transparency", "cancel"]
    if product not in _NO_ADAPTIVE:
        modes.insert(2, "adaptive")
    return modes


def lid_open(device):
    """True for an open case with both AirPods in it, False if they say anything
    else, None if this is not from AirPods that have been set up."""
    advert = parse_advert(device)
    if not advert or advert["pairing"]:
        return None
    data = bytes(device["ManufacturerData"][APPLE])
    both_in, shut = data[5] & 0x04, data[8] & 0x08
    return bool(both_in and not shut)


def parse_advert(device):
    """What an open AirPods case nearby says about itself, or None."""
    data = bytes(device.get("ManufacturerData", {}).get(APPLE, b""))
    if len(data) < 9 or data[0] != 0x07:
        return None
    model = MODELS.get((data[3] << 8) | data[4])
    # Beats send this message too, so an unknown model is not called AirPods.
    return {"model": model, "pairing": data[2] == 0} if model else None
