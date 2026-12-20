"""Crisp vector icons, rendered with PIL at 5x and downsampled.

Drawing at high resolution and scaling down with LANCZOS gives clean edges on
any Windows scale factor.  Every icon is cached, so redraws are cheap.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageTk

_SS = 5              # supersampling factor
_PAD = 2             # padding in final pixels (for stroke overhang)
_CACHE: dict = {}
_CACHE_MAX = 600


# ------------------------------------------------------------------ primitives
def _line(d, pts, color, w, closed=False):
    pts = [(float(x), float(y)) for x, y in pts]
    if closed:
        pts = pts + [pts[0]]
    d.line(pts, fill=color, width=w, joint="curve")
    r = w / 2.0
    ends = (pts[0], pts[-1])
    for x, y in ends:
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _dot(d, x, y, r, color):
    d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _arc(d, cx, cy, r, start, end, color, w):
    d.arc((cx - r, cy - r, cx + r, cy + r), start, end, fill=color, width=w)


def _poly(d, pts, color, w, fill=False):
    if fill:
        d.polygon([(float(x), float(y)) for x, y in pts], fill=color)
    else:
        _line(d, pts, color, w, closed=True)


# ------------------------------------------------------------------ icons
def _dashboard(d, cx, cy, s, w, c):
    gap = 0.14 * s
    a, b = 0.42 * s, 0.42 * s
    for i, (x, y) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        x0 = cx + x * a - a
        y0 = cy + y * b - b
        box = (x0 + (gap if x > 0 else 0), y0 + (gap if y > 0 else 0),
               x0 + 2 * a - (gap if x < 0 else 0), y0 + 2 * b - (gap if y < 0 else 0))
        if i == 0:
            d.rectangle(box, fill=c)
        else:
            d.rectangle(box, outline=c, width=w)


def _radar(d, cx, cy, s, w, c):
    for radius in (0.92 * s, 0.60 * s, 0.30 * s):
        _arc(d, cx, cy, radius, 40, 320, c, w)
    ang = math.radians(-48)
    _line(d, [(cx, cy), (cx + 0.78 * s * math.cos(ang), cy + 0.78 * s * math.sin(ang))], c, w)
    _dot(d, cx, cy, max(1.6, w * 0.9), c)


def _forecast(d, cx, cy, s, w, c):
    base = cy + 0.85 * s
    for i, h in enumerate((0.40, 0.78, 0.58)):
        x = cx - 0.62 * s + i * 0.62 * s
        d.rectangle((x, base - 1.7 * s * h, x + 0.30 * s, base), fill=c)
    _line(d, [(cx - 0.9 * s, base + 0.02 * s), (cx + 0.9 * s, base + 0.02 * s)], c, w)


def _bell(d, cx, cy, s, w, c):
    r = 0.60 * s
    top = cy - 0.10 * s
    pts = [(cx - 0.86 * s, cy + 0.42 * s), (cx - 0.62 * s, cy + 0.24 * s)]
    pts += [(cx + r * math.cos(math.radians(a)), top + r * math.sin(math.radians(a)))
            for a in range(170, 371, 10)]
    pts += [(cx + 0.62 * s, cy + 0.24 * s), (cx + 0.86 * s, cy + 0.42 * s)]
    _line(d, pts, c, w, closed=True)
    _arc(d, cx, cy + 0.46 * s, 0.30 * s, 15, 165, c, w)


def _settings(d, cx, cy, s, w, c):
    knob = max(2.2, w * 1.5)
    for i, y in enumerate((-0.6, 0.0, 0.6)):
        _line(d, [(cx - 0.9 * s, cy + y * s), (cx + 0.9 * s, cy + y * s)], c, w)
        kx = (cx - 0.25 * s, cx + 0.45 * s, cx - 0.55 * s)[i]
        ky = cy + y * s
        d.rectangle((kx - knob, ky - knob, kx + knob, ky + knob), fill=c)


def _doc(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.68 * s, cy - 0.92 * s), (cx + 0.34 * s, cy - 0.92 * s),
              (cx + 0.68 * s, cy - 0.56 * s), (cx + 0.68 * s, cy + 0.92 * s),
              (cx - 0.68 * s, cy + 0.92 * s)], c, w, closed=True)
    _line(d, [(cx + 0.34 * s, cy - 0.92 * s), (cx + 0.34 * s, cy - 0.56 * s),
              (cx + 0.68 * s, cy - 0.56 * s)], c, max(1, w - 1))
    for i in range(3):
        y = cy - 0.18 * s + i * 0.34 * s
        _line(d, [(cx - 0.40 * s, y), (cx + 0.40 * s - (0.18 * s if i == 2 else 0), y)], c, w)


def _refresh(d, cx, cy, s, w, c):
    r = 0.78 * s
    _arc(d, cx, cy, r, 40, 330, c, w)
    a = math.radians(40)
    tip = (cx + r * math.cos(a), cy + r * math.sin(a))
    _line(d, [(tip[0] - 0.34 * s, tip[1] - 0.10 * s), tip, (tip[0] - 0.04 * s, tip[1] - 0.42 * s)], c, w)


def _search(d, cx, cy, s, w, c):
    r = 0.52 * s
    d.ellipse((cx - 0.18 * s - r, cy - 0.18 * s - r, cx - 0.18 * s + r, cy - 0.18 * s + r),
              outline=c, width=w)
    _line(d, [(cx + 0.22 * s, cy + 0.22 * s), (cx + 0.78 * s, cy + 0.78 * s)], c, w)


def _pin(d, cx, cy, s, w, c):
    r = 0.44 * s
    top = cy - 0.14 * s
    pts = [(cx + r * math.cos(math.radians(a)), top + r * math.sin(math.radians(a)))
           for a in range(150, 391, 12)]
    pts += [(cx, cy + 0.95 * s)]
    _line(d, pts, c, w, closed=True)
    _arc(d, cx, top, 0.15 * s, 0, 360, c, max(1, w - 1))


def _speaker(d, cx, cy, s, w, c):
    _poly(d, [(cx - 0.86 * s, cy - 0.26 * s), (cx - 0.40 * s, cy - 0.26 * s),
              (cx + 0.02 * s, cy - 0.66 * s), (cx + 0.02 * s, cy + 0.66 * s),
              (cx - 0.40 * s, cy + 0.26 * s), (cx - 0.86 * s, cy + 0.26 * s)], c, w, fill=True)


def _sound(d, cx, cy, s, w, c):
    _speaker(d, cx - 0.08 * s, cy, s * 0.94, w, c)
    _arc(d, cx - 0.02 * s, cy, 0.48 * s, -52, 52, c, w)
    _arc(d, cx - 0.02 * s, cy, 0.80 * s, -52, 52, c, w)


def _mute(d, cx, cy, s, w, c):
    _speaker(d, cx - 0.10 * s, cy, s * 0.90, w, c)
    _line(d, [(cx + 0.38 * s, cy - 0.30 * s), (cx + 0.84 * s, cy + 0.30 * s)], c, w)
    _line(d, [(cx + 0.84 * s, cy - 0.30 * s), (cx + 0.38 * s, cy + 0.30 * s)], c, w)


def _x(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.58 * s, cy - 0.58 * s), (cx + 0.58 * s, cy + 0.58 * s)], c, w)
    _line(d, [(cx + 0.58 * s, cy - 0.58 * s), (cx - 0.58 * s, cy + 0.58 * s)], c, w)


def _play(d, cx, cy, s, w, c):
    d.polygon([(cx - 0.42 * s, cy - 0.66 * s), (cx + 0.66 * s, cy),
               (cx - 0.42 * s, cy + 0.66 * s)], fill=c)


def _pause(d, cx, cy, s, w, c):
    d.rectangle((cx - 0.52 * s, cy - 0.62 * s, cx - 0.14 * s, cy + 0.62 * s), fill=c)
    d.rectangle((cx + 0.14 * s, cy - 0.62 * s, cx + 0.52 * s, cy + 0.62 * s), fill=c)


def _plus(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.58 * s, cy), (cx + 0.58 * s, cy)], c, w)
    _line(d, [(cx, cy - 0.58 * s), (cx, cy + 0.58 * s)], c, w)


def _minus(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.58 * s, cy), (cx + 0.58 * s, cy)], c, w)


def _check(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.58 * s, cy + 0.02 * s), (cx - 0.10 * s, cy + 0.50 * s),
              (cx + 0.62 * s, cy - 0.52 * s)], c, w)


def _arrow(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.66 * s, cy), (cx + 0.56 * s, cy)], c, w)
    _line(d, [(cx + 0.10 * s, cy - 0.46 * s), (cx + 0.56 * s, cy),
              (cx + 0.10 * s, cy + 0.46 * s)], c, w)


def _sun(d, cx, cy, s, w, c):
    _dot(d, cx, cy, 0.34 * s, c)
    for i in range(8):
        a = math.radians(i * 45)
        _line(d, [(cx + math.cos(a) * 0.58 * s, cy + math.sin(a) * 0.58 * s),
                  (cx + math.cos(a) * 0.92 * s, cy + math.sin(a) * 0.92 * s)], c, w)


def _wind(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.9 * s, cy - 0.42 * s), (cx + 0.35 * s, cy - 0.42 * s)], c, w)
    _arc(d, cx + 0.35 * s, cy - 0.62 * s, 0.20 * s, 90, 330, c, w)
    _line(d, [(cx - 0.9 * s, cy + 0.04 * s), (cx + 0.62 * s, cy + 0.04 * s)], c, w)
    _arc(d, cx + 0.62 * s, cy - 0.16 * s, 0.20 * s, 90, 330, c, w)
    _line(d, [(cx - 0.9 * s, cy + 0.50 * s), (cx + 0.05 * s, cy + 0.50 * s)], c, w)


def _shield(d, cx, cy, s, w, c):
    _line(d, [(cx, cy - 0.94 * s), (cx + 0.80 * s, cy - 0.66 * s),
              (cx + 0.70 * s, cy + 0.28 * s), (cx, cy + 0.94 * s),
              (cx - 0.70 * s, cy + 0.28 * s), (cx - 0.80 * s, cy - 0.66 * s)], c, w, closed=True)
    _line(d, [(cx - 0.32 * s, cy - 0.02 * s), (cx - 0.04 * s, cy + 0.28 * s),
              (cx + 0.40 * s, cy - 0.30 * s)], c, w)


def _thermo(d, cx, cy, s, w, c):
    _line(d, [(cx, cy - 0.74 * s), (cx, cy + 0.26 * s)], c, max(2, int(w * 1.7)))
    _dot(d, cx, cy + 0.54 * s, 0.27 * s, c)
    _line(d, [(cx - 0.22 * s, cy - 0.62 * s), (cx + 0.22 * s, cy - 0.62 * s)], c, max(1, w - 1))


def _fog(d, cx, cy, s, w, c):
    for i, (yy, half) in enumerate(((-0.34, 0.92), (0.02, 0.66), (0.38, 0.86))):
        _line(d, [(cx - half * s, cy + yy * s), (cx + half * s, cy + yy * s)], c, w)


def _alert(d, cx, cy, s, w, c):
    _line(d, [(cx, cy - 0.86 * s), (cx + 0.92 * s, cy + 0.76 * s),
              (cx - 0.92 * s, cy + 0.76 * s)], c, w, closed=True)
    _line(d, [(cx, cy - 0.30 * s), (cx, cy + 0.22 * s)], c, w)
    _dot(d, cx, cy + 0.50 * s, max(1.4, w * 0.75), c)


def _tornado(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.86 * s, cy - 0.68 * s), (cx + 0.86 * s, cy - 0.68 * s)], c, w)
    _line(d, [(cx - 0.58 * s, cy - 0.22 * s), (cx + 0.58 * s, cy - 0.22 * s)], c, w)
    _line(d, [(cx - 0.34 * s, cy + 0.22 * s), (cx + 0.34 * s, cy + 0.22 * s)], c, w)
    _arc(d, cx + 0.02 * s, cy + 0.46 * s, 0.28 * s, 0, 190, c, w)


def _thunder(d, cx, cy, s, w, c):
    _arc(d, cx, cy - 0.18 * s, 0.62 * s, 160, 380, c, w)
    _line(d, [(cx - 0.62 * s, cy - 0.18 * s), (cx - 0.62 * s, cy + 0.22 * s)], c, w)
    _line(d, [(cx + 0.62 * s, cy - 0.18 * s), (cx + 0.62 * s, cy + 0.22 * s)], c, w)
    _line(d, [(cx - 0.10 * s, cy + 0.18 * s), (cx - 0.32 * s, cy + 0.62 * s),
              (cx - 0.06 * s, cy + 0.62 * s), (cx - 0.26 * s, cy + 0.94 * s)], c, w)


def _flood(d, cx, cy, s, w, c):
    for yy in (0.30, 0.62):
        pts = []
        for i in range(9):
            x = cx - 0.9 * s + i * (1.8 * s / 8)
            pts.append((x, cy + yy * s + 0.10 * s * math.sin(i * 1.6)))
        _line(d, pts, c, w)
    _line(d, [(cx - 0.5 * s, cy - 0.75 * s), (cx - 0.5 * s, cy - 0.30 * s)], c, w)
    _line(d, [(cx, cy - 0.88 * s), (cx, cy - 0.40 * s)], c, w)
    _line(d, [(cx + 0.5 * s, cy - 0.70 * s), (cx + 0.5 * s, cy - 0.25 * s)], c, w)


def _hurricane(d, cx, cy, s, w, c):
    _arc(d, cx, cy, 0.82 * s, 20, 300, c, w)
    _arc(d, cx, cy, 0.44 * s, 200, 480, c, w)
    _dot(d, cx, cy, max(1.6, w * 0.8), c)


def _snow(d, cx, cy, s, w, c):
    for a in (0, 60, 120):
        r = math.radians(a)
        _line(d, [(cx - 0.85 * s * math.cos(r), cy - 0.85 * s * math.sin(r)),
                  (cx + 0.85 * s * math.cos(r), cy + 0.85 * s * math.sin(r))], c, w)


def _fire(d, cx, cy, s, w, c):
    _line(d, [(cx, cy + 0.92 * s), (cx - 0.60 * s, cy + 0.30 * s),
              (cx - 0.36 * s, cy - 0.26 * s), (cx - 0.06 * s, cy - 0.10 * s),
              (cx + 0.04 * s, cy - 0.86 * s), (cx + 0.46 * s, cy - 0.16 * s),
              (cx + 0.58 * s, cy + 0.30 * s)], c, w, closed=True)


def _rain(d, cx, cy, s, w, c):
    _line(d, [(cx - 0.66 * s, cy - 0.22 * s), (cx - 0.66 * s, cy - 0.62 * s)], c, w)
    _line(d, [(cx, cy - 0.22 * s), (cx, cy - 0.78 * s)], c, w)
    _line(d, [(cx + 0.66 * s, cy - 0.22 * s), (cx + 0.66 * s, cy - 0.55 * s)], c, w)
    for x in (-0.52, 0.04, 0.56):
        _line(d, [(cx + x * s, cy + 0.12 * s), (cx + (x - 0.18) * s, cy + 0.62 * s)], c, w)


def _gauge(d, cx, cy, s, w, c):
    _arc(d, cx, cy + 0.18 * s, 0.86 * s, 180, 360, c, w)
    _line(d, [(cx, cy + 0.18 * s), (cx + 0.42 * s, cy - 0.42 * s)], c, w)
    _dot(d, cx, cy + 0.18 * s, max(1.6, w * 0.85), c)


def _wave(d, cx, cy, s, w, c):
    for row, (amp, yy) in enumerate(((0.20, -0.44), (0.15, 0.06), (0.11, 0.54))):
        pts = []
        for i in range(13):
            x = cx - 0.92 * s + i * (1.84 * s / 12)
            pts.append((x, cy + yy * s + amp * s * math.sin(i / 12 * math.pi * 1.6)))
        _line(d, pts, c, max(1, w - (1 if row else 0)))


_ICONS = {
    "dashboard": _dashboard, "radar": _radar, "forecast": _forecast,
    "alerts": _bell, "bell": _bell, "settings": _settings,
    "changelog": _doc, "doc": _doc, "refresh": _refresh, "search": _search,
    "location": _pin, "pin": _pin, "sound": _sound, "mute": _mute,
    "close": _x, "play": _play, "pause": _pause, "plus": _plus,
    "minus": _minus, "check": _check, "arrow": _arrow, "sun": _sun,
    "wind": _wind, "shield": _shield, "wave": _wave,
    "thermo": _thermo, "fog": _fog, "alert": _alert, "tornado": _tornado,
    "thunder": _thunder, "thunderstorm": _thunder, "flood": _flood,
    "hurricane": _hurricane, "snow": _snow, "ice": _snow, "cold": _snow,
    "fire": _fire, "rain": _rain, "uv": _sun, "heat": _sun,
    "gauge": _gauge, "dust": _fog,
    "clock": _forecast, "calendar": _forecast, "bolt": _thunder,
    "sparkle": _sun, "home": _pin, "link": _pin, "phone": _pin,
}


def _render(name: str, size: float, color: str, width: float) -> Image.Image:
    final = int(round(size + 2 * _PAD))
    px = final * _SS
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    painter = _ICONS.get(name, _ICONS["alert"])
    painter(d, px / 2.0, px / 2.0, size * _SS / 2.0, max(1, int(round(width * _SS))), color)
    return img.resize((final, final), Image.LANCZOS)


def set_window_icon(window) -> None:
    """Give a Tk window the app icon for the title bar, taskbar and Alt-Tab."""
    try:
        from .. import config
        path = config.resource_path("assets", "icon.ico")
        if path.exists():
            window.iconbitmap(default=str(path))
            window.iconbitmap(str(path))
    except Exception:
        pass


def draw_icon(canvas, name: str, cx: float, cy: float, size: float = 18,
              color: str = "#C3CCE0", width: float = 1.8, tags=()):
    key = (name, round(float(size), 1), str(color).lower(), round(float(width), 1))
    photo = _CACHE.get(key)
    if photo is None:
        try:
            photo = ImageTk.PhotoImage(_render(name, float(size), str(color), float(width)))
        except Exception:
            return
        if len(_CACHE) > _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = photo
    canvas.create_image(cx, cy, image=photo, tags=tags)
