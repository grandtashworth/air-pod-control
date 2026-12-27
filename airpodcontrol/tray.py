"""The icon in the notification area."""

import logging
import os
import platform
import signal
import sys
from urllib.parse import urlencode

from gi.repository import Gio, GLib
from PyQt6.QtCore import QPoint, QTimer, QUrl
from PyQt6.QtGui import QCursor, QDesktopServices, QGuiApplication, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import INTERFACE, OBJECT_PATH, PROJECT, TRAY_NAME, __version__
from .art import tray_case, tray_icon
from .battery import Watcher
from .client import STARTING, Client
from .panel import Panel, percent, whereabouts

XML = f'<node><interface name="{INTERFACE}.Tray"><method name="Show"/></interface></node>'


def wants_stillness():
    """The desktop's "reduce animations" setting."""
    source = Gio.SettingsSchemaSource.get_default()
    name = "org.gnome.desktop.interface"
    if not source or not source.lookup(name, True):
        return False
    return not Gio.Settings.new(name).get_boolean("enable-animations")


def report_form(state):
    """The problem form with the first answers filled in. Only what cannot tell
    one person from another: never the name or address of their AirPods."""
    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        system = "Linux"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
    answers = {"template": "problem.yml", "version": __version__, "system": ", ".join(filter(None, [system, desktop]))}
    if state["device"]:
        answers["model"] = state["device"]["model"]
    return f"{PROJECT}/issues/new?{urlencode(answers)}"


LID_FRAMES = 12


class Tray:
    def __init__(self, app):
        self.state = dict(STARTING)
        self.spot = None  # where the icon was last clicked
        self.icons = {}
        self.lid = 0  # how far the case in the icon has opened, of LID_FRAMES
        self.lifting = QTimer()
        self.lifting.setInterval(45)
        self.lifting.timeout.connect(self.lift)
        self.still = wants_stillness()
        self.watcher = Watcher()
        self.icon = QSystemTrayIcon(self.look_of(False))
        self.icon.messageClicked.connect(self.show)
        self.client = Client(self.changed)
        self.panel = Panel(self.client, self.still)
        menu = QMenu()
        self.open_item = menu.addAction("Open", self.show)
        self.link_item = menu.addAction("Connect", self.toggle)
        self.tune_item = menu.addAction("Connection", self.tune)
        self.mic_item = menu.addAction("Microphone", self.microphone)
        self.pause_item = menu.addAction("Pause when I take one out")
        self.pause_item.setCheckable(True)
        self.pause_item.triggered.connect(lambda on: self.client.call("SetPausing", on))
        self.case_item = menu.addAction("Notice when my case opens")
        self.case_item.setCheckable(True)
        self.case_item.triggered.connect(lambda on: self.client.call("SetNoticing", on))
        self.new_item = menu.addAction("Set up other AirPods", self.set_up)
        menu.addSeparator()
        menu.addAction("Report a problem", lambda: QDesktopServices.openUrl(QUrl(report_form(self.state))))
        # Not quit(): that asks open windows first, and the panel only hides.
        menu.addAction("Quit", lambda: app.exit(0))
        self.menu = menu
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self.clicked)
        self.icon.show()
        self.changed(self.state)

    def look_of(self, connected, badge=None, places=None):
        """The icon for a situation, drawn the first time it is needed."""
        places = places or {}
        look = connected, badge, places.get("left", "ear"), places.get("right", "ear")
        if look not in self.icons:
            self.icons[look] = QIcon()
            for size in (22, 24, 32, 48, 64):
                self.icons[look].addPixmap(tray_icon(connected, size, *look[1:]))
        return self.icons[look]

    def case_at(self, frame):
        if ("case", frame) not in self.icons:
            icon = self.icons["case", frame] = QIcon()
            part = frame / LID_FRAMES
            for size in (22, 24, 32, 48, 64):
                icon.addPixmap(tray_case(1 - (1 - part) ** 3, size))
        return self.icons["case", frame]

    def lift(self):
        self.lid = min(LID_FRAMES, self.lid + 1)
        self.icon.setIcon(self.case_at(self.lid))
        if self.lid == LID_FRAMES:
            self.lifting.stop()

    def anchor(self):
        box = self.icon.geometry()
        if box.width() > 1 and box.height() > 1:
            return box.center()
        # The desktop draws the icon and does not say where. Use the last click
        # on it, or else the corner next to the desktop's panel.
        if self.spot is None or not QGuiApplication.screenAt(self.spot):
            screen = QGuiApplication.primaryScreen()
            whole, free = screen.geometry(), screen.availableGeometry()
            low = whole.bottom() - free.bottom() > free.top() - whole.top()
            return QPoint(whole.right() - 1, whole.bottom() - 1 if low else whole.top() + 1)
        return self.spot

    def clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.spot = QCursor.pos()
            # Clicking the icon has just taken focus from an open window, and
            # so begun to close it. That click means close.
            fading = self.panel.isVisible() and self.panel.fade.endValue() == 0.0
            if self.panel.isVisible() and not self.panel.peeking:
                if not fading:
                    self.panel.dismiss()
            else:
                self.show()
                if self.state.get("case_open"):
                    self.client.call("Connect", self.state["device"]["path"])

    def show(self):
        self.panel.reveal(self.anchor())
        self.look()

    def look(self):
        """Start searching as soon as the instructions are on screen."""
        if self.state["phase"] == "setup" and not self.state["scanning"] and not self.state["error"]:
            self.client.call("Scan", True)

    def set_up(self):
        self.show()
        self.client.call("Scan", True)

    def tune(self):
        self.show()
        self.panel.tune(True)

    def microphone(self):
        self.show()
        self.panel.microphone(True)

    def toggle(self):
        if self.state["phase"] == "ready":
            self.panel.reveal(self.anchor())
            self.client.call("Connect", self.state["device"]["path"])
        else:
            self.client.call("Disconnect")

    def changed(self, state):
        before, self.state = self.state, state
        self.panel.present(state)
        phase = state["phase"]
        live = phase == "connected"
        badge, message = self.watcher.look(state["battery"]) if live else (None, None)
        icon = self.look_of(live, badge, state["places"] if live else None)
        if not state.get("case_open"):
            self.lifting.stop()
            self.icon.setIcon(icon)
        elif not before.get("case_open"):
            self.lid = LID_FRAMES - 1 if self.still else -1
            self.lift()
            self.lifting.start()
        if message:
            self.icon.showMessage(message, "Time for a charge.", icon, 8000)
        self.icon.setToolTip(self.summary())
        self.link_item.setText("Disconnect" if phase in ("connected", "connecting") else "Connect")
        self.link_item.setEnabled(phase in ("connected", "connecting", "ready"))
        self.pause_item.setChecked(state.get("pausing", True))
        self.case_item.setChecked(state.get("noticing", True))
        self.tune_item.setEnabled(live)
        self.mic_item.setEnabled(live and bool(state["mic"]))
        self.new_item.setEnabled(phase in ("ready", "setup", "connected"))
        if phase == before["phase"]:
            return
        if self.panel.isVisible():
            if before["phase"] in ("starting", "off", "no-bluetooth", "ready"):
                self.look()
        elif live and before["phase"] == "connecting":
            self.panel.reveal(self.anchor(), peek=True)

    def summary(self):
        if self.state.get("case_open"):
            return "Your AirPods case is open. Click to connect."
        if self.state["phase"] != "connected":
            return "Air Pod Control"
        names = {"left": "L", "right": "R", "case": "Case", "both": "Battery"}
        levels = [f"{names[k]} {percent(v)}" for k, v in self.state["battery"].items() if v["level"] is not None]
        return "\n".join(filter(None, [self.state["device"]["name"], "  ".join(levels), whereabouts(self.state["places"])]))


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    hidden = "--hidden" in sys.argv
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    # 1: we are the first. Otherwise ask the running one to open its window.
    reply = bus.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
        GLib.Variant("(su)", (TRAY_NAME, 4)), None, 0, -1, None,
    )  # fmt: skip
    if reply.unpack()[0] != 1:
        if not hidden:
            bus.call_sync(TRAY_NAME, OBJECT_PATH, INTERFACE + ".Tray", "Show", None, None, 0, 5000, None)
        return 0

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Air Pod Control")
    app.setDesktopFileName("air-pod-control")
    app.setWindowIcon(QIcon.fromTheme("air-pod-control", QIcon(tray_icon(False, 128))))
    app.setQuitOnLastWindowClosed(False)
    tray = Tray(app)

    def show(_bus, _sender, _path, _iface, _method, _params, call):
        call.return_value(None)
        tray.show()

    bus.register_object(OBJECT_PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], show, None, None)

    # Qt normally runs on GLib's loop, which D-Bus needs. Where it does not,
    # this keeps messages moving.
    context = GLib.MainContext.default()

    def pump():
        while context.pending():
            context.iteration(False)

    pumping = QTimer()
    pumping.timeout.connect(pump)
    if "GLIB" not in app.eventDispatcher().metaObject().className().upper():
        pumping.start(50)

    signal.signal(signal.SIGTERM, lambda *_: app.exit(0))
    signal.signal(signal.SIGINT, lambda *_: app.exit(0))
    alive = QTimer()  # lets Python see signals
    alive.timeout.connect(lambda: None)
    alive.start(1000)
    app.aboutToQuit.connect(tray.panel._stop_test)
    if not hidden:
        QTimer.singleShot(600, tray.show)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QTimer.singleShot(5000, _no_tray)
    return app.exec()


def _no_tray():
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.information(
            None,
            "Air Pod Control",
            "This desktop has no notification area. On GNOME, install the AppIndicator extension to get the icon.\n\n"
            "Until then, open Air Pod Control from the applications menu.",
        )
