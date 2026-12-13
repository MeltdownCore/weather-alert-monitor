"""Canvas drawing helpers (rectangles, gradients, rings)."""
from __future__ import annotations

import math

from .. import theme
from ..utils import clamp, hex_to_rgb, mix, rgb_to_hex


def round_rect(canvas, x0, y0, x1, y1, radius=16, **kwargs):
    """Draw a rectangle with clean corner arcs.

    Radius is scaled by ``theme.CORNER`` (0 = perfectly sharp corners).  The
    outline is a real polyline, so corners never get the spline artefacts that
    ``smooth=True`` produced.
    """
    radius = radius * theme.CORNER
    radius = max(0.0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
    if radius < 0.8:
        return canvas.create_rectangle(x0, y0, x1, y1, **kwargs)
    steps = 6
    pts = []
    corners = ((x1 - radius, y0 + radius, -90), (x1 - radius, y1 - radius, 0),
               (x0 + radius, y1 - radius, 90), (x0 + radius, y0 + radius, 180))
    for cx, cy, start in corners:
        for i in range(steps + 1):
            a = math.radians(start + 90 * i / steps)
            pts.append(cx + radius * math.cos(a))
            pts.append(cy + radius * math.sin(a))
    return canvas.create_polygon(pts, smooth=False, **kwargs)


def gradient(canvas, x0, y0, x1, y1, top: str, bottom: str, steps: int = 48, tags=()):
    """Vertical gradient made of thin rectangles."""
    steps = max(2, int(steps))
    h = (y1 - y0) / steps
    for i in range(steps):
        color = mix(top, bottom, i / (steps - 1))
        y = y0 + i * h
        canvas.create_rectangle(x0, y, x1, y + h + 1, fill=color, outline="", tags=tags)


def rounded_gradient(canvas, x0, y0, x1, y1, radius, top, bottom, steps=40, border=None, border_width=1):
    """Vertical gradient with a border, drawn as a stack of slices."""
    steps = max(6, int(steps))
    if border:
        round_rect(canvas, x0, y0, x1, y1, radius, fill=border, outline="")
    inner = 1 if border else 0
    for i in range(steps):
        t = i / (steps - 1)
        color = mix(top, bottom, t)
        y = y0 + inner + (y1 - y0 - 2 * inner) * t
        canvas.create_rectangle(x0 + inner, y, x1 - inner, y + (y1 - y0) / steps + 1.5,
                                fill=color, outline="")


def ring(canvas, cx, cy, r, thickness, fraction, color, track=None, start=-210, span=240):
    track = track or theme.BORDER
    canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=start + span, extent=-span,
                      style="arc", width=thickness, outline=track)
    frac = clamp(fraction, 0.0, 1.0)
    if frac > 0.004:
        canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=span * frac,
                          style="arc", width=thickness, outline=color)


def dots_spinner(canvas, cx, cy, radius, phase, color, count=8, size=3):
    for i in range(count):
        angle = phase + i * (2 * math.pi / count)
        alpha = (i + 1) / count
        x = cx + radius * math.cos(angle)
        y = cy + radius * math.sin(angle)
        canvas.create_oval(x - size * alpha, y - size * alpha, x + size * alpha, y + size * alpha,
                           fill=mix("#1B2740", color, alpha), outline="")


def glow_text(canvas, x, y, text, font, fill, glow="#1E3C68", **kw):
    canvas.create_text(x + 1, y + 1, text=text, font=font, fill=glow, **kw)
    return canvas.create_text(x, y, text=text, font=font, fill=fill, **kw)


def shadow_rect(canvas, x0, y0, x1, y1, radius, color="#070B15"):
    for i in range(4):
        round_rect(canvas, x0 - i, y0 - i + 3, x1 + i, y1 + i + 3, radius + i,
                   fill=color, outline="")


def rgba_mix(base: str, overlay: str, alpha: float) -> str:
    return mix(base, overlay, alpha)


__all__ = [
    "round_rect", "gradient", "rounded_gradient", "ring", "dots_spinner",
    "glow_text", "shadow_rect", "rgba_mix", "hex_to_rgb", "rgb_to_hex",
]
