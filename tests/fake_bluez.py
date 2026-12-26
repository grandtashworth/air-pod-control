"""A stand-in for bluetoothd with one pair of AirPods. Connecting adds a sound
output to the real sound server, as Bluetooth audio would."""

import subprocess

from gi.repository import Gio, GLib

ADAPTER, DEVICE = "org.bluez.Adapter1", "org.bluez.Device1"
HCI, PODS, STRANGER = "/org/bluez/hci0", "/org/bluez/hci0/dev_AA", "/org/bluez/hci0/dev_BB"
ADDRESS = "AA:BB:CC:DD:EE:FF"
SINK = "bluez_output.AA_BB_CC_DD_EE_FF.1"
MIC = "bluez_input.AA:BB:CC:DD:EE:FF"

XML = """<node>
<interface name="org.freedesktop.DBus.ObjectManager">
 <method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>
 <signal name="InterfacesAdded"><arg type="o"/><arg type="a{sa{sv}}"/></signal></interface>
<interface name="org.freedesktop.DBus.Properties">
 <method name="Set"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/></method></interface>
<interface name="org.bluez.AgentManager1">
 <method name="RegisterAgent"><arg type="o" direction="in"/><arg type="s" direction="in"/></method></interface>
<interface name="org.bluez.Adapter1">
 <method name="SetDiscoveryFilter"><arg type="a{sv}" direction="in"/></method>
 <method name="StartDiscovery"/><method name="StopDiscovery"/>
 <method name="RemoveDevice"><arg type="o" direction="in"/></method></interface>
<interface name="org.bluez.Device1"><method name="Pair"/><method name="Connect"/><method name="Disconnect"/></interface>
</node>"""


def variant(value):
    if isinstance(value, bool):
        return GLib.Variant("b", value)
    if isinstance(value, int):
        return GLib.Variant("n", value)
    if isinstance(value, list):
        return GLib.Variant("as", value)
    if isinstance(value, dict):  # manufacturer data
        return GLib.Variant("a{qv}", {k: GLib.Variant("ay", v) for k, v in value.items()})
    return GLib.Variant("s", value)


class FakeBluez:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.log = []
        self.fail = {}  # method -> (error name, message)
        self.gives_sound = True
        self.agent = None
        self.agent_said = {}
        self.modules = []
        self.objects = {HCI: {ADAPTER: {"Powered": False, "Address": "00:11:22:33:44:55"}}}
        for interface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
            for path in {
                "org.freedesktop.DBus.ObjectManager": ["/"],
                "org.freedesktop.DBus.Properties": [HCI, PODS],
                "org.bluez.AgentManager1": ["/org/bluez"],
                ADAPTER: [HCI],
                DEVICE: [PODS],
            }[interface.name]:
                self.bus.register_object(path, interface, self.called, None, None)
        self.own("org.bluez")

    def own(self, name):
        args = GLib.Variant("(su)", (name, 4))
        dbus = "org.freedesktop.DBus"
        assert self.bus.call_sync(dbus, "/org/freedesktop/DBus", dbus, "RequestName", args, None, 0, -1, None).unpack()[0] == 1

    @staticmethod
    def packed(interfaces):
        return {i: {k: variant(v) for k, v in p.items()} for i, p in interfaces.items()}

    def add(self, path, **props):
        self.objects[path] = {DEVICE: {"Paired": False, "Connected": False, **props}}
        args = GLib.Variant("(oa{sa{sv}})", (path, self.packed(self.objects[path])))
        self.bus.emit_signal(None, "/", "org.freedesktop.DBus.ObjectManager", "InterfacesAdded", args)

    def change(self, path, interface=DEVICE, **props):
        self.objects[path][interface].update(props)
        args = GLib.Variant("(sa{sv}as)", (interface, {k: variant(v) for k, v in props.items()}, []))
        self.bus.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged", args)

    def arrive(self):
        if self.gives_sound and not self.modules:
            for extra in ([f"sink_name={SINK}"], [f"sink_name={MIC}", "media.class=Audio/Source/Virtual"]):
                load = ["pactl", "load-module", "module-null-sink", *extra]
                self.modules.append(subprocess.check_output(load, text=True).strip())
        self.change(PODS, Connected=True)

    def leave(self):
        for module in self.modules:  # these go a moment before the connection does
            subprocess.check_call(["pactl", "unload-module", module])
        self.modules = []
        GLib.timeout_add(600, lambda: self.change(PODS, Connected=False))

    def ask_agent(self, device, then):
        def answered(bus, result):
            try:
                bus.call_finish(result)
                self.agent_said[device] = "yes"
            except GLib.Error:
                self.agent_said[device] = "no"
            then()

        args = GLib.Variant("(o)", (device,))
        self.bus.call(*self.agent, "org.bluez.Agent1", "RequestAuthorization", args, None, 0, -1, None, answered)

    def called(self, _bus, sender, path, _iface, method, params, call):
        self.log.append(method)
        if method in self.fail:
            call.return_dbus_error(*self.fail[method])
            return
        if method == "GetManagedObjects":
            everything = {p: self.packed(i) for p, i in self.objects.items()}
            call.return_value(GLib.Variant("(a{oa{sa{sv}}})", (everything,)))
            return
        if method == "RegisterAgent":
            self.agent = (sender, params.unpack()[0])
        elif method == "Set":
            interface, name, value = params.unpack()
            self.change(path, interface, **{name: value})
        elif method == "Connect":
            self.arrive()
        elif method == "Disconnect":
            self.leave()
        elif method == "Pair":

            def agreed():
                self.change(PODS, Paired=self.agent_said[PODS] == "yes")
                call.return_value(None)

            self.ask_agent(STRANGER, lambda: self.ask_agent(PODS, agreed))
            return
        call.return_value(None)
