"""The window that opens from the notification area."""

import array
import ctypes
import ctypes.util
import math
import re

from PyQt6.QtCore import QEasingCurve, QElapsedTimer, QPoint, QPointF, QProcess, QPropertyAnimation, QRectF, QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import models
from .audio import OUR_TEST
from .battery import CRITICAL, LOW
from .art import AMBER, BLUE, GREEN, RED, Scene, rgba, smooth

WIDTH, HEIGHT, RADIUS, MARGIN = 348, 500, 34, 30
ART = QPointF(WIDTH / 2, 148)
WORDS = 262  # where the text starts

PROBLEMS = {
    "refused": ("They didn’t agree to pair", "Make the light on the case flash white again, then try again."),
    "unreachable": ("Can’t reach your AirPods", "Open the lid close to this computer, then try again."),
    "stale": ("Your AirPods were reset", "They no longer know this computer. Set them up again."),
    "no-support": ("Bluetooth sound is missing", "Install libspa-0.2-bluetooth (Debian, Ubuntu) or pipewire-pulseaudio (Fedora), then log in again."),
    "no-sound": ("Connected, but no sound output", "The sound system hasn’t offered your AirPods. Try again, or log out and back in."),
    "bluealsa": ("BlueALSA has your AirPods", "This older audio service takes their music channel. Turning it off gives you full quality, but anything you set up to use it will stop."),
    "scan": ("Bluetooth couldn’t search", "Turn Bluetooth off and on, then try again."),
    "power": ("Bluetooth wouldn’t turn on", "It may be blocked by a switch or by airplane mode."),
    "failed": ("That didn’t work", "Put both AirPods in the case, close it, open it, then try again."),
}  # fmt: skip
STEPS = {"pairing": "Pairing…", "linking": "Connecting…", "sound": "Sending your sound over…"}
MODE_NAMES = {"off": "Off", "transparency": "Aware", "adaptive": "Adaptive", "cancel": "Quiet"}
MODE_TIPS = {
    "off": "No noise control",
    "transparency": "Transparency: let the room in",
    "adaptive": "Adaptive: adjusts to the room",
    "cancel": "Active noise cancellation",
}

CODEC_NAMES = {"sbc": "Steady", "aac": "AAC", "sbcxq": "Rich"}
CODEC_TIPS = {
    "sbc": "SBC: copes best with a poor signal",
    "aac": "AAC: what an iPhone uses",
    "sbcxq": "SBC-XQ: more detail, needs a good signal",
}


def whereabouts(places):
    """"Left is out", or None when both are worn or nothing is known."""
    words = {"out": "out", "case": "in the case"}
    away = {side: words[p] for side, p in places.items() if p in words}
    if len(away) == 2 and len(set(away.values())) == 1:
        return f"Both are {away['left']}"
    return ", ".join(f"{side} is {away[side]}" for side in ("left", "right") if side in away).capitalize() or None


def user_of_mic(state):
    name = (state.get("mic") or {}).get("app") or "A program"
    return name if len(name) <= 20 else name[:19] + "…"


def stages(state):
    """Each step on the way to the AirPods: (name, "good", "bad" or "unknown")."""
    h = state.get("health") or {}
    if not h.get("playing"):
        return [(name, "unknown") for name in ("Player", "Computer", "Radio", "AirPods")]
    # One sudden silence can be in the music itself.
    radio = "bad" if h["full"] or h["signal"] == "weak" else "good" if h["signal"] or h["full"] is not None else "unknown"
    return [
        ("Player", "bad" if h["gaps"] > 1 else "good"),
        ("Computer", "bad" if h["late"] > 2 else "good"),
        ("Radio", radio),
        ("AirPods", "unknown"),  # they do not say what they receive
    ]


def verdict(state):
    """Which step is losing sound, or that none we can see is."""
    h = state.get("health")
    if state.get("quality") == "telephone":
        return "The sound is in telephone mode: mono, and any small loss is heard as a crackle."
    if state.get("quality") == "call":
        return f"{user_of_mic(state)} is using the microphone, so music is thinner until it stops."
    if not h:
        return "Measuring…"
    if h["late"] > 2:
        return "This computer is too busy to keep the sound going. Close something heavy."
    if h["gaps"] > 1:
        return "The sound already has gaps when it arrives. Check the website, network or player."
    if h["full"]:
        return "The radio can’t keep up, so sound is being lost. Move closer to the computer."
    if h["signal"] == "weak":
        return "The signal is weak. Move closer, or away from other wireless devices."
    if not h["playing"]:
        return "Play something, and I’ll follow it from the player to the radio."
    if h["queue"] is not None and h["queue"] > 0.5:
        return "The radio is busy and sound has to wait, but none was lost in the last minute."
    if h["signal"] == "fair":
        return "The signal is fair. If the sound breaks up, move closer or choose Steady."
    if h["full"] is None:
        return "Sound arrives whole and this computer keeps up. The radio can’t be checked here."
    return "All good as far as the radio. If you still hear breaks, suspect the AirPods."


def is_dark():
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorScheme"):  # Qt 6.5
        scheme = hints.colorScheme()
        if scheme != Qt.ColorScheme.Unknown:
            return scheme == Qt.ColorScheme.Dark
    return QGuiApplication.palette().window().color().lightness() < 128


def has_compositor():
    """Without one a translucent window is black where it should be clear."""
    if QGuiApplication.platformName() != "xcb":
        return True
    try:
        x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XInternAtom.restype = ctypes.c_ulong
        x.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XGetSelectionOwner.restype = ctypes.c_ulong
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        display = x.XOpenDisplay(None)
        if not display:
            return True
        owner = x.XGetSelectionOwner(display, x.XInternAtom(display, b"_NET_WM_CM_S0", 0))
        x.XCloseDisplay(display)
        return bool(owner)
    except (OSError, AttributeError):
        return True


def font(size, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(["Inter", "Inter Variable", "SF Pro Text", "Cantarell", "Noto Sans", "DejaVu Sans"])
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


class Theme:
    def __init__(self, dark):
        self.dark = dark
        self.text = QColor("#f5f5f7" if dark else "#1d1d1f")
        self.soft = QColor("#a6a6ad" if dark else "#62626a")
        self.fill = rgba(255, 255, 255, 0.11) if dark else rgba(60, 66, 86, 0.09)
        self.raised = rgba(255, 255, 255, 0.20) if dark else rgba(255, 255, 255, 0.92)
        self.tint = [rgba(48, 49, 56, 0.84), rgba(28, 29, 34, 0.90)] if dark else [rgba(255, 255, 255, 0.88), rgba(243, 245, 250, 0.92)]
        self.solid = [QColor("#34353c"), QColor("#202126")] if dark else [QColor("#fafbfd"), QColor("#e9edf4")]


class Button(QAbstractButton):
    """A capsule. `look` is main, plain or link."""

    def __init__(self, panel, look="main"):
        super().__init__(panel)
        self.panel, self.look = panel, look
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFont(font(13 if look == "link" else 15, QFont.Weight.Medium if look == "link" else QFont.Weight.DemiBold))
        self.setFixedHeight(28 if look == "link" else 44)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        theme, color = self.panel.theme, None
        if self.look == "main":
            color = BLUE.darker(114) if self.isDown() else BLUE.lighter(108) if self.underMouse() else BLUE
        elif self.look == "plain":
            color = QColor(theme.fill)
            color.setAlphaF(color.alphaF() * (1.9 if self.isDown() else 1.5 if self.underMouse() else 1))
        r = box.height() / 2
        if color:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(box, r, r)
        if self.look == "main":  # light catching the upper edge
            p.setPen(QPen(rgba(255, 255, 255, 0.28), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setClipRect(box.adjusted(0, 0, 0, -r))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
            p.setClipping(False)
        if self.hasFocus():
            p.setPen(QPen(rgba(255, 255, 255, 0.9) if self.look == "main" else BLUE, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box.adjusted(2, 2, -2, -2), r - 2, r - 2)
        p.setPen(QColor("white") if self.look == "main" else theme.text if self.look == "plain" else BLUE)
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class Round(QAbstractButton):
    def __init__(self, panel, name):
        super().__init__(panel)
        self.panel = panel
        self.setFixedSize(28, 28)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    enterEvent = leaveEvent = lambda self, event: self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(BLUE, 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        color = QColor(self.panel.theme.fill)
        if self.underMouse():
            color.setAlphaF(color.alphaF() * 1.8)
        p.setBrush(color)
        p.drawEllipse(QRectF(1, 1, 26, 26))
        p.setPen(QPen(self.panel.theme.soft, 1.8, cap=Qt.PenCapStyle.RoundCap))
        self.draw(p)


class Cross(Round):
    def draw(self, p):
        p.drawLine(QPointF(10, 10), QPointF(18, 18))
        p.drawLine(QPointF(18, 10), QPointF(10, 18))


class Bars(Round):
    def draw(self, p):
        for i, top in enumerate((16.0, 13.0, 9.5)):
            p.drawLine(QPointF(9.5 + i * 4.5, 18.5), QPointF(9.5 + i * 4.5, top))


class Capsule(Round):
    """A microphone."""

    def draw(self, p):
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(11.7, 7.5, 4.6, 8.2), 2.3, 2.3)
        p.drawArc(QRectF(9.2, 9.5, 9.6, 8.6), 180 * 16, 180 * 16)
        p.drawLine(QPointF(14, 18.3), QPointF(14, 20.5))


class Meter(QWidget):
    """How loud the microphone is, as it happens. It listens only while
    running, and keeps nothing but the last few seconds of loudness."""

    BARS, FLOOR = 41, -66.0

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setFixedHeight(40)
        self.setAccessibleName("Microphone level")
        self.levels = [0.0] * self.BARS
        self.heard = False
        self.process = None

    def start(self):
        self.stop()
        self.levels, self.heard, self.waiting = [0.0] * self.BARS, False, b""
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self._read)
        options = [f"--client-name={OUR_TEST}", "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=30"]
        self.process.start("parec", options)

    def stop(self):
        process, self.process = self.process, None
        if process:
            process.readyReadStandardOutput.disconnect()
            process.kill()
            process.waitForFinished(500)

    def _read(self):
        self.waiting += bytes(self.process.readAllStandardOutput())
        size = 1600  # a twentieth of a second
        while len(self.waiting) >= size:
            chunk, self.waiting = self.waiting[:size], self.waiting[size:]
            self.add(max(1, max(map(abs, array.array("h", chunk)))))
        self.update()

    def add(self, peak):
        level = max(0.0, min(1.0, 1 - 20 * math.log10(peak / 32768) / self.FLOOR))
        self.heard = self.heard or level > 0.35
        self.levels = self.levels[1:] + [level]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        gap, middle = self.width() / self.BARS, self.height() / 2
        for i, level in enumerate(self.levels):
            color = QColor(GREEN) if level > 0.35 else QColor(self.panel.theme.soft)
            color.setAlphaF((0.35 if level <= 0.35 else 1.0) * (0.35 + 0.65 * i / self.BARS))
            p.setPen(QPen(color, 3.4, cap=Qt.PenCapStyle.RoundCap))
            half = 0.5 + 17 * level * level
            x = gap * (i + 0.5)
            p.drawLine(QPointF(x, middle - half), QPointF(x, middle + half))


class Modes(QWidget):
    """One capsule that slides between the choices."""

    picked = pyqtSignal(str)

    def __init__(self, panel, name, names, tips):
        super().__init__(panel)
        self.panel, self.names, self.tips = panel, names, tips
        self.setFixedHeight(38)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAccessibleName(name)
        self.modes, self.mode, self.at = [], None, 0.0

    def show_modes(self, modes, mode):
        fresh = modes != self.modes
        self.modes, self.mode = modes, mode
        if fresh and mode in modes:
            self.at = float(modes.index(mode))
        self.setAccessibleDescription(self.tips.get(mode, ""))
        self.update()

    def glide(self, dt):
        if self.mode in self.modes:
            gap = self.modes.index(self.mode) - self.at
            if abs(gap) > 0.001:
                self.at += gap * min(1.0, dt * 14)
                self.update()

    def _index(self, x):
        return max(0, min(len(self.modes) - 1, int(x / (self.width() / len(self.modes)))))

    def mouseMoveEvent(self, event):
        if self.modes:
            self.setToolTip(self.tips[self.modes[self._index(event.position().x())]])

    def mousePressEvent(self, event):
        if self.modes and event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.modes[self._index(event.position().x())])

    def keyPressEvent(self, event):
        move = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if move and self.mode in self.modes:
            self.picked.emit(self.modes[(self.modes.index(self.mode) + move) % len(self.modes)])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        if not self.modes:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme, box = self.panel.theme, QRectF(self.rect())
        p.setPen(QPen(BLUE, 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(theme.fill)
        p.drawRoundedRect(box.adjusted(1, 1, -1, -1), 18, 18)
        cell = box.width() / len(self.modes)
        thumb = QRectF(self.at * cell + 4, 4, cell - 8, box.height() - 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rgba(20, 26, 44, 0.10))
        p.drawRoundedRect(thumb.translated(0, 1.2), 15, 15)
        p.setBrush(theme.raised)
        p.drawRoundedRect(thumb, 15, 15)
        for i, mode in enumerate(self.modes):
            on = mode == self.mode
            p.setFont(font(12, QFont.Weight.DemiBold if on else QFont.Weight.Medium))
            p.setPen(theme.text if on else theme.soft)
            p.drawText(QRectF(i * cell, 0, cell, box.height()), Qt.AlignmentFlag.AlignCenter, self.names[mode])


def percent(part):
    return "–" if part["level"] is None else f"{part['level']}%"


class Journey(QWidget):
    """The steps from player to AirPods as dots on a line."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel, self.steps = panel, []
        self.setFixedHeight(44)

    def show_steps(self, steps, signal=None):
        self.steps = steps
        words = {"good": "good", "bad": "losing sound", "unknown": "not known"}
        self.setAccessibleName(", ".join(f"{name}: {words[how]}" for name, how in steps))
        strength = f"Bluetooth signal: {signal}. " if signal else ""
        self.setToolTip(strength + "AirPods don’t report what they receive." if steps else "")
        self.update()

    def paintEvent(self, event):
        if not self.steps:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme, cell, y = self.panel.theme, self.width() / len(self.steps), 13.0
        p.setPen(QPen(theme.fill, 3))
        p.drawLine(QPointF(cell / 2, y), QPointF(self.width() - cell / 2, y))
        for i, (name, how) in enumerate(self.steps):
            at = QPointF(cell * (i + 0.5), y)
            p.setPen(Qt.PenStyle.NoPen)
            if how == "unknown":
                p.setBrush(theme.solid[1])
                p.setPen(QPen(theme.soft, 1.6))
                p.drawEllipse(at, 5, 5)
            else:
                p.setBrush(AMBER if how == "bad" else GREEN)
                p.drawEllipse(at, 9 if how == "bad" else 6, 9 if how == "bad" else 6)
            if how == "bad":  # not by colour alone
                p.setPen(QColor("white"))
                p.setFont(font(13, QFont.Weight.Bold))
                p.drawText(QRectF(at.x() - 9, at.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, "!")
            p.setPen(theme.text if how == "bad" else theme.soft)
            p.setFont(font(12, QFont.Weight.DemiBold if how == "bad" else QFont.Weight.Medium))
            p.drawText(QRectF(cell * i, 25, cell, 18), Qt.AlignmentFlag.AlignCenter, name)


class Batteries(QWidget):
    NAMES = {"left": "Left", "right": "Right", "case": "Case", "both": "Battery"}

    def __init__(self, panel):
        super().__init__(panel)
        self.panel, self.levels, self.shown = panel, {}, {}
        self.setFixedHeight(46)

    def show_levels(self, levels):
        self.levels = levels
        self.setAccessibleName(", ".join(f"{self.NAMES[k]} {percent(v)}" for k, v in levels.items()))
        if levels.get("case", {}).get("old"):
            self.setToolTip("The case reports its level while an AirPod is in it with the lid open.")
        else:
            self.setToolTip("")
        self.update()

    def glide(self, dt):
        for k, v in self.levels.items():
            now, level = self.shown.get(k, 0.0), v["level"] or 0
            if abs(level - now) > 0.05:
                self.shown[k] = now + (level - now) * min(1.0, dt * 5)
                self.update()

    def paintEvent(self, event):
        order = [k for k in ("left", "right", "case", "both") if k in self.levels]
        if not order:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme, gap = self.panel.theme, 14
        cell = min(110.0, (self.width() - gap * (len(order) - 1)) / len(order))
        left = (self.width() - cell * len(order) - gap * (len(order) - 1)) / 2
        for i, key in enumerate(order):
            level, charging = self.levels[key]["level"], self.levels[key]["charging"]
            old, text = self.levels[key].get("old"), percent(self.levels[key])
            x = left + i * (cell + gap)
            p.setFont(font(12, QFont.Weight.Medium))
            p.setPen(theme.soft)
            row = QRectF(x, 4, cell, 18)
            p.drawText(row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.NAMES[key])
            p.setFont(font(13, QFont.Weight.DemiBold))
            p.setPen(theme.soft if old else theme.text)
            p.drawText(row, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
            if charging:
                width = p.fontMetrics().horizontalAdvance(text)
                self._bolt(p, x + cell - width - 9, 13)
            track = QRectF(x, 28, cell, 7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.fill)
            p.drawRoundedRect(track, 3.5, 3.5)
            if level is None:
                continue
            p.setOpacity(0.4 if old else 1.0)
            full = max(7.0, cell * self.shown.get(key, 0.0) / 100)
            p.setBrush(GREEN if charging or level > LOW else RED if level <= CRITICAL else AMBER)
            p.drawRoundedRect(QRectF(x, 28, full, 7), 3.5, 3.5)
            p.setOpacity(1.0)

    @staticmethod
    def _bolt(p, x, y):
        bolt = QPainterPath(QPointF(x + 1.5, y - 5.5))
        for dx, dy in ((-3, 1), (-0.3, 1), (-1.5, 5.5), (3, -1), (0.3, -1)):
            bolt.lineTo(x + dx, y + dy)
        bolt.closeSubpath()
        p.fillPath(bolt, GREEN)


class Panel(QWidget):
    """Draws the daemon's state. `client.call(method, ...)` acts on it."""

    def __init__(self, client, still=False):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags | Qt.WindowType.NoDropShadowWindowHint)
        self.client, self.still = client, still
        self.state = {"phase": "starting", "error": None}
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clear = has_compositor()
        self.margin = MARGIN if self.clear else 0
        self.backdrop = None
        self.theme = Theme(is_dark())
        self.scene = Scene()
        # AirPods Pro 3 and AirPods 4 have none; the link below switches.
        self.has_button = QSettings("air-pod-control", "window").value("case-button", False, type=bool)
        self.clock = QElapsedTimer()
        self.loop = 0.0
        self.peeking = False
        self.setWindowTitle("Air Pod Control")
        self.setFixedSize(WIDTH + 2 * self.margin, HEIGHT + 2 * self.margin)
        if self.clear:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.cross = Cross(self, "Close")
        self.cross.move(self.margin + WIDTH - 44, self.margin + 16)
        self.cross.clicked.connect(self.dismiss)
        self.bars = Bars(self, "Connection")
        self.bars.move(self.margin + 16, self.margin + 16)
        self.bars.clicked.connect(lambda: self.tune(not self.tuning))
        self.capsule = Capsule(self, "Microphone")
        self.capsule.move(self.margin + 50, self.margin + 16)
        self.capsule.clicked.connect(lambda: self.microphone(not self.on_mic))
        self.title = self._label(22, QFont.Weight.Bold)
        self.note = self._label(14)
        self.steps = [self._label(14), self._label(14)]
        self.hint = self._label(12)
        self.batteries = Batteries(self)
        self.journey = Journey(self)
        self.codecs = Modes(self, "Sound mode", CODEC_NAMES, CODEC_TIPS)
        self.codecs.picked.connect(lambda c: self.client.call("SetCodec", c))
        self.mics = Modes(self, "Microphone", {"airpods": "AirPods", "other": "Other"}, {"airpods": "Your AirPods", "other": "Another microphone"})
        self.mics.picked.connect(lambda m: self.client.call("SetMicrophone", m == "airpods"))
        self.meter = Meter(self)
        self.modes = Modes(self, "Noise control", MODE_NAMES, MODE_TIPS)
        self.modes.picked.connect(lambda m: self.client.call("SetNoiseMode", m))
        self.main, self.second, self.link = Button(self), Button(self, "plain"), Button(self, "link")
        self.actions = {}
        for b in (self.main, self.second, self.link):
            b.clicked.connect(lambda _=False, b=b: self.actions[b]())

        words = QVBoxLayout(self)
        m = self.margin
        words.setContentsMargins(m + 26, m + WORDS, m + 26, m + 18)
        words.setSpacing(6)
        words.addWidget(self.title)
        words.addWidget(self.note)
        for s in self.steps:
            words.addWidget(s)
        words.addWidget(self.hint)
        words.addWidget(self.batteries)
        words.addWidget(self.journey)
        words.addWidget(self.modes)
        words.addWidget(self.codecs)
        words.addWidget(self.meter)
        words.addWidget(self.mics)
        words.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.second)
        row.addWidget(self.main)
        words.addLayout(row)
        words.addWidget(self.link)

        self.ticker = QTimer(self)
        self.ticker.setTimerType(Qt.TimerType.PreciseTimer)
        self.ticker.setInterval(16)
        self.ticker.timeout.connect(self._tick)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.slide = QPropertyAnimation(self, b"pos", self)
        for a in (self.fade, self.slide):
            a.setDuration(0 if still else 240)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.finished.connect(self._faded)
        self.away = QTimer(self)
        self.away.setSingleShot(True)
        self.away.timeout.connect(self.dismiss)
        self.present(self.state)
        self.scene.jump()

    def _label(self, size, weight=QFont.Weight.Normal):
        label = QLabel(self)
        label.setFont(font(size, weight))
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        return label

    # -- words and buttons for each phase

    def present(self, state):
        before, self.state = self.state, state
        phase, error = state["phase"], state.get("error")
        device = state.get("device") or {}
        name, path = device.get("name", "AirPods"), device.get("path", "")
        call = self.client.call
        if phase != before["phase"]:
            self.loop = 0.0
        self.actions = {}
        note, hint, main, second, link, steps = "", "", None, None, None, []
        again = ("Look again", lambda: call("Scan", True))

        if phase == "starting":
            title, note = "One moment…", "Starting the background service."
        elif phase == "no-bluetooth":
            title, note = "No Bluetooth here", "Plug in a Bluetooth adapter and your AirPods can connect."
        elif phase == "off":
            title, note = "Bluetooth is off", "Turn it on to use your AirPods."
            main = ("Turn on Bluetooth", lambda: call("PowerOn"))
        elif phase == "setup":
            title = "Let’s connect your AirPods"
            nearby = state.get("nearby")
            if nearby and nearby != before.get("nearby") and nearby in models.BUTTON_CASES | models.TAP_CASES:
                self.has_button = nearby in models.BUTTON_CASES
            if self.has_button:
                do, other = "Hold the button on the back until the light flashes white", "My case has no button"
            else:
                do, other = "Double-tap the front of the case until the light flashes white", "My case has a button on the back"
            steps = ["Put both in the case and open the lid", do]
            if nearby:
                hint = f"I can see {nearby} nearby."
            link = (other, self._other_case)
            if not state.get("scanning"):
                main = again
            if state.get("paired"):
                second = ("Back", lambda: call("Scan", False))
        elif phase == "found":
            title, note = name, "Ready to connect to this computer."
            main = ("Connect", lambda: call("Connect", path))
        elif phase == "connecting":
            title, note = name, STEPS.get(state.get("step"), "Connecting…")
            second = ("Cancel", lambda: call("Disconnect"))
        elif phase == "ready":
            title, note = name, "Open the lid, or put them in, then connect."
            if state.get("case_open"):
                note = "Your case is open. Ready when you are."
            main = ("Connect", lambda: call("Connect", path))
            link = ("Set up different AirPods", lambda: call("Scan", True))
        else:
            title = name
            if state["routed"]:
                away = whereabouts(state.get("places", {}))
                note = f"{away}." if away else "Your sound is playing here."
                second = ("Use speakers", lambda: call("SetRouting", False))
            else:
                note = "Connected. Sound is playing somewhere else."
                main = ("Play sound here", lambda: call("SetRouting", True))
            link = ("Disconnect", lambda: call("Disconnect"))
            if state["routed"] and state.get("quality") == "call":
                note = f"{user_of_mic(state)} is using the microphone."
            elif state["routed"] and state.get("quality") == "telephone":
                note = "Playing, but only in telephone quality."
                if state.get("blocked"):
                    second, main = None, ("Get full quality", lambda: self._explain(True))

        self.tuning = self.tuning and phase == "connected" and not error
        self.bars.setVisible(phase == "connected" and not error)
        if self.tuning:
            title, note = "Connection", verdict(state)
            strength = (state.get("health") or {}).get("signal")
            mode = {"music": "music mode", "telephone": "telephone mode", "call": "telephone mode"}.get(state.get("quality"))
            hint = " · ".join(filter(None, [strength and f"{strength} signal", mode])).capitalize()
            second = ("Reconnect", lambda: call("Reconnect"))
            done = ("Done", lambda: self.tune(False))
            main, link = (("Get full quality", lambda: self._explain(True)), done) if state.get("blocked") else (done, None)

        mic = state.get("mic")
        self.on_mic = self.on_mic and phase == "connected" and not error and bool(mic)
        self.capsule.setVisible(phase == "connected" and not error and bool(mic))
        if self.on_mic:
            title = "Microphone"
            other = re.sub(r" (Analog|Digital) (Stereo|Mono).*", "", mic["other"] or "None")
            self.mics.names["other"] = other if len(other) <= 18 else other[:17] + "…"
            self.mics.tips["other"] = other
            main = None
            if self.testing:
                note = "I can hear you." if self.meter.heard else "Say something…"
                second = ("Stop", lambda: self._test(False))
            else:
                note = "Calls and recordings use your AirPods." if mic["on"] else "Calls and recordings use another microphone."
                hint = "Music stays in full quality until something listens." if mic["on"] else ""
                second = ("Test it", lambda: self._test(True))
            link = ("Done", lambda: self.microphone(False))
        elif self.testing:
            self._stop_test()

        self.explaining = self.explaining and phase == "connected" and bool(state.get("blocked"))
        if self.explaining:
            error = "bluealsa"
        if error and phase in ("setup", "off", "ready", "connected"):
            title, note = PROBLEMS.get(error, PROBLEMS["failed"])
            steps, hint = [], ""
            if phase == "setup":
                link = None  # it changes the steps, which are not showing
            if error == "bluealsa":
                main, second = ("Turn off BlueALSA", lambda: call("FreeAudio")), None
                if self.explaining:
                    link = ("Not now", lambda: self._explain(False))
            elif error == "stale":
                main = ("Set up again", lambda: (call("Forget", path), call("Scan", True)))
            elif phase in ("ready", "setup"):
                main = ("Try again", main[1] if main else lambda: call("Scan", True))

        self.title.setText(title)
        self._say(self.note, note)
        for label, text in zip(self.steps, steps or ["", ""]):
            self._say(label, text)
        follow = self.tuning and not error and state.get("quality") not in ("telephone", "call")
        self._say(self.hint, "" if follow else hint)  # no room for both
        live = phase == "connected" and not error and not self.tuning and not self.on_mic
        choices = state.get("codecs", []) if self.tuning and not error else []
        self.codecs.setVisible(len(choices) > 1)
        self.journey.setVisible(bool(follow))
        self.journey.show_steps(stages(state) if follow else [], (state.get("health") or {}).get("signal"))
        self.codecs.show_modes(choices, state.get("codec"))
        self.meter.setVisible(self.on_mic and self.testing)
        self.mics.setVisible(self.on_mic)
        self.mics.show_modes(["airpods", "other"] if self.on_mic else [], "airpods" if mic and mic["on"] else "other")
        self.batteries.setVisible(bool(live and state["battery"]))
        self.batteries.show_levels(state["battery"] if live else {})
        self.modes.setVisible(bool(live and state["modes"]))
        self.modes.show_modes(state["modes"] if live else [], state.get("mode"))
        for button, content in ((self.main, main), (self.second, second), (self.link, link)):
            button.setVisible(bool(content))
            if content:
                button.setText(content[0])
                self.actions[button] = content[1]
        self._recolor()
        self._aim()
        if self.still:
            self.scene.jump()
        self.update()

    explaining = tuning = on_mic = testing = False

    def microphone(self, on):
        """Turn to the microphone page, or back."""
        self.on_mic, self.tuning = on, False
        self.present(self.state)

    def _test(self, on):
        self.testing = on
        if on:
            self.meter.start()
        else:
            self._stop_test()
        self.present(self.state)

    def _stop_test(self):
        self.testing = False
        self.meter.stop()

    def tune(self, on):
        """Turn to the connection page, or back."""
        self.tuning, self.on_mic = on, False
        self.since_measured = 0.0
        if on:
            self.client.call("Measure")
        self.present(self.state)

    def _explain(self, on):
        self.explaining = on
        self.present(self.state)

    def _other_case(self):
        self.has_button = not self.has_button
        QSettings("air-pod-control", "window").setValue("case-button", self.has_button)
        self.loop = 0.0
        self.present(self.state)

    @staticmethod
    def _say(label, text):
        label.setText(text)
        label.setVisible(bool(text))

    _step_shown = None

    def _recolor(self):
        for label, color in ((self.title, self.theme.text), (self.note, self.theme.soft), (self.hint, self.theme.soft)):
            label.setStyleSheet(f"color: {color.name()}; background: transparent")
        self._step_shown = None

    # -- motion

    def _aim(self):
        """Where the drawing should be heading at this moment."""
        phase, t = self.state["phase"], self.loop
        pose = {}
        if phase in ("starting", "no-bluetooth", "off"):
            pose = {"dim": 1.0}
        elif phase == "setup":
            if self.state.get("error"):
                pose = {"open": 0.0}
            elif self.still:
                pose = {"open": 1.0, "led": 1.0}
            elif not self.has_button:
                # Lid opens, two quick taps on the front, light flashes.
                t %= 8.6
                touch = max(math.exp(-(((t - at) / 0.13) ** 2)) for at in (3.0, 3.5))
                pose = {
                    "open": float(0.9 < t < 7.9),
                    "tap": touch,
                    "led": (0.5 - 0.5 * math.cos((t - 4.3) * 2 * math.pi / 0.9)) if 4.3 < t < 7.9 else 0.0,
                }
                self.scene.now["tap"], self.scene.now["led"] = pose["tap"], pose["led"]
            else:
                # Lid opens, case turns, button is held, case turns back, light flashes.
                t %= 11.0
                pose = {
                    "open": float(0.9 < t < 10.3),
                    "flip": float(3.0 < t < 7.0),
                    "press": smooth((t - 4.0) / 2.6) if 4.0 < t < 7.0 else 0.0,
                    "led": (0.5 - 0.5 * math.cos((t - 7.6) * 2 * math.pi / 0.9)) if 7.6 < t < 10.3 else 0.0,
                }
                self.scene.now["press"], self.scene.now["led"] = pose["press"], pose["led"]
            self._light_step(0 if t < (3.0 if self.has_button else 2.5) else 1)
        elif phase == "found":
            pose = {"open": 1.0, "led": 0.8 + 0.2 * math.sin(t * 4), "waves": 0.6}
        elif phase == "connecting":
            pose = {"open": 1.0, "rise": 0.55, "waves": 1.0}
        elif phase == "ready":
            pose = {"open": 0.0 if self.state.get("error") else 1.0}
        elif phase == "connected":
            pose = {"open": 1.0, "rise": 1.0, "case": 0.0, "music": float(self.state["routed"])}
            for side, place in self.state.get("places", {}).items():
                pose[side] = Scene.PRESENCE.get(place, 1.0)
        self.scene.aim(**pose)

    def _light_step(self, active):
        if self.still:
            active = None
        if self._step_shown == (active,):
            return
        self._step_shown = (active,)
        for i, label in enumerate(self.steps):
            color = self.theme.text if active in (i, None) else self.theme.soft
            label.setStyleSheet(f"color: {color.name()}; background: transparent")

    def _tick(self):
        dt = min(0.05, self.clock.restart() / 1000)
        self.loop += dt
        # Full rate while things change; half is plenty for gentle bobbing.
        pace = 16 if self.loop < 2.0 or self.state["phase"] == "setup" else 33
        if self.ticker.interval() != pace:
            self.ticker.setInterval(pace)
        self._aim()
        self.scene.step(dt)
        self.modes.glide(dt)
        self.codecs.glide(dt)
        self.mics.glide(dt)
        if self.testing and self.meter.heard and self.note.text() != "I can hear you.":
            self.present(self.state)
        self.batteries.glide(dt)
        if self.tuning:
            self.since_measured += dt
            if self.since_measured > 3:
                self.since_measured = 0.0
                self.client.call("Measure")
        self.update(self.margin, self.margin, WIDTH, WORDS + 70)  # the ripples reach past the title

    # -- opening and closing

    def reveal(self, anchor, peek=False):
        """Open near `anchor`. A peek takes no focus and leaves by itself."""
        self.theme = Theme(is_dark())
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        area, m = screen.availableGeometry(), self.margin
        x = min(max(anchor.x() - WIDTH // 2, area.left() + 10), area.right() - WIDTH - 10)
        below = anchor.y() < screen.geometry().center().y()
        # Clear of the icon, on desktops that reserve no room for their panel.
        y = max(area.top() + 10, anchor.y() + 22) if below else min(area.bottom() - 10, anchor.y() - 22) - HEIGHT
        spot = QPoint(x - m, y - m)
        if not self.isVisible():
            self.backdrop = self._frost(screen, QPoint(x, y))
            self.setWindowOpacity(0.0)
            self.move(spot + QPoint(0, -12 if below else 12))
        self.peeking = peek
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, peek)
        self.present(self.state)
        self.clock.start()
        self.ticker.start()
        self.show()
        if peek:
            self.away.start(5000)
        else:
            self.away.stop()
            self.raise_()
            self.activateWindow()
            self.setFocus()  # not the first button: no ring until Tab is used
        self._run(1.0, spot)

    def dismiss(self):
        if self.isVisible():
            self.away.stop()
            self.tuning = self.on_mic = False
            self._stop_test()
            self._run(0.0, self.pos())
            if self.state.get("scanning"):
                self.client.call("Scan", False)

    def _run(self, opacity, spot):
        for a, end in ((self.fade, opacity), (self.slide, spot)):
            a.stop()
            a.setEndValue(end)
            a.start()

    def _faded(self):
        if self.fade.endValue() == 0.0:
            self.ticker.stop()
            self.hide()

    def _frost(self, screen, at):
        """What is behind the window, blurred. X11 only: Wayland does not let
        programs see the screen, and there the window is simply opaque."""
        if not self.clear or QGuiApplication.platformName() != "xcb":
            return None
        origin = screen.geometry().topLeft()
        shot = screen.grabWindow(0, at.x() - origin.x(), at.y() - origin.y(), WIDTH, HEIGHT)
        if shot.isNull():
            return None
        image = shot.toImage()
        ways = (Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        for w, h in ((87, 125), (22, 31), (9, 13), (22, 31), (87, 125), (WIDTH, HEIGHT)):
            image = image.scaled(w, h, *ways)
        image.setDevicePixelRatio(1.0)
        return image.convertToFormat(QImage.Format.Format_RGB32)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isVisible():
            if self.isActiveWindow():
                self.away.stop()
                self.peeking = False
            # Setting up means looking away from the screen, so stay put then.
            elif not self.peeking and self.state["phase"] in ("ready", "connected", "off", "no-bluetooth"):
                self.dismiss()

    def enterEvent(self, event):
        self.away.stop()

    def leaveEvent(self, event):
        if self.peeking:
            self.away.start(2500)

    def mousePressEvent(self, event):
        # The shadow is part of the window, so a click there lands here though
        # it was meant for whatever is underneath, often the icon itself.
        card = QRectF(self.margin, self.margin, WIDTH, HEIGHT)
        if not card.contains(event.position()):
            self.dismiss()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()

    def closeEvent(self, event):
        event.ignore()
        self.dismiss()

    # -- the glass

    def paintEvent(self, event):
        dpr = self.devicePixelRatioF()
        key = (self.theme, self.backdrop, dpr)
        if self._glass_key != key:
            self._glass_key, self._glass = key, self._draw_glass(dpr)
        p = QPainter(self)
        p.drawPixmap(0, 0, self._glass)
        p.setClipRect(QRectF(self.margin, self.margin, WIDTH, HEIGHT))
        self.scene.paint(p, ART + QPointF(self.margin, self.margin), dpr, self.still)

    _glass_key = _glass = None

    def _draw_glass(self, dpr):
        """The card and its shadow. Kept, since only the scene moves."""
        glass = QPixmap(self.size() * dpr)
        glass.setDevicePixelRatio(dpr)
        glass.fill(QColor(0, 0, 0, 0) if self.clear else self.theme.solid[1])
        p = QPainter(glass)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.margin, self.margin, WIDTH, HEIGHT)
        shape = QPainterPath()
        shape.addRoundedRect(box, RADIUS, RADIUS)
        if self.clear:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(MARGIN - 6, 0, -1):  # a soft shadow, in rings
                p.setBrush(rgba(10, 14, 30, 0.022 * (1 - i / (MARGIN - 5)) ** 2))
                p.drawRoundedRect(box.adjusted(-i, -i + 5, i, i + 5), RADIUS + i, RADIUS + i)
        p.save()
        p.setClipPath(shape)
        if self.backdrop is not None:
            p.drawImage(box.topLeft(), self.backdrop)
        p.fillRect(box, _vertical(box, *(self.theme.tint if self.backdrop is not None else self.theme.solid)))
        p.restore()
        dark = self.theme.dark
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(rgba(0, 0, 0, 0.55) if dark else rgba(30, 38, 60, 0.13), 1))
        p.drawPath(shape)
        rim = QPainterPath()
        rim.addRoundedRect(box.adjusted(1.2, 1.2, -1.2, -1.2), RADIUS - 1.2, RADIUS - 1.2)
        top, low = (0.34, 0.07) if dark else (1.0, 0.45)
        p.setPen(QPen(_vertical(box, rgba(255, 255, 255, top), rgba(255, 255, 255, low)), 1.4))
        p.drawPath(rim)
        p.end()
        return glass


def _vertical(box, top, bottom):
    g = QLinearGradient(box.topLeft(), box.bottomLeft())
    g.setColorAt(0, top)
    g.setColorAt(1, bottom)
    return QBrush(g)
