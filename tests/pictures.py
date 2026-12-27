"""Draw the pictures for the project page into docs/, light and dark:

    python3 tests/pictures.py           # everything
    python3 tests/pictures.py header    # or only: header, windows, icons, demo

Needs the Inter font, cwebp and img2webp. It all comes from the application's own
artwork and windows, so run it again when those change."""

import base64
import math
import os
import subprocess
import sys
import tempfile

from shots import BASE, LEVELS, MIC, MODES, TUNED, WORN, Quiet, shoot  # sets up an offscreen display
from PyQt6.QtCore import QBuffer, QIODevice, Qt
from PyQt6.QtGui import QFont, QFontDatabase, QImage, QPainterPath
from PyQt6.QtWidgets import QApplication

from airpodcontrol.art import parts, tray_case, tray_icon
from airpodcontrol.panel import Panel, Theme

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
LIVE = {"battery": LEVELS, "modes": MODES, "mode": "adaptive"}
FPS = 16
STORY = [
    (7.0, {"phase": "setup", "scanning": True, "device": None, "paired": 0}),
    (1.8, {"phase": "found", "scanning": True}),
    (1.8, {"phase": "connecting", "step": "pairing"}),
    (2.6, {"phase": "connected", **LIVE, "routed": True}),
    (1.8, {"phase": "connected", **LIVE, "mode": "cancel", "routed": True}),
]
WINDOWS = {
    "battery": {"phase": "connected", "battery": WORN, "modes": MODES, "mode": "cancel", "routed": True},
    "connection": {**TUNED, "quality": "music", "codecs": ["sbc", "sbcxq"], "codec": "sbc",
                   "health": {**TUNED["health"], "full": 9, "queue": 1.0}},
    "microphone": {**MIC, "page": "on_mic", "testing": True},
}  # fmt: skip
ICONS = {
    "connected": (True,),
    "one-out": (True, None, "out", "ear"),
    "low": (True, "low"),
    "critical": (True, "critical"),
}


def outline(text, size, weight, x, y, spacing=0.0, middle=True):
    """Text as an SVG path: a picture on GitHub cannot bring its own font."""
    font = QFont("Inter Display")
    font.setPixelSize(size)
    font.setWeight(weight)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    path.translate(x - (path.boundingRect().center().x() if middle else 0), y)
    out, i = [], 0
    while i < path.elementCount():
        e = path.elementAt(i)
        if e.type == QPainterPath.ElementType.CurveToElement:
            a, b = path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{e.x:.1f} {e.y:.1f} {a.x:.1f} {a.y:.1f} {b.x:.1f} {b.y:.1f}")
            i += 3
        else:
            out.append(f"{'M' if e.isMoveTo() else 'L'}{e.x:.1f} {e.y:.1f}")
            i += 1
    return "".join(out)


def header(dark):
    # On a background of its own: GitHub's theme and the desktop's can differ, and
    # GitHub picks the picture by the desktop's.
    bud = parts(2.0)["bud"]
    store = QBuffer()
    store.open(QIODevice.OpenModeFlag.WriteOnly)
    bud.image.save(store, "PNG")
    picture = base64.b64encode(bytes(store.data())).decode()
    box = bud.box
    bars = []
    for side in (-1, 1):
        for i in range(28):
            far = i / 27
            tall = (26 + 84 * abs(math.sin(i * 1.27 + 0.6) * math.cos(i * 0.41))) * (1 - far) ** 0.55 + 6
            bars.append(
                f'<rect x="{640 + side * (178 + i * 16.4) - 3:.1f}" y="{316 - tall / 2:.1f}" width="6" height="{tall:.1f}" rx="3" '
                f'opacity="{0.95 * (1 - far) ** 1.2 + 0.05:.2f}" style="animation-duration:{0.72 + (i * 7 % 5) * 0.11:.2f}s;animation-delay:{i * 0.07 - 4:.2f}s"/>'
            )
    pods = "".join(
        f'<g class="pod" style="animation-delay:{-1.3 * (side > 0):.1f}s"><image transform="translate({640 + side * 82} 304) rotate({side * 5}) scale({-side * 1.75} 1.75)" '
        f'x="{box.x()}" y="{box.y()}" width="{box.width()}" height="{box.height()}" href="data:image/png;base64,{picture}"/></g>'
        for side in (-1, 1)
    )
    title = outline("AirPods, at home on Linux", 76, QFont.Weight.DemiBold, 640, 118, -1.6)
    line = outline("Click the icon, follow the picture, and your sound moves over.", 27, QFont.Weight.Normal, 640, 170)
    with open(f"{DOCS}/header-{'dark' if dark else 'light'}.svg", "w") as f:
        f.write(f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 460" role="img" aria-label="AirPods, at home on Linux. Click the icon, follow the picture, and your sound moves over.">
<style>
rect{{fill:#0a84ff;transform-box:fill-box;transform-origin:center;animation:beat 1s ease-in-out infinite alternate}}
.pod{{animation:float 3.7s ease-in-out infinite alternate}}
@keyframes beat{{from{{transform:scaleY(.22)}}to{{transform:scaleY(1)}}}}
@keyframes float{{from{{transform:translateY(-5px)}}to{{transform:translateY(5px)}}}}
@media (prefers-reduced-motion:reduce){{rect,.pod{{animation:none}}}}
</style>
<defs><linearGradient id="g" x2=".35" y2="1"><stop stop-color="{'#2b3140' if dark else '#fbfdff'}"/><stop offset="1" stop-color="{'#161a24' if dark else '#d9e5f7'}"/></linearGradient></defs>
<path d="M32 0H1248a32 32 0 0 1 32 32V428a32 32 0 0 1-32 32H32a32 32 0 0 1-32-32V32A32 32 0 0 1 32 0Z" fill="url(#g)"/>
<path fill="{'#f0f3f8' if dark else '#1c1f26'}" d="{title}"/>
<path fill="{'#9da7b5' if dark else '#59636e'}" d="{line}"/>
{''.join(bars)}
{pods}
</svg>
""")


def button(name, text, width):
    words = outline(text, 22, QFont.Weight.DemiBold, 62, 36, middle=False)
    with open(f"{DOCS}/{name}.svg", "w") as f:
        f.write(f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 56" role="img" aria-label="{text}">
<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="#2b8fff"/><stop offset="1" stop-color="#0068d6"/></linearGradient></defs>
<rect width="{width}" height="56" rx="28" fill="url(#g)"/>
<path d="M36 17v17m-7-7 7 7 7-7M27 40h18" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
<path fill="#fff" d="{words}"/>
</svg>
""")


def webp(image, name, width):
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        image.save(f.name)
        subprocess.check_call(["cwebp", "-quiet", "-q", "90", "-alpha_q", "100", "-m", "6", "-resize", str(width), "0", f.name, "-o", f"{DOCS}/{name}.webp"])


def animate(frames, name, ms, quality):
    # Every frame whole (kmax 1): built on earlier ones, soft glows turn blocky.
    subprocess.check_call(["img2webp", "-loop", "0", "-kmin", "0", "-kmax", "1", "-lossy", "-q", str(quality), "-m", "4", "-d", str(ms), *frames, "-o", f"{DOCS}/{name}.webp"], stdout=subprocess.DEVNULL)


def icons():
    for name, look in ICONS.items():
        tray_icon(look[0], 96, *look[1:]).save(f"{DOCS}/icon-{name}.png")
    with tempfile.TemporaryDirectory() as d:
        frames = []
        for i in range(44):  # shut, lifting, open, and down again
            lid = min(1, max(0, (i - 6) / 11)) - min(1, max(0, (i - 34) / 6))
            frames.append(f"{d}/{i:02}.png")
            tray_case(lid, 96).save(frames[-1])
        animate(frames, "icon-case", 50, 90)


def demo(dark):
    panel = Panel(Quiet())
    panel.theme = Theme(dark)
    panel.show()
    panel.setFocus()
    with tempfile.TemporaryDirectory(dir=os.environ.get("FRAMES")) as d:
        frames = []
        for seconds, extra in STORY:
            panel.present({**BASE, **extra})
            for _ in range(int(seconds * FPS)):
                for _ in range(3):
                    panel.loop += 1 / 3 / FPS
                    panel._aim()
                    panel.scene.step(1 / 3 / FPS)
                panel.modes.glide(1 / FPS)
                panel.batteries.glide(1 / FPS)
                picture = panel.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
                picture.setDevicePixelRatio(1)
                frames.append(f"{d}/{len(frames):04}.png")
                picture.scaledToWidth(560, Qt.TransformationMode.SmoothTransformation).save(frames[-1], None, 80)
        animate(frames, f"demo-{'dark' if dark else 'light'}", 1000 // FPS, 72)
    panel.hide()


app = QApplication(sys.argv)
wanted = sys.argv[1:] or ["header", "windows", "icons", "demo"]
if "header" in wanted:
    if "Inter Display" not in QFontDatabase.families():
        sys.exit("Install the Inter font first (fonts-inter)")
    button("get-deb", "Debian and Ubuntu", 288)
    button("get-rpm", "Fedora", 170)
if "icons" in wanted:
    icons()
for dark in (False, True):
    if "header" in wanted:
        header(dark)
    if "windows" in wanted:
        for name, extra in WINDOWS.items():
            webp(shoot(extra, 3, dark), f"{name}-{'dark' if dark else 'light'}", 560)
    if "demo" in wanted:
        demo(dark)
