"""Make docs/demo.gif, the picture in the README: python3 tests/demo.py
Needs ffmpeg."""

import os
import subprocess
import sys
import tempfile

from shots import BASE, LEVELS, MODES, Quiet  # sets up an offscreen display
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PyQt6.QtWidgets import QApplication

from airpodcontrol.panel import Panel, Theme

FPS = 25
LIVE = {"battery": LEVELS, "modes": MODES, "mode": "adaptive"}
STORY = [
    (8.8, {"phase": "setup", "scanning": True, "device": None, "paired": 0}),
    (1.8, {"phase": "found", "scanning": True}),
    (1.8, {"phase": "connecting", "step": "pairing"}),
    (2.4, {"phase": "connected", **LIVE, "routed": True}),
    (1.4, {"phase": "connected", **LIVE, "mode": "cancel", "routed": True}),
]

app = QApplication(sys.argv)
panel = Panel(Quiet())
panel.theme = Theme(False)
panel.show()
panel.setFocus()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "demo.gif")
with tempfile.TemporaryDirectory() as frames:
    n = 0
    for seconds, extra in STORY:
        panel.present({**BASE, **extra})
        for _ in range(int(seconds * FPS)):
            for _ in range(2):
                panel.loop += 0.5 / FPS
                panel._aim()
                panel.scene.step(0.5 / FPS)
            panel.modes.glide(1 / FPS)
            panel.batteries.glide(1 / FPS)
            picture = panel.grab()
            frame = QImage(picture.size(), QImage.Format.Format_RGB32)
            g = QLinearGradient(QPointF(0, 0), QPointF(picture.width(), picture.height()))
            g.setColorAt(0, QColor("#cfe0f7"))
            g.setColorAt(1, QColor("#dcd6f2"))
            p = QPainter(frame)
            p.fillRect(frame.rect(), g)
            picture.setDevicePixelRatio(1)
            p.drawPixmap(0, 0, picture)
            p.end()
            frame.save(f"{frames}/{n:04}.jpg", quality=97)
            n += 1
    look = "scale=408:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-r", str(FPS), "-i", f"{frames}/%04d.jpg", "-vf", look, out])
