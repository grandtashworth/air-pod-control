"""Keep a stand-in bluetoothd running for tests/window.sh. AirPods show up
three seconds after a search starts."""

from gi.repository import GLib

from tests.fake_bluez import ADAPTER, HCI, PODS, FakeBluez

fake = FakeBluez()
fake.objects[HCI][ADAPTER]["Powered"] = True
pods = {"Address": "AA:BB:CC:DD:EE:FF", "Name": "AirPods Pro", "Alias": "AirPods Pro", "Icon": "audio-headphones"}


def look():
    if "StartDiscovery" not in fake.log:
        return True
    GLib.timeout_add_seconds(3, lambda: fake.add(PODS, RSSI=-40, Modalias="bluetooth:v004Cp2014d0001", **pods))
    return False


GLib.timeout_add(100, look)
GLib.MainLoop().run()
