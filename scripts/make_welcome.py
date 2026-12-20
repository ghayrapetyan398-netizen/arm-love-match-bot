"""Generates app/assets/welcome.jpg (1280x720). Run: python scripts/make_welcome.py"""
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
OUT = Path(__file__).resolve().parent.parent / "app/assets/welcome.jpg"
SANS = "/usr/share/fonts/truetype/sand-box/google/Noto Sans/NotoSans-VariableFont_wdth,wght.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path, size, weight=None):
    f = ImageFont.truetype(path, size)
    if weight:
        try:
            f.set_variation_by_axes([100, weight])
        except Exception:
            pass
    return f


def heart(draw, cx, cy, s, fill):
    pts = []
    for i in range(120):
        t = 2 * math.pi * i / 120
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 16, cy - y * s / 16))
    draw.polygon(pts, fill=fill)


# diagonal gradient pink -> purple
base = Image.new("RGB", (W, H))
px = base.load()
c1, c2, c3 = (255, 94, 160), (196, 69, 214), (98, 52, 196)
for y in range(H):
    for x in range(W):
        t = (x / W * 0.6 + y / H * 0.4)
        a, b, k = (c1, c2, t / 0.5) if t < 0.5 else (c2, c3, (t - 0.5) / 0.5)
        px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))

random.seed(7)
layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(layer)
for _ in range(38):
    heart(d, random.randint(0, W), random.randint(0, H), random.randint(12, 60),
          (255, 255, 255, random.randint(25, 70)))
layer = layer.filter(ImageFilter.GaussianBlur(1.2))
img = Image.alpha_composite(base.convert("RGBA"), layer)

# glowing big heart
glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
heart(ImageDraw.Draw(glow), W // 2, 205, 120, (255, 255, 255, 140))
img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(28)))
d = ImageDraw.Draw(img)
heart(d, W // 2, 205, 105, (255, 40, 110, 255))
heart(d, W // 2 - 30, 180, 28, (255, 140, 180, 255))   # highlight

def centered(text, y, f, fill, shadow=True):
    w = d.textlength(text, font=f)
    if shadow:
        d.text(((W - w) / 2 + 3, y + 4), text, font=f, fill=(60, 20, 90, 120))
    d.text(((W - w) / 2, y), text, font=f, fill=fill)

centered("Знакомства Армения", 360, font(BOLD, 84), (255, 255, 255, 255))
centered("Найди свою половинку прямо в Telegram", 472, font("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40), (255, 240, 248, 255), shadow=False)
centered("❤  Анкеты  ·  Взаимные симпатии  ·  Общение  ❤", 560, font(BOLD, 30), (255, 255, 255, 220), shadow=False)
centered("18+", 640, font(BOLD, 26), (255, 255, 255, 170), shadow=False)
OUT.parent.mkdir(parents=True, exist_ok=True)
img.convert("RGB").save(OUT, quality=90)
print(OUT, OUT.stat().st_size)
