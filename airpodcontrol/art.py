"""The case and the buds, drawn from paths, gradients and soft shadows.

Nothing here is a photograph or a traced product image. Each part is rendered
once at the screen's density, then moved around by Scene.
"""

import math
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PyQt6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

BLUE = QColor("#0a84ff")
GREEN = QColor("#30d158")
AMBER = QColor("#ff9f0a")
RED = QColor("#ff3b30")

W, LID, BODY = 164.0, 44.0, 84.0  # the closed case; y = 0 is the seam
DIP = 6.0  # how far the front edge curves down
LID_TALL = 1.32  # an open lid shows its depth as well


def rgba(r, g, b, a):
    c = QColor(int(r), int(g), int(b))
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def clamp(x):
    return max(0.0, min(1.0, x))


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def _blur(image, radius):
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(image))
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    box = QRectF(0, 0, image.width(), image.height())
    scene.render(p, box, box)
    p.end()
    return out


class Part:
    """A picture of one object, positioned in the object's own coordinates."""

    def __init__(self, box, dpr):
        self.box, self.dpr = box, dpr
        self.image = self._blank()

    def _blank(self):
        image = QImage(
            math.ceil(self.box.width() * self.dpr),
            math.ceil(self.box.height() * self.dpr),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(0)
        return image

    def _painter(self, image):
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.dpr, self.dpr)
        p.translate(-self.box.topLeft())
        return p

    def fill(self, path, brush):
        p = self._painter(self.image)
        p.fillPath(path, QBrush(brush))
        p.end()
        return self

    def glow(self, path, color, blur, dx=0.0, dy=0.0, clip=None):
        """The shape, blurred: a cast shadow, or a highlight when clipped."""
        layer = self._blank()
        p = self._painter(layer)
        p.translate(dx, dy)
        p.fillPath(path, color)
        p.end()
        return self._lay(_blur(layer, blur * self.dpr), clip)

    def inset(self, path, color, blur, dx=0.0, dy=0.0):
        """Shade the inside of the shape's edge. This is what makes it round."""
        around = QPainterPath()
        around.addRect(self.box.adjusted(-60, -60, 60, 60))
        layer = self._blank()
        p = self._painter(layer)
        p.translate(dx, dy)
        p.fillPath(around.subtracted(path), color)
        p.end()
        return self._lay(_blur(layer, blur * self.dpr), path)

    def _lay(self, layer, clip):
        p = self._painter(self.image)
        if clip is not None:
            # Clip with an antialiased mask; a clip path would leave jagged edges.
            mask = self._blank()
            m = self._painter(mask)
            m.fillPath(clip, QColor("white"))
            m.setWorldTransform(QTransform())
            m.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            m.drawImage(0, 0, layer)
            m.end()
            layer = mask
        p.setWorldTransform(QTransform())
        p.drawImage(0, 0, layer)
        p.end()
        return self

    def done(self):
        self.pixmap = QPixmap.fromImage(self.image)
        self.pixmap.setDevicePixelRatio(self.dpr)
        return self

    def draw(self, p):
        p.drawPixmap(self.box.topLeft(), self.pixmap)


def _linear(y0, y1, *stops):
    g = QLinearGradient(0, y0, 0, y1)
    for at, color in stops:
        g.setColorAt(at, QColor(color))
    return g


def _silhouette(lid=1.0):
    """The whole case, its lid stretched by `lid`."""
    top, r, k = -LID * lid, 56.0, 0.46
    h = W / 2
    rt = min(r, LID * lid)
    path = QPainterPath(QPointF(-h, 0))
    path.cubicTo(-h, -rt * (1 - k), -h + r * k * 0.7, top, -h + r, top)
    path.lineTo(h - r, top)
    path.cubicTo(h - r * k * 0.7, top, h, -rt * (1 - k), h, 0)
    path.lineTo(h, BODY - r)
    path.cubicTo(h, BODY - r * k * 0.7, h - r * k * 0.7, BODY, h - r, BODY)
    path.lineTo(-h + r, BODY)
    path.cubicTo(-h + r * k * 0.7, BODY, -h, BODY - r * k * 0.7, -h, BODY - r)
    path.closeSubpath()
    return path


def _below(dip):
    """Everything under the seam, whose front edge curves down by `dip`."""
    path = QPainterPath(QPointF(-W, 0))
    path.lineTo(-W / 2, 0)
    path.quadTo(0, dip * 2, W / 2, 0)
    path.lineTo(W, 0)
    path.lineTo(W, 200)
    path.lineTo(-W, 200)
    path.closeSubpath()
    return path


def _above(dip):
    """Everything over that curve."""
    path = QPainterPath(QPointF(-W, -200))
    path.lineTo(-W, 0)
    path.lineTo(-W / 2, 0)
    path.quadTo(0, dip * 2, W / 2, 0)
    path.lineTo(W, 0)
    path.lineTo(W, -200)
    path.closeSubpath()
    return path


def _bud_path():
    path = QPainterPath(QPointF(-8.5, 50))
    path.cubicTo(-8.5, 61, 8.5, 61, 8.5, 50)
    path.lineTo(9, 20)
    path.cubicTo(9.5, 11, 15, 9, 21, 5)
    path.cubicTo(33, -3, 34, -18, 27, -28)
    path.cubicTo(19, -39, 2, -41, -8, -33)
    path.cubicTo(-17, -26, -16, -12, -11, -1)
    path.cubicTo(-9, 5, -8.5, 10, -8.5, 20)
    path.closeSubpath()
    return path


def _oval(x, y, rx, ry, angle=0.0):
    path = QPainterPath()
    path.addEllipse(QPointF(0, 0), rx, ry)
    return QTransform().translate(x, y).rotate(angle).map(path)


WHITE = ((0.0, "#ffffff"), (0.45, "#f8f9fb"), (1.0, "#e3e6ec"))


@lru_cache(maxsize=8)
def parts(dpr):
    box = QRectF(-W / 2 - 46, -LID * LID_TALL - 40, W + 92, BODY + LID * LID_TALL + 90)
    made = {}

    body = _silhouette().intersected(_below(DIP))
    part = Part(box, dpr).fill(body, _linear(0, BODY, *WHITE))
    part.inset(body, rgba(88, 98, 122, 0.55), 26, 0, -9)
    part.inset(body, rgba(120, 130, 155, 0.30), 9, 0, -2)
    part.inset(body, rgba(255, 255, 255, 1.0), 5, 0, 3)
    sheen = _oval(-20, 26, 44, 13, -4)
    part.glow(sheen, rgba(255, 255, 255, 0.9), 22, clip=body)
    made["body"] = part.done()

    lid = _silhouette(LID_TALL).intersected(_above(DIP * LID_TALL + 2))
    part = Part(box, dpr).fill(lid, _linear(-LID * LID_TALL, 0, *WHITE))
    part.inset(lid, rgba(88, 98, 122, 0.42), 20, 0, 0)
    part.inset(lid, rgba(255, 255, 255, 1.0), 5, 0, 4)
    part.glow(_oval(-22, -LID * 0.92, 40, 8, -3), rgba(255, 255, 255, 0.95), 14, clip=lid)
    made["lid"] = part.done()

    # The inside of the lid, seen once it tips back.
    t = QTransform().translate(0, 0).scale(0.925, 0.89)
    inner = t.map(_silhouette(LID_TALL).intersected(_above(0)))
    part = Part(box, dpr).fill(inner, _linear(-LID * LID_TALL, 0, (0, "#eceef3"), (0.6, "#dcdfe7"), (1, "#b9bec9")))
    part.inset(inner, rgba(70, 78, 100, 0.62), 15, 0, 5)
    for side in (-1, 1):  # hollows for the heads
        hollow = _oval(side * 33, -16, 27, 24)
        part.glow(hollow, rgba(92, 100, 122, 0.34), 10, clip=inner)
    made["inner"] = part.done()

    well = _oval(0, 1.5, W / 2 - 4, DIP + 1.5)
    part = Part(box, dpr).fill(well, _linear(-DIP, DIP * 2, (0, "#a8aebb"), (1, "#d5d9e1")))
    part.inset(well, rgba(40, 46, 62, 0.5), 7, 0, 3)
    made["well"] = part.done()

    # The back: a metal hinge and a flush button.
    hinge = QPainterPath()
    hinge.addRoundedRect(QRectF(-34, -3.5, 68, 9), 4.5, 4.5)
    part = Part(box, dpr).fill(hinge, _linear(-3.5, 5.5, (0, "#f4f5f8"), (0.4, "#c3c8d2"), (0.6, "#aab0bd"), (1, "#e6e8ed")))
    part.inset(hinge, rgba(70, 78, 98, 0.45), 2.5)
    button = _oval(0, 38, 11, 11)
    part.glow(button, rgba(255, 255, 255, 1), 3, 0, 1.2)
    part.fill(button, _linear(27, 49, (0, "#e4e7ed"), (1, "#fafbfc")))
    part.inset(button, rgba(80, 90, 114, 0.5), 5, 0, 1.5)
    made["back"] = part.done()

    ground = _oval(0, BODY + 2, W * 0.43, 9)
    made["ground"] = Part(box, dpr).glow(ground, rgba(22, 30, 54, 0.42), 24, 0, 6).done()

    bud = _bud_path()
    small = QRectF(-44, -62, 108, 146)
    part = Part(small, dpr * 1.5)
    part.glow(bud, rgba(24, 32, 58, 0.26), 15, 0, 9)
    tip = _oval(31, -14, 10.5, 15.5, 24)
    part.fill(tip, _linear(-30, 2, (0, "#f2f3f6"), (1, "#ccd1da")))
    part.inset(tip, rgba(70, 80, 104, 0.6), 9, -2.5, -2)
    part.glow(_oval(38, -14, 3.4, 8, 24), rgba(70, 78, 98, 0.5), 4, clip=tip)
    part.glow(bud, rgba(50, 60, 86, 0.42), 5, 2.5, 1.5, clip=tip)
    part.fill(bud, _linear(-38, 58, (0, "#ffffff"), (0.5, "#f7f8fa"), (1, "#eceef2")))
    part.inset(bud, rgba(84, 95, 122, 0.62), 15, -4.5, -5)
    part.inset(bud, rgba(120, 130, 155, 0.26), 5, -1.5, -1)
    part.inset(bud, rgba(255, 255, 255, 1), 4, 2, 2)
    part.glow(_oval(1, -26, 12, 6, -18), rgba(255, 255, 255, 1), 9, clip=bud)
    vent = _oval(-6.5, -13, 3.0, 8.6, 9)
    part.glow(vent, rgba(255, 255, 255, 0.9), 2, 0.8, 0.8)
    part.fill(vent, _linear(-22, -4, (0, "#23262e"), (1, "#4a4f5b")))
    part.inset(vent, rgba(0, 0, 0, 0.7), 2.5, 0.6, 1)
    band = QPainterPath()
    band.addRect(-12, 47.5, 24, 2.4)
    part.fill(band.intersected(bud), rgba(120, 128, 146, 0.42))
    made["bud"] = part.done()
    return made


class Scene:
    """What to draw now. Every value glides to its target, so any state can
    follow any other without a jump."""

    REST = {
        "open": 0.0,  # lid
        "flip": 0.0,  # 1 shows the back
        "rise": 0.0,  # buds leave the case
        "case": 1.0,  # case opacity
        "press": 0.0,  # finger on the button
        "tap": 0.0,  # finger on the front
        "led": 0.0,
        "waves": 0.0,  # searching or connecting
        "music": 0.0,  # sound is playing
        "dim": 0.0,
        "left": 1.0,  # how present each bud is: worn, out, or in the case
        "right": 1.0,
    }
    PRESENCE = {"ear": 1.0, "out": 0.42, "case": 0.12}

    def __init__(self):
        self.now = dict(self.REST)
        self.speed = dict.fromkeys(self.REST, 0.0)
        self.goal = dict(self.REST)
        self.time = 0.0

    def aim(self, **goal):
        self.goal = {**self.REST, **goal}

    def jump(self):
        self.now = dict(self.goal)
        self.speed = dict.fromkeys(self.REST, 0.0)

    def step(self, dt):
        self.time += dt
        for _ in range(2):
            for k, goal in self.goal.items():
                stiff, damp = (60.0, 12.5) if k in ("open", "rise") else (70.0, 16.7)
                self.speed[k] += ((goal - self.now[k]) * stiff - self.speed[k] * damp) * dt / 2
                self.now[k] += self.speed[k] * dt / 2

    def paint(self, p, center, dpr, still=False):
        n, t = self.now, 0.0 if still else self.time
        art = parts(dpr)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(center)
        rise = n["rise"]
        self._waves(p, clamp(n["waves"]), t)
        self._music(p, clamp(n["music"]), t)

        alpha = clamp(n["case"]) * (1 - 0.45 * clamp(n["dim"]))
        if alpha > 0.01:
            p.save()
            p.translate(0, 34 * (1 - clamp(n["case"])))
            p.setOpacity(alpha)
            art["ground"].draw(p)
            nudge = 1 - 0.018 * clamp(n["tap"])  # it gives a little when tapped
            p.scale(nudge, nudge)
            turn = math.cos(math.pi * n["flip"])
            # Edge on, the case is still about a third as deep as it is wide.
            p.scale(math.copysign(math.hypot(turn, 0.34 * math.sin(math.pi * n["flip"])), turn), 1)
            if turn >= 0:
                self._front(p, art, n)
            else:
                p.scale(-1, 1)
                self._rear(p, art, n)
            p.restore()
        if rise > 0.02:
            self._buds(p, art, rise, t, n["left"], n["right"])
        p.restore()

    def _lid(self, p, art, stretch):
        p.save()
        p.scale(1, stretch / LID_TALL)
        art["lid"].draw(p)
        p.restore()

    def _front(self, p, art, n):
        lift = n["open"]
        self._lid(p, art, 1 + (LID_TALL - 1) * lift)
        if lift > 0.01:
            # The lip travels up the lid as it tips back, uncovering the inside.
            height = (LID * LID_TALL + 12) * smooth(lift * 1.05)
            p.save()
            bow = 9 * math.sin(math.pi * clamp(lift))
            lip = QPainterPath(QPointF(-W / 2, -height + bow))
            lip.quadTo(0, -height - bow, W / 2, -height + bow)
            lip.lineTo(W / 2, DIP + 4)
            lip.lineTo(-W / 2, DIP + 4)
            lip.closeSubpath()
            p.setClipPath(lip, Qt.ClipOperation.IntersectClip)
            art["inner"].draw(p)
            art["well"].draw(p)
            if n["rise"] <= 0.02:
                self._buds(p, art, 0.0, 0.0)
            p.restore()
        art["body"].draw(p)
        if lift < 0.5:  # the closed seam
            seam = QPainterPath(QPointF(-W / 2 + 0.6, 0))
            seam.quadTo(0, DIP * 2, W / 2 - 0.6, 0)
            p.setPen(QPen(rgba(96, 106, 130, 0.55 * (1 - 2 * max(0.0, lift))), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(seam)
        self._led(p, clamp(n["led"]))
        tap = clamp(n["tap"])
        if tap > 0.01:
            spot = QPointF(0, 34)
            g = QRadialGradient(spot, 25)
            g.setColorAt(0, rgba(10, 132, 255, 0.62 * tap))
            g.setColorAt(0.55, rgba(10, 132, 255, 0.36 * tap))
            g.setColorAt(1, rgba(10, 132, 255, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(spot, 25, 25)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(rgba(10, 132, 255, 0.85 * tap), 2.6))
            r = 32 - 14 * tap
            p.drawEllipse(spot, r, r)

    def _rear(self, p, art, n):
        self._lid(p, art, 1 + (LID_TALL - 1) * n["open"])
        art["body"].draw(p)
        art["back"].draw(p)
        press = clamp(n["press"])
        if press > 0.01:
            spot = QPointF(0, 38)
            ring = QRectF(-21, 17, 42, 42)
            g = QRadialGradient(spot, 20)
            g.setColorAt(0, rgba(10, 132, 255, 0.42 * press))
            g.setColorAt(0.6, rgba(10, 132, 255, 0.22 * press))
            g.setColorAt(1, rgba(10, 132, 255, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(spot, 20, 20)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(rgba(10, 132, 255, 0.16), 3.4))
            p.drawEllipse(ring)
            p.setPen(QPen(BLUE, 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring, 90 * 16, -int(360 * 16 * press))

    @staticmethod
    def _led(p, on):
        at = QPointF(0, 34)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rgba(150, 158, 174, 0.55))
        p.drawEllipse(at, 2.6, 2.6)
        if on > 0.01:
            # White light on a white case only reads with a cool halo round it.
            g = QRadialGradient(at, 17)
            g.setColorAt(0, rgba(120, 190, 255, 0.85 * on))
            g.setColorAt(0.35, rgba(120, 190, 255, 0.35 * on))
            g.setColorAt(1, rgba(120, 190, 255, 0))
            p.setBrush(g)
            p.drawEllipse(at, 17, 17)
            p.setBrush(rgba(255, 255, 255, on))
            p.drawEllipse(at, 3.4, 3.4)

    @staticmethod
    def _buds(p, art, rise, t, left=1.0, right=1.0):
        for side, here in ((-1, clamp(left)), (1, clamp(right))):
            p.save()
            p.setOpacity(p.opacity() * here)
            p.translate(0, 16 * (1 - here))
            bob = math.sin(t * 1.7 + side * 0.7) * 3.2 * smooth(rise)
            x = side * (33 + 32 * rise)
            y = 6 - 74 * math.sin(math.pi * clamp(rise)) * 0.35 + bob
            size = 0.74 + 0.56 * rise
            p.translate(x, y)
            p.rotate(side * (5 * rise + math.sin(t * 1.1 + side) * 1.4 * smooth(rise)))
            p.scale(-side * size, size)
            art["bud"].draw(p)
            p.restore()

    @staticmethod
    def _waves(p, amount, t):
        if amount < 0.01:
            return
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            phase = (t / 2.6 + i / 3) % 1.0
            r = 58 + 100 * phase
            a = amount * 0.20 * math.sin(math.pi * phase)
            g = QRadialGradient(QPointF(0, 10), r)
            g.setColorAt(0.55, rgba(10, 132, 255, 0))
            g.setColorAt(0.93, rgba(10, 132, 255, a))
            g.setColorAt(1, rgba(10, 132, 255, 0))
            p.setBrush(g)
            p.drawEllipse(QPointF(0, 10), r, r)

    @staticmethod
    def _music(p, amount, t):
        """Soft bars either side, moving like a level meter."""
        if amount < 0.01:
            return
        for side in (-1, 1):
            for i in range(4):
                beat = 0.5 + 0.5 * math.sin(t * (3.1 + i * 0.7) + i * 1.9 + side * 0.4)
                h = (9 + 25 * beat) * (1 - i * 0.17)
                x = side * (112 + i * 9)
                p.setPen(QPen(rgba(10, 132, 255, amount * (0.75 - i * 0.17)), 4, cap=Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x, 6 - h / 2), QPointF(x, 6 + h / 2))


def tray_icon(connected, size=64, badge=None, left="ear", right="ear"):
    """A pair of buds that reads on a light panel and on a dark one, with a dot
    when connected or a battery when one is "low" or "critical"."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)
    bud = _bud_path()
    for side, place in ((-1, left), (1, right)):
        # Out: faded. In the case: only a trace, so the gap reads as a gap.
        p.setOpacity({"ear": 1.0, "out": 0.4, "case": 0.12}.get(place, 1.0) if connected else 0.72)
        shape = QTransform().translate(32 + side * 9.5, 26.5).scale(side * 0.6, 0.6).map(bud)
        p.setPen(QPen(rgba(20, 24, 34, 0.55), 3.4, join=Qt.PenJoinStyle.RoundJoin))
        p.drawPath(shape)
        p.fillPath(shape, _linear(2, 62, (0, "#ffffff"), (1, "#dfe3ea")))
        vent = QTransform().translate(32 + side * 9.5, 26.5).scale(side * 0.6, 0.6).map(_oval(-1, -17, 4, 9, 9))
        p.fillPath(vent, rgba(40, 46, 58, 0.8))
    p.setOpacity(1)
    if connected and badge:
        # A shape as well as a colour, for those who cannot tell the colours apart.
        color = RED if badge == "critical" else AMBER
        shell = QPainterPath()
        shell.addRoundedRect(QRectF(27, 40, 31, 21), 6, 6)
        shell.addRoundedRect(QRectF(57, 46, 6, 9), 2, 2)
        p.setPen(QPen(rgba(20, 24, 34, 0.85), 3))
        p.setBrush(QColor("white"))
        p.drawPath(shell.simplified())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(31, 44, 8 if badge == "critical" else 13, 13), 2.5, 2.5)
    elif connected:
        p.setPen(QPen(rgba(20, 24, 34, 0.5), 2))
        p.setBrush(GREEN)
        p.drawEllipse(QPointF(53, 53), 8, 8)
    p.end()
    return QPixmap.fromImage(image)


def tray_case(lid, size=64):
    """The case with its lid open from 0 to 1 and both buds looking out."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)
    edge = QPen(rgba(20, 24, 34, 0.55), 3.4, join=Qt.PenJoinStyle.RoundJoin)

    def piece(path, top, bottom, light="#ffffff", dark="#dfe3ea"):
        p.setPen(edge)
        p.drawPath(path)
        p.fillPath(path, _linear(top, bottom, (0, light), (1, dark)))

    def slab(top, bottom, above, below):
        path = QPainterPath(QPointF(7, top + above))
        path.quadTo(7, top, 7 + above, top)
        path.lineTo(57 - above, top)
        path.quadTo(57, top, 57, top + above)
        path.lineTo(57, bottom - below)
        path.quadTo(57, bottom, 57 - below, bottom)
        path.lineTo(7 + below, bottom)
        path.quadTo(7, bottom, 7, bottom - below)
        path.closeSubpath()
        return path

    # The lid tips back on its hinge, so it rises and looks shallower.
    piece(slab(16 - 12 * lid, 32 - 17 * lid, 11 - 4 * lid, 2), 4, 32, "#f4f6fa", "#c9ced8")
    if lid > 0.05:
        p.save()
        p.setClipRect(QRectF(0, 0, 64, 34))
        for side in (-1, 1):
            head = QPainterPath()
            head.addEllipse(QPointF(32 + side * 11, 34 - 7 * lid), 8, 8)
            piece(head, 18, 36)
        p.restore()
    piece(slab(32, 60, 3, 13), 32, 60)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(GREEN)
    p.drawEllipse(QPointF(32, 43), 3.6, 3.6)
    p.end()
    return QPixmap.fromImage(image)
