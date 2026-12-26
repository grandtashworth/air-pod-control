"""Draw every state of the window: python3 tests/shots.py outdir"""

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
MODES = ["off", "transparency", "adaptive", "cancel"]
SHOTS = {
    "setup-lid": ({"phase": "setup", "scanning": True, "device": None, "paired": 0}, 2.5),
    "setup-button": ({"phase": "setup", "scanning": True, "device": None, "paired": 0, "nearby": "AirPods Pro 2"}, 6.0),
    "setup-tap": ({"phase": "setup", "scanning": True, "device": None, "paired": 0}, 3.05),
    "setup-light": ({"phase": "setup", "scanning": True, "device": None, "paired": 1}, 4.75),
    "found": ({"phase": "found", "scanning": True}, 1.5),
    "connecting": ({"phase": "connecting", "step": "sound"}, 1.5),
    "connected": ({"phase": "connected", "battery": LEVELS, "modes": MODES, "mode": "adaptive", "routed": True}, 3),
    "telephone": ({"phase": "connected", "battery": LEVELS, "modes": MODES, "mode": "off", "routed": True,
                   "quality": "telephone", "blocked": True}, 3),
    "elsewhere": ({"phase": "connected", "battery": {"both": {"level": 70, "charging": False}}}, 3),
    "ready": ({"phase": "ready"}, 2),
    "off": ({"phase": "off", "device": None}, 1),
    "bluealsa": ({"phase": "connected", "error": "bluealsa"}, 2),
    "unreachable": ({"phase": "ready", "error": "unreachable"}, 2),
    "no-support": ({"phase": "ready", "error": "no-support"}, 2),
}


class Quiet:
    def call(self, *args):
        pass


def shoot(extra, seconds, dark):
    panel = Panel(Quiet())
    panel.theme = Theme(dark)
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
        sheet = QImage(w * 7, h * 2, QImage.Format.Format_RGB32)
        sheet.fill(QColor("#3c4a68" if dark else "#b9c8e6"))
        p = QPainter(sheet)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for i, picture in enumerate(pictures):
            p.drawPixmap(QRectF(i % 7 * w, i // 7 * h, w, h), QPixmap(picture), QRectF(picture.rect()))
        p.end()
        sheet.save(f"{out}/sheet-{'dark' if dark else 'light'}.png")
