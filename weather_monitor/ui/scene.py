"""Animated visuals: weather artwork, gauges, compass, charts."""
from __future__ import annotations

import math
import random
import tkinter as tk

from .. import theme
from ..utils import clamp, ease_out_cubic, mix, pulse
from . import paint
from .anim import Anim


class SceneState:
    def __init__(self):
        self.t = 0.0
        self.flash = 0.0
        self.kind = None
        self._size = None
        self.particles = []

    def ensure(self, kind, w, h):
        if kind == self.kind and self._size == (w, h):
            return
        self.kind = kind
        self._size = (w, h)
        rnd = random.Random(11)
        count = {"rain": 24, "showers": 18, "storm": 22, "hail": 28, "snow": 20}.get(kind, 0)
        self.particles = [{
            "x": rnd.uniform(0, w), "y": rnd.uniform(0, h),
            "s": rnd.uniform(0.6, 1.2), "p": rnd.uniform(0, 6.28),
            "h": rnd.random() < 0.5,
        } for _ in range(count)]


def _puff(c, cx, cy, s, color, tags):
    c.create_oval(cx - 34 * s, cy - 4 * s, cx + 6 * s, cy + 26 * s, fill=color, outline="", tags=tags)
    c.create_oval(cx - 12 * s, cy - 20 * s, cx + 26 * s, cy + 18 * s, fill=color, outline="", tags=tags)
    c.create_oval(cx + 8 * s, cy - 8 * s, cx + 44 * s, cy + 22 * s, fill=color, outline="", tags=tags)
    c.create_rectangle(cx - 26 * s, cy + 8 * s, cx + 34 * s, cy + 24 * s, fill=color, outline="", tags=tags)


# Layout of the two clouds drawn for rain, showers, storms and snow:
# (x, y, scale, colour layer). The cloud extent below follows these values.
_CLOUD_PUFFS = ((-20.0, -8.0, 1.0, "cloud"), (22.0, 10.0, 0.7, "cloud2"))
_PUFF_LEFT, _PUFF_RIGHT, _PUFF_BOTTOM = -34.0, 44.0, 26.0


def _cloud_extent(cx, cy, scale):
    """Left, right and lowest edge of the cloud pair without drift or bob."""
    left = min(cx + (px + _PUFF_LEFT * ps) * scale for px, py, ps, _layer in _CLOUD_PUFFS)
    right = max(cx + (px + _PUFF_RIGHT * ps) * scale for px, py, ps, _layer in _CLOUD_PUFFS)
    bottom = max(cy + (py + _PUFF_BOTTOM * ps) * scale for px, py, ps, _layer in _CLOUD_PUFFS)
    return left, right, bottom


def _precip_band(w, h, scale):
    """Box-relative area under the cloud where rain, hail and snow can fall."""
    left, right, low = _cloud_extent(w * 0.5, h * 0.54, scale)
    bottom = h - 4.0
    top = min(low - 4 * scale, bottom - 6.0)
    return max(6.0, left + 8 * scale), min(w - 6.0, right - 8 * scale), top, bottom


def _draw_precipitation(c, x0, y0, w, h, kind, scale, state, t, dt, tags, light=False):
    """Draw rain, hail or snow under the cloud base. Call this before the clouds.

    The cloud is painted over the top of this band, so drops, stones and flakes
    come out from under the cloud and never show above it or in front of it.
    """
    left, right, top, bottom = _precip_band(w, h, scale)
    snow = kind == "snow"
    hail = kind == "hail"
    rain_color = "#3B87D1" if light else "#6FB6F2"
    snow_color = "#7FA6D4" if light else "#EAF2FF"
    stone_fill = "#D8EAF9" if light else "#F2F9FF"
    stone_edge = "#5D8FBF" if light else "#9CC9EE"
    for p in state.particles:
        if snow:
            p["y"] += (34 * p["s"] + 10) * dt
            p["x"] += math.sin(t * 1.3 + p["p"]) * 14 * dt
        elif hail:
            p["y"] += (190 * p["s"] + 70) * dt
            p["x"] -= 18 * dt
        else:
            p["y"] += (150 * p["s"] + 40) * dt
        if p["y"] > bottom or p["y"] < top or p["x"] < left or p["x"] > right:
            wrapped = p["y"] > bottom
            p["x"] = random.uniform(left, right)
            p["y"] = top if wrapped else random.uniform(top, bottom)
        x, y = x0 + p["x"], y0 + p["y"]
        if snow:
            r = 1.4 * p["s"] + 0.6
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=snow_color, outline="", tags=tags)
        elif hail and p.get("h"):
            r = 1.5 + 1.3 * p["s"]
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=stone_fill, outline=stone_edge, tags=tags)
        else:
            c.create_line(x, y, x - 3, y + 9 * p["s"], fill=rain_color,
                          width=max(1, int(p["s"])), tags=tags)


def _draw_lightning(c, x0, y0, w, h, scale, state, dt, cx, cy, tags):
    """Draw lightning behind the cloud: hidden at the top, tip below it.

    Call this before the clouds so the top of the bolt sits behind the cloud.
    """
    step = max(dt, 0.016)
    if random.random() < 0.75 * step:
        state.flash = 1.0
    if state.flash <= 0.02:
        return
    state.flash = max(0.0, state.flash - 3.2 * step)
    if state.flash <= 0.02:
        return
    floor = y0 + h - 6 * scale
    # Keep the top inside the main cloud core: the part that both clouds still
    # cover when they drift apart. Below that, the bolt emerges under the base.
    top = min(cy + 4 * scale, floor - 18 * scale)
    reach = max(6 * scale, min(48 * scale, floor - top))
    bx = cx - 7 * scale
    pts = (
        bx + 4 * scale, top,
        bx - 9 * scale, top + reach * 0.46,
        bx + 1 * scale, top + reach * 0.46,
        bx - 8 * scale, top + reach,
        bx + 8 * scale, top + reach * 0.34,
        bx - 1 * scale, top + reach * 0.34,
        bx + 9 * scale, top,
    )
    spine = (bx + 1 * scale, top + reach * 0.08,
             bx - 8 * scale, top + reach * 0.46,
             bx, top + reach * 0.46,
             bx - 8 * scale, top + reach * 0.94)
    glow = mix("#FFD76A", "#FFFFFF", state.flash * 0.45)
    c.create_line(spine, fill=glow, width=max(4, int(7 * scale)),
                  capstyle="round", joinstyle="round", tags=tags)
    c.create_polygon(pts, fill=mix("#FFF3B0", "#FFFFFF", state.flash),
                     outline="", tags=tags)


def draw_scene(c, x0, y0, w, h, kind, is_day, state: SceneState, dt=0.04,
               tags="scene", moon_bg="#143254", light=False):
    """Paint an animated weather illustration inside a box.

    Set light=True when drawing straight on a light card, so clouds, snow and
    the moon keep enough contrast against the background.
    """
    if w < 30 or h < 30:
        return
    dt = clamp(float(dt or 0.0), 0.0, 0.09)
    state.t += dt
    c.delete(tags)
    state.ensure(kind, w, h)
    t = state.t
    cx, cy = x0 + w * 0.5, y0 + h * 0.54
    scale = min(1.15, h / 150.0)

    if kind in ("clear", "mostly_clear", "partly"):
        if is_day:
            sx, sy = cx + 12 * scale, cy - 22 * scale
            sun = 1.0 + 0.045 * math.sin(t * 1.7)
            ray = "#D99512" if light else "#F6C453"
            outer_sun = "#F0B429" if light else "#F9D67A"
            inner_sun = "#FFD36A" if light else "#FFDD93"
            for i in range(8):
                a = t * 0.35 + i * math.pi / 4
                inner = 36 * scale * sun
                outer = 49 * scale * sun
                c.create_line(sx + math.cos(a) * inner, sy + math.sin(a) * inner,
                              sx + math.cos(a) * outer, sy + math.sin(a) * outer,
                              fill=ray, width=2, capstyle="round", tags=tags)
            c.create_oval(sx - 30 * scale * sun, sy - 30 * scale * sun,
                          sx + 30 * scale * sun, sy + 30 * scale * sun,
                          fill=outer_sun, outline="", tags=tags)
            c.create_oval(sx - 22 * scale * sun, sy - 22 * scale * sun,
                          sx + 22 * scale * sun, sy + 22 * scale * sun,
                          fill=inner_sun, outline="", tags=tags)
        else:
            mx, my = cx + 14 * scale, cy - 22 * scale + math.sin(t * 0.7) * 1.6 * scale
            c.create_oval(mx - 26 * scale, my - 26 * scale, mx + 26 * scale, my + 26 * scale,
                          fill="#8497B8" if light else "#E8EEF9", outline="", tags=tags)
            c.create_oval(mx - 26 * scale + 14 * scale, my - 32 * scale, mx + 26 * scale + 14 * scale,
                          my + 20 * scale, fill=moon_bg, outline="", tags=tags)
            star_low, star_high = ("#3F5378", "#8FA3C4") if light else ("#5A6C8C", "#FFFFFF")
            for i, (dx, dy) in enumerate(((-38, 14), (26, 30), (-14, -38))):
                tw = 0.5 + 0.5 * math.sin(t * 2 + i)
                r = (1.4 + tw) * scale
                c.create_oval(mx + dx * scale - r, my + dy * scale - r, mx + dx * scale + r,
                              my + dy * scale + r, fill=mix(star_low, star_high, tw),
                              outline="", tags=tags)

    if light:
        cloud = "#9FB6D3" if is_day else "#7C8FAB"
        cloud2 = "#829BBE" if is_day else "#64758F"
    else:
        cloud = "#D7E1F2" if is_day else "#8FA2C4"
        cloud2 = "#AFC0DA" if is_day else "#71839F"

    # Weather under the cloud: rain, hail, snow and lightning go behind the clouds.
    if kind in ("rain", "showers", "storm", "hail", "snow"):
        _draw_precipitation(c, x0, y0, w, h, kind, scale, state, t, dt, tags, light=light)
    if kind in ("storm", "hail"):
        _draw_lightning(c, x0, y0, w, h, scale, state, dt, cx, cy, tags)

    if kind in ("partly", "cloud", "rain", "showers", "storm", "hail", "snow", "fog"):
        if kind == "fog":
            drift = math.sin(t * 0.7) * 9 * scale
            bob = math.sin(t * 1.2) * 2 * scale
            _puff(c, cx + drift, cy - 15 * scale + bob, scale, cloud2, tags)
            for i in range(5):
                phase = (t * (0.16 + i * 0.03) + i * 0.23) % 1.0
                bx = x0 + w * 0.08 + phase * w * 0.56
                by = cy + (-4 + i * 10) * scale + math.sin(t * 0.9 + i) * 2
                length = w * 0.34 * (0.72 + 0.28 * math.sin(i + 1.3))
                fade = math.sin(phase * math.pi)
                if fade > 0.04:
                    fog_color = "#5F7089" if light else "#C7D3E6"
                    fog_mix = (0.55 if light else 0.45) * fade
                    c.create_line(bx, by, bx + length, by,
                                  fill=mix(moon_bg, fog_color, fog_mix),
                                  width=2, capstyle="round", tags=tags)
        else:
            # Each cloud layer drifts at its own speed and bobs gently.
            drift_a = math.sin(t * 0.85) * (13 if kind == "cloud" else 8) * scale
            drift_b = math.cos(t * 0.65 + 0.5) * (11 if kind == "cloud" else 6) * scale
            bob_a = math.sin(t * 1.2 + 0.4) * 2.6 * scale
            bob_b = math.sin(t * 0.95 + 1.1) * 2.0 * scale
            if kind in ("cloud", "partly"):
                # Faint wind streaks pass behind the clouds, above and below.
                for i, (dy, speed, offset) in enumerate(((-44, 0.14, 0.05),
                                                         (42, 0.10, 0.45),
                                                         (-34, 0.08, 0.78))):
                    phase = (t * speed + offset + i * 0.17) % 1.0
                    wx = x0 + w * 0.14 + phase * w * 0.58
                    wy = cy + dy * scale + math.sin(t * 1.0 + i) * 1.5 * scale
                    length = (24 + i * 9) * scale
                    fade = math.sin(phase * math.pi)
                    if fade > 0.05:
                        c.create_line(wx, wy, wx + length, wy,
                                      fill=mix(moon_bg, cloud2, (0.48 if light else 0.32) * fade),
                                      width=2, capstyle="round", tags=tags)
            if kind == "cloud":
                far = math.sin(t * 0.5 + 1.0) * 16 * scale
                _puff(c, cx - 52 * scale + far, cy - 18 * scale + bob_b * 0.5,
                      scale * 0.55, mix(cloud2, cloud, 0.4), tags)
                _puff(c, cx - 22 * scale + drift_a, cy - 6 * scale + bob_a, scale, cloud, tags)
                _puff(c, cx + 28 * scale + drift_b, cy + 12 * scale + bob_b,
                      scale * 0.72, cloud2, tags)
            else:
                for (px, py, ps, layer), drift, bob in zip(_CLOUD_PUFFS,
                                                           (drift_a, drift_b),
                                                           (bob_a, bob_b)):
                    _puff(c, cx + px * scale + drift, cy + py * scale + bob,
                          scale * ps, cloud if layer == "cloud" else cloud2, tags)


class WeatherScene(tk.Canvas):
    """Small animated weather illustration (standalone canvas)."""

    def __init__(self, master, width=240, height=170, bg=theme.CARD, **kwargs):
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0,
                         bd=0, **kwargs)
        self.state = SceneState()
        self.kind = "partly"
        self.is_day = True
        self._anim = Anim(self)
        self._anim.repeat(33, self._tick)

    def set_weather(self, code, is_day=True):
        self.kind = theme.condition_kind(code or 0)
        self.is_day = is_day

    def _tick(self, dt):
        draw_scene(self, 0, 0, self.winfo_width(), self.winfo_height(), self.kind,
                   self.is_day, self.state, dt, moon_bg=self["bg"])


class Gauge(tk.Canvas):
    """Circular gauge with an animated sweep and centre value."""

    def __init__(self, master, title="", unit="%", size=118, color=theme.ACCENT,
                 max_value=100, bg=theme.CARD, caption_fn=None, show_text=True, thickness=None):
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size = size
        self.title = title
        self.unit = unit
        self.color = color
        self.max_value = max_value
        self.value = 0
        self.target = 0
        self.caption = ""
        self.caption_fn = caption_fn
        self.show_text = show_text
        self.thickness = thickness
        self._anim = Anim(self)
        self._draw()

    def set(self, value, animate=True):
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0.0
        self.target = value
        if not animate:
            self.value = value
            self._draw()
            return
        start = self.value
        self._anim.tween(900, lambda t: self._set_frame(start + (value - start) * t))

    def set_caption(self, text):
        self.caption = text
        self._draw()

    def _set_frame(self, v):
        self.value = v
        self._draw()

    def _draw(self):
        c = self
        c.delete("all")
        s = self.size
        cx = cy = s / 2
        thickness = self.thickness or max(7, int(s * 0.085))
        r = s / 2 - thickness / 2 - 3
        frac = clamp(self.value / self.max_value if self.max_value else 0, 0, 1)
        paint.ring(c, cx, cy, r, thickness, frac, self.color)
        if not self.show_text:
            return
        value_text = f"{self.value:.0f}" if self.max_value >= 10 else f"{self.value:.1f}"
        c.create_text(cx, cy - 2, text=value_text, font=theme.font(int(s * 0.23), "bold"),
                      fill=theme.TEXT)
        c.create_text(cx, cy + int(s * 0.16), text=self.unit, font=theme.font(int(s * 0.09)),
                      fill=theme.MUTED)
        if self.caption:
            c.create_text(cx, s - 6, text=self.caption, font=theme.font(8), fill=theme.MUTED)


class Compass(tk.Canvas):
    def __init__(self, master, size=118, bg=theme.CARD, color=theme.ACCENT, show_speed=True):
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size = size
        self.color = color
        self.direction = 0.0
        self.target = 0.0
        self.speed = 0.0
        self.show_speed = show_speed
        self._anim = Anim(self)
        self._draw()

    def set(self, direction, speed, animate=True):
        try:
            direction = float(direction or 0)
        except (TypeError, ValueError):
            direction = 0.0
        self.speed = speed or 0
        self.target = direction
        start = self.direction
        delta = ((direction - start + 540) % 360) - 180
        if animate:
            self._anim.tween(800, lambda t: self._frame(start + delta * t))
        else:
            self.direction = direction
            self._draw()

    def _frame(self, v):
        self.direction = v % 360
        self._draw()

    def _draw(self):
        c = self
        c.delete("all")
        s = self.size
        cx = cy = s / 2
        r = s / 2 - 8
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#243149", width=1)
        for i in range(16):
            a = math.radians(i * 22.5)
            length = 7 if i % 4 == 0 else 4
            x0, y0 = cx + math.sin(a) * (r - 2), cy - math.cos(a) * (r - 2)
            x1, y1 = cx + math.sin(a) * (r - 2 - length), cy - math.cos(a) * (r - 2 - length)
            c.create_line(x0, y0, x1, y1, fill=theme.MUTED if i % 4 else theme.TEXT_SOFT,
                          width=1.4 if i % 4 == 0 else 1)
        a = math.radians(self.direction)
        nx, ny = cx + math.sin(a) * (r * 0.62), cy - math.cos(a) * (r * 0.62)
        bx, by = cx - math.sin(a) * (r * 0.42), cy + math.cos(a) * (r * 0.42)
        c.create_line(bx, by, nx, ny, fill=self.color, width=3, capstyle="round",
                      arrow="last", arrowshape=(10, 12, 5))
        c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=theme.TEXT, outline="")
        if self.show_speed:
            c.create_text(cx, cy + r * 0.42, text=f"{self.speed:.0f}",
                          font=theme.font(int(s * 0.17), "bold"), fill=theme.TEXT)
            c.create_text(cx, cy + r * 0.66, text="km/h", font=theme.font(7), fill=theme.MUTED)


class Sparkline(tk.Canvas):
    """Temperature curve with precipitation bars, animated draw-in."""

    def __init__(self, master, height=150, bg=theme.CARD, color=theme.ACCENT):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.h = height
        self.color = color
        self.times = []
        self.temps = []
        self.precip = []
        self.progress = 0.0
        self._anim = Anim(self)
        self.bind("<Configure>", lambda e: self._draw())

    def set_data(self, times, temps, precip, animate=True):
        self.times = times[:24]
        self.temps = temps[:24]
        self.precip = precip[:24]
        if animate:
            self.progress = 0.0
            self._anim.tween(900, lambda t: self._frame(t))
        else:
            self.progress = 1.0
            self._draw()

    def _frame(self, t):
        self.progress = t
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = max(self.h, self.winfo_height())
        if w < 40 or len(self.temps) < 2:
            return
        temps = [t for t in self.temps if isinstance(t, (int, float))]
        if len(temps) < 2:
            return
        lo, hi = min(temps), max(temps)
        span = max(2.0, hi - lo)
        pad_l, pad_r, pad_t, pad_b = 8, 12, 26, 28
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b
        precip_max = max([p for p in self.precip if isinstance(p, (int, float))] + [1])
        n = len(temps)
        step = plot_w / (n - 1)

        points = []
        for i, t in enumerate(temps):
            x = pad_l + i * step
            y = pad_t + plot_h - (t - lo) / span * plot_h
            points.extend((x, y))

        # rain bars
        for i, p in enumerate(self.precip):
            if not isinstance(p, (int, float)) or p <= 0:
                continue
            bh = max(2, (p / precip_max) * plot_h * 0.32)
            x = pad_l + i * step
            if x > pad_l + plot_w * self.progress:
                continue
            self.create_rectangle(x - 3, pad_t + plot_h - bh, x + 3, pad_t + plot_h,
                                  fill=mix(theme.BG, theme.ACCENT, 0.55), outline="")

        # area + line (progress clipped by point count)
        visible = max(2, int(round((n - 1) * self.progress)) + 1)
        vis_points = points[:visible * 2]
        if len(vis_points) >= 4:
            area = vis_points + [vis_points[-2], pad_t + plot_h, vis_points[0], pad_t + plot_h]
            self.create_polygon(area, fill=mix(self["bg"], self.color, 0.12), outline="")
            self.create_line(vis_points, fill=self.color, width=2.4, smooth=True,
                             splinesteps=18, capstyle="round")
            lx, ly = vis_points[-2], vis_points[-1]
            self.create_oval(lx - 4, ly - 4, lx + 4, ly + 4, fill=self.color, outline=self["bg"],
                             width=2)

        # labels
        for i in range(0, n, 4):
            if i >= visible:
                break
            x = pad_l + i * step
            text = self.times[i][11:16] if i < len(self.times) else ""
            anchor = "w" if i == 0 else "center"
            self.create_text(x, h - 12, text=text, font=theme.font(8), fill=theme.MUTED,
                             anchor=anchor)
        if visible >= n:
            self.create_text(w - pad_r, h - 12, text=self.times[-1][11:16] if self.times else "",
                             font=theme.font(8), fill=theme.MUTED, anchor="e")
        self.create_text(w - pad_r, pad_t - 10, text=f"high {hi:.0f}°   low {lo:.0f}°", anchor="e",
                         font=theme.font(8), fill=theme.MUTED)


class BarMeter(tk.Canvas):
    """Slim horizontal meter with animated fill."""

    def __init__(self, master, width=120, height=8, color=theme.ACCENT, bg=theme.CARD, track="#1E2940"):
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.color = color
        self.track = track
        self.fraction = 0.0
        self._anim = Anim(self)
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, fraction, animate=True):
        target = clamp(fraction or 0, 0, 1)
        if animate:
            start = self.fraction
            self._anim.tween(700, lambda t: self._frame(start + (target - start) * t))
        else:
            self.fraction = target
            self._draw()

    def _frame(self, v):
        self.fraction = v
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self.cget("height"))
        if w < 4:
            return
        paint.round_rect(self, 0, 0, w, h, h / 2, fill=self.track, outline="")
        if self.fraction > 0.01:
            paint.round_rect(self, 0, 0, max(h, w * self.fraction), h, h / 2, fill=self.color,
                             outline="")


class Thermo(tk.Canvas):
    """Vertical thermometer used by the feels-like card."""

    def __init__(self, master, width=26, height=86, bg=theme.CARD, color=theme.ACCENT):
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.color = color
        self.fraction = 0.0
        self._anim = Anim(self)
        self._draw()

    def set(self, fraction, animate=True, color=None):
        if color:
            self.color = color
        target = clamp(fraction or 0, 0.02, 1.0)
        if animate:
            start = self.fraction
            self._anim.tween(750, lambda t: self._frame(start + (target - start) * t))
        else:
            self.fraction = target
            self._draw()

    def _frame(self, v):
        self.fraction = v
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.w, self.h
        cx = w / 2
        bulb = w * 0.42
        top = 6
        paint.round_rect(self, cx - bulb / 2, top, cx + bulb / 2, h - bulb, bulb / 2,
                         fill="#1E2940", outline="")
        self.create_oval(cx - bulb, h - bulb * 1.8, cx + bulb, h - 2, fill="#1E2940", outline="")
        fill_top = h - bulb * 1.4 - (h - bulb * 1.4 - top) * self.fraction
        paint.round_rect(self, cx - bulb / 2 + 3, fill_top, cx + bulb / 2 - 3, h - bulb, bulb / 2,
                         fill=self.color, outline="")
        self.create_oval(cx - bulb + 3, h - bulb * 1.6, cx + bulb - 3, h - 6, fill=self.color, outline="")


def draw_weather_icon(canvas, kind: str, cx: float, cy: float, size: float = 32,
                      is_day: bool = True, tags=()):
    """Compact static weather icon used in lists."""
    s = size / 32.0
    sun = "#F9D67A" if is_day else "#DCE6F7"
    cloud = "#D7E1F2" if is_day else "#94A6C4"
    cloud2 = "#B4C3DD" if is_day else "#7C8DA9"

    def puffs(dx, dy, scale, color):
        canvas.create_oval(cx + dx - 11 * s * scale, cy + dy - 5 * s * scale,
                           cx + dx + 1 * s * scale, cy + dy + 7 * s * scale,
                           fill=color, outline="", tags=tags)
        canvas.create_oval(cx + dx - 4 * s * scale, cy + dy - 11 * s * scale,
                           cx + dx + 8 * s * scale, cy + dy + 5 * s * scale,
                           fill=color, outline="", tags=tags)
        canvas.create_oval(cx + dx + 2 * s * scale, cy + dy - 4 * s * scale,
                           cx + dx + 13 * s * scale, cy + dy + 6 * s * scale,
                           fill=color, outline="", tags=tags)
        canvas.create_rectangle(cx + dx - 8 * s * scale, cy + dy + 2 * s * scale,
                                cx + dx + 10 * s * scale, cy + dy + 7 * s * scale,
                                fill=color, outline="", tags=tags)

    if kind in ("clear", "mostly_clear"):
        r = 8 * s
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=sun, outline="", tags=tags)
        for i in range(8):
            a = i * math.pi / 4
            canvas.create_line(cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.35,
                               cx + math.cos(a) * r * 1.75, cy + math.sin(a) * r * 1.75,
                               fill=sun, width=max(1, int(2 * s)), capstyle="round", tags=tags)
    elif kind == "partly":
        r = 6 * s
        canvas.create_oval(cx - 10 * s - r, cy - 6 * s - r, cx - 10 * s + r, cy - 6 * s + r,
                           fill=sun, outline="", tags=tags)
        puffs(2 * s, 3 * s, 1.0, cloud)
    elif kind in ("cloud", "fog"):
        puffs(0, 0, 1.15, cloud)
        if kind == "fog":
            for i in range(2):
                y = cy + (8 + i * 5) * s
                canvas.create_line(cx - 13 * s, y, cx + 13 * s, y, fill=cloud2,
                                   width=max(1, int(2 * s)), tags=tags)
    elif kind in ("rain", "showers"):
        puffs(-2 * s, -3 * s, 0.95, cloud)
        for i in range(3):
            x = cx + (-7 + i * 6) * s
            canvas.create_line(x, cy + 7 * s, x - 2 * s, cy + 13 * s, fill="#6FB6F2",
                               width=max(1, int(2 * s)), capstyle="round", tags=tags)
    elif kind == "snow":
        puffs(-2 * s, -3 * s, 0.95, cloud)
        for i in range(3):
            x = cx + (-7 + i * 6) * s
            canvas.create_oval(x - 1.6 * s, cy + 9 * s - 1.6 * s, x + 1.6 * s, cy + 9 * s + 1.6 * s,
                               fill="#EAF2FF", outline="", tags=tags)
    elif kind in ("storm", "hail"):
        # The bolt goes down first, so the cloud covers its top edge.
        canvas.create_polygon(cx + 1 * s, cy + 3 * s, cx - 4 * s, cy + 11 * s, cx + 0.5 * s, cy + 11 * s,
                              cx - 2 * s, cy + 18 * s, cx + 5 * s, cy + 9 * s, cx + 0.5 * s, cy + 9 * s,
                              fill="#FFC857", outline="", tags=tags)
        puffs(-2 * s, -4 * s, 0.95, cloud2)
        if kind == "hail":
            for dx, dy in ((-10, 11), (9, 10), (-6, 16), (4, 16), (11, 16)):
                x, y = cx + dx * s, cy + dy * s
                canvas.create_oval(x - 1.4 * s, y - 1.4 * s, x + 1.4 * s, y + 1.4 * s,
                                   fill="#F2F9FF", outline="#9CC9EE", tags=tags)
    else:
        puffs(0, 0, 1.0, cloud)


class Spinner(tk.Canvas):
    def __init__(self, master, size=26, bg=theme.BG, color=theme.ACCENT):
        super().__init__(master, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size = size
        self.color = color
        self.angle = 0.0
        self.running = False
        self._anim = Anim(self)
        self._draw()

    def start(self):
        if self.running:
            return
        self.running = True
        self._anim.repeat(35, self._tick)

    def stop(self):
        self.running = False
        self._anim.cancel()

    def _tick(self, dt):
        if not self.running:
            return
        self.angle = (self.angle + dt * 320) % 360
        self._draw()

    def _draw(self):
        self.delete("all")
        s = self.size
        r = s / 2 - 4
        self.create_arc(s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r, start=self.angle,
                        extent=110, style="arc", width=3, outline=self.color)


class Shimmer(tk.Canvas):
    """Loading shimmer bar."""

    def __init__(self, master, width=200, height=10, bg=theme.CARD):
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.pos = 0.0
        self._anim = Anim(self)
        self._anim.repeat(40, self._tick)

    def _tick(self, dt):
        self.pos += dt * 0.7
        if self.pos > 1.4:
            self.pos = -0.4
        self.delete("all")
        w, h = self.winfo_width(), int(self.cget("height"))
        if w < 4:
            return
        paint.round_rect(self, 0, 0, w, h, h / 2, fill="#1B2336", outline="")
        sx = self.pos * w
        for i in range(6):
            x = sx + i * 8
            if 0 <= x <= w:
                self.create_rectangle(x, 0, min(w, x + 6), h, fill=mix("#1B2336", theme.ACCENT, 0.25), outline="")
