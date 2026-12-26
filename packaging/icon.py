"""Draw the application icon: python3 packaging/icon.py"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication

from airpodcontrol.art import Scene, rgba

app = QApplication(sys.argv)
image = QImage(1024, 1024, QImage.Format.Format_ARGB32_Premultiplied)
image.fill(0)
p = QPainter(image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
box = QRectF(64, 64, 896, 896)
tile = QPainterPath()
tile.addRoundedRect(box, 206, 206)
g = QLinearGradient(box.topLeft(), box.bottomLeft())
g.setColorAt(0, QColor("#7cc4ff"))
g.setColorAt(1, QColor("#1f6fe5"))
p.fillPath(tile, g)
p.setPen(QPen(rgba(255, 255, 255, 0.45), 6))
p.drawPath(tile.simplified())
p.scale(4.1, 4.1)
s = Scene()
s.aim(rise=1.0, case=0.0)
s.jump()
s.paint(p, QPointF(1024 / 8.2, 1024 / 8.2 - 8), 5.0, still=True)
p.end()
os.makedirs(f"{ROOT}/packaging/icons", exist_ok=True)
for size in (48, 128, 256):
    small = image.scaled(size, size, transformMode=Qt.TransformationMode.SmoothTransformation)
    small.save(f"{ROOT}/packaging/icons/{size}.png")
