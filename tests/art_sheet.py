"""Draw the scene's main poses to a PNG: python3 tests/art_sheet.py out.png"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from airpodcontrol.art import Scene, tray_icon

app = QApplication(sys.argv)
poses = [
    {}, {"open": 0.4}, {"open": 1.0}, {"open": 1, "led": 1},
    {"open": 1, "flip": 0.7}, {"open": 1, "flip": 1, "press": 0.7},
    {"open": 1, "rise": 0.5, "waves": 1}, {"rise": 1, "case": 0, "music": 1},
]  # fmt: skip
w, h = 340, 280
sheet = QImage(w * 4 * 2, h * 2 * 2, QImage.Format.Format_RGB32)
p = QPainter(sheet)
p.scale(2, 2)
for i, pose in enumerate(poses):
    x, y = i % 4 * w, i // 4 * h
    p.setClipRect(QRectF(x, y, w, h))
    p.fillRect(QRectF(x, y, w, h), QColor("#f3f4f7" if i % 3 else "#2a2b30"))
    s = Scene()
    s.aim(**pose)
    s.jump()
    s.time = 0.8
    s.paint(p, QPointF(x + w / 2, y + 130), 2.0)
p.setClipping(False)
for i, look in enumerate(((False, None), (True, None), (True, "low"), (True, "critical"), (True, None, "out"), (True, None, "ear", "case"), (True, "low", "out"))):
    for x in (8, w + 8):
        p.drawPixmap(x + i * 40, 8, 32, 32, tray_icon(look[0], 64, *look[1:]))
        p.drawPixmap(x + i * 40, 46, 11, 11, tray_icon(look[0], 22, *look[1:]))  # life size
p.end()
sheet.save(sys.argv[1])
