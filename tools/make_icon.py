"""Generate the app icon and a small logo with Pillow (keeps the .exe small)."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)

SIZE = 512


def rounded_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def build() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    # background gradient
    grad = Image.new("RGB", (SIZE, SIZE))
    d = ImageDraw.Draw(grad)
    top, bottom = (23, 58, 102), (8, 13, 26)
    for y in range(SIZE):
        t = y / (SIZE - 1)
        d.line((0, y, SIZE, y), fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    # soft glow
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for i in range(30, 0, -1):
        r = SIZE * 0.42 * i / 30
        a = int(12 * (1 - i / 30) ** 1.4)
        gd.ellipse((SIZE * 0.32 - r, SIZE * 0.34 - r, SIZE * 0.32 + r, SIZE * 0.34 + r),
                   fill=(64, 150, 235, a))
    grad = Image.alpha_composite(grad.convert("RGBA"), glow).convert("RGB")
    img.paste(grad, (0, 0), rounded_mask(SIZE, int(SIZE * 0.23)))

    d = ImageDraw.Draw(img)
    cx, cy = SIZE * 0.44, SIZE * 0.42
    # radar rings
    for i, frac in enumerate((1.0, 0.68, 0.36)):
        r = SIZE * 0.32 * frac
        width = max(2, int(SIZE * 0.016))
        d.arc((cx - r, cy - r, cx + r, cy + r), start=28, end=332,
              fill=(90, 170, 245, 255), width=width)
    # sweep wedge
    sweep = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sweep)
    r = SIZE * 0.32
    sd.pieslice((cx - r, cy - r, cx + r, cy + r), start=-58, end=12, fill=(77, 163, 255, 70))
    sd.pieslice((cx - r, cy - r, cx + r, cy + r), start=-8, end=4, fill=(150, 214, 255, 170))
    img = Image.alpha_composite(img, sweep)
    d = ImageDraw.Draw(img)
    # sweep line
    ang = math.radians(-28)
    d.line((cx, cy, cx + math.cos(ang) * r, cy + math.sin(ang) * r), fill=(210, 240, 255, 255),
           width=max(3, int(SIZE * 0.012)))
    # blip dots
    for a_deg, dist, rad in ((-52, 0.78, 7), (148, 0.55, 5), (64, 0.34, 4)):
        a = math.radians(a_deg)
        x, y = cx + math.cos(a) * r * dist, cy + math.sin(a) * r * dist
        rr = rad * SIZE / 512 * 1.6
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(255, 214, 102, 255))
    d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(255, 255, 255, 255))

    # cloud
    cloud = (236, 244, 255, 255)
    base_y = SIZE * 0.66
    d.ellipse((SIZE * 0.24, base_y - 52, SIZE * 0.42, base_y + 26), fill=cloud)
    d.ellipse((SIZE * 0.32, base_y - 78, SIZE * 0.54, base_y + 22), fill=cloud)
    d.ellipse((SIZE * 0.46, base_y - 50, SIZE * 0.64, base_y + 26), fill=cloud)
    d.rounded_rectangle((SIZE * 0.27, base_y - 8, SIZE * 0.62, base_y + 30), radius=16, fill=cloud)
    # bolt
    bolt = [(SIZE * 0.47, base_y + 12), (SIZE * 0.40, base_y + 62), (SIZE * 0.475, base_y + 60),
            (SIZE * 0.44, base_y + 104), (SIZE * 0.56, base_y + 44), (SIZE * 0.485, base_y + 46)]
    d.polygon(bolt, fill=(255, 196, 64, 255))
    return img


def main():
    icon = build()
    icon.save(ASSETS / "logo.png")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon.save(ASSETS / "icon.ico", sizes=sizes)
    print("wrote", ASSETS / "icon.ico", (ASSETS / "icon.ico").stat().st_size, "bytes")
    print("wrote", ASSETS / "logo.png", (ASSETS / "logo.png").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
