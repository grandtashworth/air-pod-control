"""BlueZ over D-Bus: a live copy of its objects, and a pairing agent."""

import logging

from gi.repository import Gio, GLib

from .models import is_airpods

log = logging.getLogger(__name__)

ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
BATTERY = "org.bluez.Battery1"
TRANSPORT = "org.bluez.MediaTransport1"
_PROPS = "org.freedesktop.DBus.Properties"
_MANAGER = "org.freedesktop.DBus.ObjectManager"
_AGENT_PATH = "/io/github/grandtashworth/AirPodControl/agent"
_AGENT_XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="Cancel"/>
</interface></node>"""


def error_name(error):
    """("org.bluez.Error.Failed", "br-connection-...") from a GLib error."""
    name = Gio.DBusError.get_remote_error(error) or ""
    copy = error.copy()
    Gio.DBusError.strip_remote_error(copy)
    return name, copy.message


class Bluez:
    """on_change() is called after any change to an adapter or device."""

    def __init__(self, bus, on_change):
        self.bus = bus
        self.on_change = on_change
        self.on_advert = lambda device: None  # heard from just now
        self.on_stream = lambda path, flowing: None  # sound to this device began or ended
        self.objects = {}
        self.pairing = None  # the only device the agent will say yes to
        bus.signal_subscribe("org.bluez", _MANAGER, None, None, None, 0, self._objects_changed)
        bus.signal_subscribe("org.bluez", _PROPS, "PropertiesChanged", None, None, 0, self._props_changed)
        info = Gio.DBusNodeInfo.new_for_xml(_AGENT_XML).interfaces[0]
        bus.register_object(_AGENT_PATH, info, self._agent_call, None, None)
        Gio.bus_watch_name_on_connection(
            bus, "org.bluez", Gio.BusNameWatcherFlags.NONE, lambda *_: self._appeared(), lambda *_: self._vanished()
        )

    # -- the live copy

    def _appeared(self):
        def loaded(reply, error):
            if error:
                log.warning("cannot read BlueZ objects: %s", error.message)
                return
            self.objects = reply[0]
            self.on_change()

        self.call("/", _MANAGER, "GetManagedObjects", None, loaded)
        args = GLib.Variant("(os)", (_AGENT_PATH, "NoInputNoOutput"))
        self.call("/org/bluez", "org.bluez.AgentManager1", "RegisterAgent", args)

    def _vanished(self):
        self.objects = {}
        self.on_change()

    def _objects_changed(self, _bus, _sender, _path, _iface, signal, params):
        if signal == "InterfacesAdded":
            path, interfaces = params.unpack()
            self.objects.setdefault(path, {}).update(interfaces)
            if DEVICE in interfaces:
                self.on_advert(interfaces[DEVICE])
        elif signal == "InterfacesRemoved":
            path, interfaces = params.unpack()
            for name in interfaces:
                self.objects.get(path, {}).pop(name, None)
            if not self.objects.get(path):
                self.objects.pop(path, None)
        self.on_change()

    def _props_changed(self, _bus, _sender, path, _iface, _signal, params):
        interface, changed, gone = params.unpack()
        if interface not in self.objects.get(path, {}):
            return
        self.objects[path][interface].update(changed)
        for name in gone:
            self.objects[path][interface].pop(name, None)
        if interface == DEVICE and ("ManufacturerData" in changed or "RSSI" in changed):
            self.on_advert(self.objects[path][interface])
        if interface == TRANSPORT and "State" in changed:
            self.on_stream(self.objects[path][interface].get("Device"), changed["State"] == "active")
        self.on_change()

    def adapter(self):
        """(path, properties) of the adapter to use. A powered one, if any; then
        the one AirPods are connected to, or paired with; then the newer kind of
        Bluetooth, which is why somebody adds a second one."""

        def worth(found):
            path, radio = found
            pods = [d for d in self._known(path).values() if is_airpods(d)]
            return (
                bool(radio.get("Powered")),
                any(d.get("Connected") for d in pods),
                any(d.get("Paired") for d in pods),
                radio.get("Version", 0),
            )

        adapters = [(p, i[ADAPTER]) for p, i in sorted(self.objects.items()) if ADAPTER in i]
        return max(adapters, key=worth, default=(None, {}))

    def _known(self, adapter):
        return {p: i[DEVICE] for p, i in self.objects.items() if DEVICE in i and p.startswith(f"{adapter}/")}

    def devices(self):
        """What the adapter in use knows. Each adapter has its own pairings, so
        AirPods paired with another one cannot be reached from this one."""
        return self._known(self.adapter()[0])

    def battery(self, path):
        return self.objects.get(path, {}).get(BATTERY, {}).get("Percentage")

    # -- calls

    def call(self, path, interface, method, args=None, done=None, timeout=25):
        def finished(bus, result):
            try:
                reply, error = bus.call_finish(result).unpack(), None
            except GLib.Error as e:
                reply, error = None, e
                log.info("%s on %s: %s", method, path, e.message)
            if done:
                done(reply, error)

        self.bus.call("org.bluez", path, interface, method, args, None, 0, timeout * 1000, None, finished)

    def set(self, path, interface, name, variant, done=None):
        self.call(path, _PROPS, "Set", GLib.Variant("(ssv)", (interface, name, variant)), done)

    # -- pairing

    def _agent_call(self, _bus, _sender, _path, _iface, method, params, call):
        if method in ("Release", "Cancel"):
            call.return_value(None)
        elif params.unpack()[0] == self.pairing:
            call.return_value(None)
        else:
            call.return_dbus_error("org.bluez.Error.Rejected", "Not pairing with this device")
