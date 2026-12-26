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
    0x0A20: "AirPods Max",
    0x1F20: "AirPods Max",
}
_ADAPTIVE = {0x1B20, 0x1420, 0x2420}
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
    """Noise control choices. Models not listed get the three most have."""
    product = product_id(device)
    if product in _NO_NOISE_CONTROL:
        return []
    modes = ["off", "transparency", "cancel"]
    if product in _ADAPTIVE:
        modes.insert(2, "adaptive")
    return modes


def parse_advert(device):
    """What an open AirPods case nearby says about itself, or None."""
    data = bytes(device.get("ManufacturerData", {}).get(APPLE, b""))
    if len(data) < 9 or data[0] != 0x07:
        return None
    model = MODELS.get((data[3] << 8) | data[4])
    # Beats send this message too, so an unknown model is not called AirPods.
    return {"model": model, "pairing": data[2] == 0} if model else None
