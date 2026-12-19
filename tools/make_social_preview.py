"""Make the GitHub social preview image (1280 x 640) in docs/social-preview.png."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "social-preview.png"
W, H = 1280, 640

BG = (10, 12, 16)
CARD = (19, 22, 28)
ACCENT = (77, 163, 255)
ACCENT2 = (95, 211, 196)
TEXT = (233, 237, 245)
MUTED = (138, 147, 163)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    names = ("segoeuib.ttf" if bold else "segoeui.ttf", "arialbd.ttf" if bold else "arial.ttf")
    for name in names:
        path = Path("C:/Windows/Fonts") / name
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def main() -> None:
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    # Soft bands and a warning-coloured accent.
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(10 + 5 * t), int(12 + 8 * t), int(16 + 12 * t)))
    draw.ellipse((880, -220, 1480, 380), fill=(15, 28, 46))
    draw.ellipse((1010, 320, 1380, 690), fill=(17, 38, 50))
    draw.rounded_rectangle((56, 56, 64, H - 56), radius=4, fill=ACCENT)
    draw.rounded_rectangle((80, 180, 88, 260), radius=4, fill=ACCENT2)

    logo = ROOT / "assets" / "logo.png"
    if logo.exists():
        icon = Image.open(logo).convert("RGBA")
        icon.thumbnail((176, 176))
        img.paste(icon, (112, 84), icon)

    draw.text((112, 286), "Weather Alert Monitor", font=font(72, True), fill=TEXT)
    draw.text((116, 388), "Free Windows weather alerts. No account. No API key.",
              font=font(30), fill=TEXT)
    draw.text((116, 440), "Official warnings, radar, forecast, health data and a weather diary.",
              font=font(24), fill=MUTED)

    # Play badge with a short trailer line.
    draw.ellipse((116, 512, 172, 568), fill=(220, 48, 48))
    draw.polygon([(136, 526), (136, 554), (160, 540)], fill=(255, 255, 255))
    draw.text((190, 520), "Watch the trailer on YouTube", font=font(26, True), fill=TEXT)
    draw.text((190, 554), "github.com/MeltdownCore/weather-alert-monitor", font=font(20), fill=MUTED)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, format="PNG", optimize=True)
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
