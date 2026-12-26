"""Draw every state of the window: python3 tests/shots.py outdir"""

import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "2"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from airpodcontrol.panel import Panel, Theme

DEVICE = {"path": "/x", "name": "Sam’s AirPods Pro", "model": "AirPods Pro 2"}
BASE = {"error": None, "device": DEVICE, "paired": 1, "scanning": False, "nearby": None, "battery": {}, "modes": [],
        "mode": None, "routed": False, "step": None}  # fmt: skip
LEVELS = {"left": {"level": 86, "charging": False}, "right": {"level": 17, "charging": False}, "case": {"level": 64, "charging": True}}
WORN = {"left": {"level": 95, "charging": False}, "right": {"level": 95, "charging": False},
        "case": {"level": 64, "charging": False, "old": True}}  # fmt: skip
MODES = ["off", "transparency", "adaptive", "cancel"]
TUNED = {"phase": "connected", "routed": True, "tuning": True, "health": {"signal": "strong", "late": 0, "gaps": 0, "full": 0, "queue": 0.1, "playing": True}}
MIC = {"phase": "connected", "routed": True, "quality": "music",
       "mic": {"on": True, "other": "Webcam C930e Analog Stereo", "app": None}}  # fmt: skip
SHOTS = {
    "setup-lid": ({"phase": "setup", "scanning": True, "device": None, "paired": 0}, 2.5),
    "setup-button": ({"phase": "setup", "scanning": True, "device": None, "paired": 0, "nearby": "AirPods Pro 2"}, 6.0),
    "setup-tap": ({"phase": "setup", "scanning": True, "device": None, "paired": 0}, 3.05),
    "setup-light": ({"phase": "setup", "scanning": True, "device": None, "paired": 1}, 4.75),
    "found": ({"phase": "found", "scanning": True}, 1.5),
    "connecting": ({"phase": "connecting", "step": "sound"}, 1.5),
    "connected": ({"phase": "connected", "battery": LEVELS, "modes": MODES, "mode": "adaptive", "routed": True}, 3),
    "worn": ({"phase": "connected", "battery": WORN, "modes": MODES, "mode": "cancel", "routed": True}, 3),
    "worn-new": ({"phase": "connected", "battery": {**WORN, "case": {"level": None, "charging": False, "old": True}},
                  "modes": MODES, "mode": "cancel", "routed": True}, 3),
    "mic": ({**MIC, "page": "on_mic"}, 3),
    "mic-test": ({**MIC, "page": "on_mic", "testing": True}, 3),
    "mic-used": ({**MIC, "battery": LEVELS, "modes": MODES, "mode": "off", "quality": "call",
                  "mic": {"on": True, "other": "Webcam C930e", "app": "Google Chrome"}}, 3),
    "one-out": ({"phase": "connected", "battery": WORN, "modes": MODES, "mode": "transparency", "routed": True,
                 "places": {"left": "out", "right": "ear"}}, 3),
    "telephone": ({"phase": "connected", "battery": LEVELS, "modes": MODES, "mode": "off", "routed": True,
                   "quality": "telephone", "blocked": True}, 3),
    "tune-telephone": ({**TUNED, "quality": "telephone", "blocked": True}, 3),
    "tune-music": ({**TUNED, "quality": "music", "codecs": ["sbc", "aac", "sbcxq"], "codec": "sbcxq"}, 3),
    "tune-player": ({**TUNED, "quality": "music", "health": {**TUNED["health"], "gaps": 6}}, 3),
    "tune-radio": ({**TUNED, "quality": "music", "codecs": ["sbc", "sbcxq"], "codec": "sbc",
                    "health": {**TUNED["health"], "full": 9, "queue": 1.0}}, 3),
    "tune-idle": ({**TUNED, "quality": "music", "health": {**TUNED["health"], "playing": False}}, 3),
    "elsewhere": ({"phase": "connected", "battery": {"both": {"level": 70, "charging": False}}}, 3),
    "ready": ({"phase": "ready"}, 2),
    "case-open": ({"phase": "ready", "case_open": True}, 2),
    "off": ({"phase": "off", "device": None}, 1),
    "bluealsa": ({"phase": "connected", "error": "bluealsa"}, 2),
    "unreachable": ({"phase": "ready", "error": "unreachable"}, 2),
    "no-support": ({"phase": "ready", "error": "no-support"}, 2),
}


class Quiet:
    def call(self, *args):
        pass


def turn_to(panel, extra):
    panel.tuning, panel.on_mic, panel.testing = extra.get("tuning", False), "page" in extra, extra.get("testing", False)
    for i in range(41 if panel.testing else 0):  # pretend speech; the real one listens
        panel.meter.add(1 + abs(math.sin(i * 0.9) * math.sin(i * 0.23)) ** 1.5 * 22000)


def shoot(extra, seconds, dark):
    panel = Panel(Quiet())
    panel.theme = Theme(dark)
    turn_to(panel, extra)
    panel.present({**BASE, **extra})
    panel.show()
    panel.setFocus()
    for _ in range(int(seconds * 60)):
        panel.loop += 1 / 60
        panel._aim()
        panel.scene.step(1 / 60)
        panel.modes.glide(1 / 60)
        panel.batteries.glide(1 / 60)
    QApplication.processEvents()
    image = panel.grab()
    panel.hide()
    return image


if __name__ == "__main__":
    app = QApplication(sys.argv)
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for dark in (False, True):
        pictures = []
        for name, (extra, seconds) in SHOTS.items():
            picture = shoot(extra, seconds, dark)
            picture.save(f"{out}/{name}-{'dark' if dark else 'light'}.png")
            pictures.append(picture)
        w, h = pictures[0].width() // 2, pictures[0].height() // 2
        sheet = QImage(w * 12, h * 2, QImage.Format.Format_RGB32)
        sheet.fill(QColor("#3c4a68" if dark else "#b9c8e6"))
        p = QPainter(sheet)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for i, picture in enumerate(pictures):
            p.drawPixmap(QRectF(i % 12 * w, i // 12 * h, w, h), QPixmap(picture), QRectF(picture.rect()))
        p.end()
        sheet.save(f"{out}/sheet-{'dark' if dark else 'light'}.png")
