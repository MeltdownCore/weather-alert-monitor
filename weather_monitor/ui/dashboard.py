"""Dashboard: current conditions, metrics, alerts and the week ahead."""
from __future__ import annotations

import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime, timedelta

from .. import i18n, station, theme
from ..utils import (clamp, fmt_pressure, fmt_speed, fmt_temp, fmt_temp_delta, human_time_ago,
                     mix, pressure_unit_label, short_place, speed_unit_label, temp_unit_label,
                     truncate)
from . import paint
from .anim import Anim
from .icons import draw_icon
from .scene import Compass, Gauge, SceneState, Thermo, draw_scene, draw_weather_icon
from .widgets import GradientCard, RoundCard, ScrollFrame, label, text_width


def temp_color(temp_c):
    if temp_c is None:
        return theme.ACCENT
    stops = [(-20, "#5AA9FF"), (0, "#6FC3F7"), (12, "#5FD3C4"), (22, "#9BE564"),
             (30, "#FFC857"), (38, "#FF8A3D"), (46, "#FF4D6D")]
    if temp_c <= stops[0][0]:
        return stops[0][1]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if temp_c <= t1:
            return mix(c0, c1, (temp_c - t0) / (t1 - t0))
    return stops[-1][1]


class HeroCard(GradientCard):
    def __init__(self, master, app):
        super().__init__(master, top="#1A4166", bottom="#0C1728", radius=24,
                         border="#27496F", glow="#3C8BE0", glow_xy=(0.8, 0.18))
        self.app = app
        self.state = SceneState()
        self._anim = Anim(self)
        self._art_anim = Anim(self)
        self._temp_value = None
        self._unit_font = None
        self._unit_y = 0
        self._tween = None
        self.bind("<Configure>", lambda e: self._draw(), add="+")
        self._art_anim.repeat(33, self._tick)

    # ------------------------------------------------------------------
    def refresh_data(self):
        weather = self.app.weather
        target = (weather or {}).get("current", {}).get("temp")
        start = self._temp_value if self._temp_value is not None else (target or 0)
        if target is None:
            self._draw()
            return
        self._anim.tween(720, lambda t: self._set_temp(start + (target - start) * t))
        self._draw()

    def _set_temp(self, value):
        self._temp_value = value
        if not self.find_withtag("temp"):
            return
        text = fmt_temp(value, self.app.settings.temp_unit())
        self.itemconfigure("temp", text=text)
        if self._unit_font is not None and self.find_withtag("unit"):
            self.coords("unit", 34 + self._text_w(text, self._unit_font), self._unit_y)

    def _tick(self, dt):
        if not self.winfo_exists() or not self.winfo_ismapped():
            return
        weather = self.app.weather
        if not weather:
            return
        cur = weather["current"]
        kind = theme.condition_kind(cur.get("code") or 0)
        self.draw_art(kind, cur.get("is_day", True), dt)

    def draw_art(self, kind, is_day, dt):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 100:
            return
        box_w = int(min(290, w * 0.38))
        x0 = w - box_w - 12
        y0 = 18
        draw_scene(self, x0, y0, box_w, h - 34, kind, is_day, self.state, dt,
                   tags="scene", moon_bg="#14325A")
        self.tag_raise("txt")

    def _draw(self):
        self.delete("txt")
        self.delete("scene")
        self._unit_font = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 80 or h < 80:
            return
        weather = self.app.weather
        place = self.app.settings.place
        unit = self.app.settings.temp_unit()
        if not weather:
            if int(float(self.cget("height"))) != 250:
                self.configure(height=250)
                h = 250
            failed = self.app.status == "error"
            self.create_text(32, 34, text="NO DATA YET" if failed else "LOADING WEATHER",
                             anchor="w", tags="txt", font=theme.font(9, "bold"),
                             fill=theme.EXTREME if failed else "#8FB6DC")
            self.create_text(32, 78, text="—", anchor="w", tags="txt", font=theme.font(46, "bold"),
                             fill="#F2F7FF")
            message = (self.app.error_text or "The weather service did not answer.") if failed \
                else "Connecting to Open-Meteo…"
            self.create_text(32, 142, text=message, anchor="w", tags="txt",
                             font=theme.font(11, "bold"),
                             fill=theme.WARN if failed else "#C7D8EA", width=w - 340)
            hint = ("Retrying every minute. Check your internet connection, or press F5." if failed
                    else "Free data, no account needed.")
            self.create_text(32, 142 + (46 if failed else 26), text=hint, anchor="w", tags="txt",
                             font=theme.font(8), fill="#93A9C4", width=w - 340)
            if failed:
                draw_icon(self, "alerts", 40, h - 40, 18, theme.WARN, 1.7)
            return
        cur = weather["current"]
        daily = weather["daily"]
        hi = (daily.get("tmax") or [None])[0]
        lo = (daily.get("tmin") or [None])[0]
        name = place.get("name") or "Your location"
        code = cur.get("code")
        box_w = int(min(290, w * 0.38))
        art_x = w - box_w - 12

        # Stack lines from their measured heights. Bigger text sizes and extra
        # lines (rain, snow, yesterday) grow the card instead of overlapping.
        f_eyebrow = theme.font(8, "bold")
        f_place = theme.font(10, "bold")
        f_temp = theme.font(46, "bold")
        f_unit = theme.font(15, "bold")
        f_cond = theme.font(14, "bold")
        f_feels = theme.font(10)
        f_hilo = theme.font(9)
        f_note = theme.font(8, "bold")
        f_yest = theme.font(8)
        h_eyebrow = self._line_h(f_eyebrow)
        h_place = self._line_h(f_place)
        h_temp = self._line_h(f_temp)
        h_cond = self._line_h(f_cond)
        h_feels = self._line_h(f_feels)
        h_hilo = self._line_h(f_hilo)
        h_note = self._line_h(f_note)
        h_yest = self._line_h(f_yest)

        left_w = max(140, art_x - 32 - 18)
        name_text = self._fit_text(name.upper(), f_place, left_w)
        parts = []
        if hi is not None:
            parts.append(f"H {fmt_temp(hi, unit)}°")
        if lo is not None:
            parts.append(f"L {fmt_temp(lo, unit)}°")
        gust = cur.get("gust")
        if gust:
            parts.append(f"Gusts {fmt_speed(gust, self.app.settings.wind_unit())} {speed_unit_label(self.app.settings.wind_unit())}")
        hilo_text = self._fit_text("   ·   ".join(parts), f_hilo, left_w) if parts else ""
        rain_note = self._fit_text(self._rain_note(weather), f_note, left_w)
        snow_note = ""
        try:
            from .. import snow as snow_mod
            snow_note = self._fit_text(snow_mod.brief_text(weather), f_note, left_w)
        except Exception:
            snow_note = ""
        yesterday = self._fit_text(self._yesterday_note(cur, unit), f_yest, left_w)
        condition_text = self._fit_text(theme.condition_text(code), f_cond, left_w)
        feels_text = self._fit_text(
            f"{i18n.t('dash.feels')} {fmt_temp(cur.get('feels'), unit, with_unit=True)}",
            f_feels, left_w)

        y = 20
        y_eyebrow = y
        y += h_eyebrow + 4
        y_place = y
        y += h_place
        y_temp = y
        y += h_temp + 2
        y_cond = y
        y += h_cond + 4
        y_feels = y
        y += h_feels + 4
        y_hilo = y if hilo_text else None
        if hilo_text:
            y += h_hilo + 4
        y_rain = y if rain_note else None
        if rain_note:
            y += h_note + 3
        y_snow = y if snow_note else None
        if snow_note:
            y += h_note + 2
        y_yest = y if yesterday else None
        if yesterday:
            y += h_yest + 2
        needed = max(250, y + 16)
        try:
            current_h = int(float(self.cget("height")))
        except (tk.TclError, ValueError):
            current_h = needed
        if current_h != needed:
            self.configure(height=needed)
        h = max(h, needed)

        self.create_text(32, y_eyebrow, text=i18n.t("dash.currently").upper(), anchor="nw",
                         tags="txt", font=f_eyebrow, fill="#8FB6DC")
        self.create_text(32, y_place, text=name_text, anchor="nw", tags="txt",
                         font=f_place, fill="#8FB6DC")
        temp_text = fmt_temp(cur.get("temp"), unit)
        self.create_text(30, y_temp, text=temp_text, anchor="nw", tags=("txt", "temp"),
                         font=f_temp, fill="#F2F7FF")
        self._temp_value = cur.get("temp")
        self._unit_font = f_temp
        self._unit_y = y_temp + h_temp - 2
        self.create_text(34 + self._text_w(temp_text, f_temp), self._unit_y,
                         text=temp_unit_label(unit), anchor="sw", tags=("txt", "unit"),
                         font=f_unit, fill="#9FC0DE")
        self.create_text(32, y_cond, text=condition_text, anchor="nw", tags="txt",
                         font=f_cond, fill="#EAF2FF")
        self.create_text(32, y_feels, text=feels_text, anchor="nw",
                         tags="txt", font=f_feels, fill="#B9CDE2")
        if y_hilo is not None:
            self.create_text(32, y_hilo, text=hilo_text, anchor="nw", tags="txt",
                             font=f_hilo, fill="#8FB6DC")
        if y_rain is not None:
            self.create_text(32, y_rain, text=rain_note, anchor="nw", tags="txt",
                             font=f_note, fill="#7FD3FF")
        if y_snow is not None:
            self.create_text(32, y_snow, text=snow_note, anchor="nw", tags="txt",
                             font=f_note, fill="#BFE3FF")
        if y_yest is not None:
            self.create_text(32, y_yest, text=yesterday, anchor="nw", tags="txt",
                             font=f_yest, fill="#9FC0DE")
        if self.app.last_update:
            age = human_time_ago(time.time() - self.app.last_update)
            self.create_text(w - 24, h - 22, text=f"Updated {age}", anchor="e", tags="txt",
                             font=theme.font(8), fill="#7F97B4")
        kind = theme.condition_kind(code or 0)
        self.draw_art(kind, cur.get("is_day", True), 0.04)

    @staticmethod
    def _line_h(font):
        return tkfont.Font(font=font).metrics("linespace")

    @classmethod
    def _fit_text(cls, text, font, max_w):
        """Truncate a line with an ellipsis so it never reaches the artwork."""
        text = " ".join(str(text or "").split())
        if not text or max_w <= 0 or cls._text_w(text, font) <= max_w:
            return text
        cut = text
        while cut and cls._text_w(cut + "…", font) > max_w:
            cut = cut[:-1]
        return cut.rstrip() + "…"

    @staticmethod
    def _text_w(text, font):
        return text_width(text, font)

    @staticmethod
    def _rain_note(weather):
        minutely = weather.get("minutely") or {}
        precip = minutely.get("precip") or []
        if not precip:
            return ""
        for index, value in enumerate(precip[:9]):
            if isinstance(value, (int, float)) and value >= 0.1:
                if index == 0:
                    return i18n.t("dash.rain_now")
                return i18n.t("dash.rain_in", minutes=index * 15)
        current = (weather.get("current") or {}).get("precip")
        if isinstance(current, (int, float)) and current >= 0.1:
            return i18n.t("dash.rain_now")
        return i18n.t("dash.no_rain")

    def _yesterday_note(self, cur, unit):
        today = cur.get("temp")
        before = cur.get("yesterday_temp")
        if not isinstance(today, (int, float)) or not isinstance(before, (int, float)):
            return ""
        delta = today - before
        if abs(delta) < 0.5:
            return i18n.t("dash.same")
        key = "dash.warmer" if delta > 0 else "dash.colder"
        return i18n.t(key, delta=fmt_temp_delta(abs(delta), unit))


class AlertPill(tk.Canvas):
    def __init__(self, master, alert, command, width=450, height=44):
        super().__init__(master, width=width, height=height, bg=theme.BG, highlightthickness=0, bd=0)
        self.alert = alert
        self.command = command
        self.w, self.h = width, height
        self.color = theme.SEVERITY_COLOR.get(alert.severity, theme.WARN)
        self.configure(cursor="hand2")
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width() or self.w
        h = self.h
        paint.round_rect(self, 0, 0, w, h, 12, fill=mix(self.color, theme.BG, 0.88), outline="")
        paint.round_rect(self, 0, 8, 3, h - 8, 2, fill=self.color, outline="")
        draw_icon(self, self.alert.icon, 24, h / 2, 17, self.color, 1.8)
        self.create_text(44, 15, text=truncate(self.alert.title, 34), anchor="w",
                         font=theme.font(9, "bold"), fill=theme.TEXT)
        sub = self.alert.place or self.alert.area or self.alert.source
        self.create_text(44, 31, text=truncate(f"{theme.SEVERITY_LABEL.get(self.alert.severity, '')} · {sub}", 46),
                         anchor="w", font=theme.font(8), fill=theme.MUTED)


class AlertStrip(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG, height=44)
        self.app = app
        self.pack_propagate(False)
        self.inner = tk.Frame(self, bg=theme.BG)
        self.inner.pack(fill="both", expand=True)

    def refresh_data(self):
        for child in self.inner.winfo_children():
            child.destroy()
        alerts = self.app.alerts[:2]
        if not alerts:
            c = tk.Canvas(self.inner, bg=theme.BG, height=44, highlightthickness=0, bd=0)
            c.pack(fill="x", expand=True)

            def draw(_=None):
                if not c.winfo_exists():
                    return
                c.delete("all")
                w = c.winfo_width()
                if w < 20:
                    return
                paint.round_rect(c, 0, 2, w, 42, 12, fill=mix(theme.OK, theme.CARD, 0.88), outline="")
                draw_icon(c, "shield", 24, 22, 16, theme.OK, 1.6)
                place = self.app.settings.place.get("name", "your area")
                c.create_text(44, 22, text=i18n.t("dash.no_alerts", place=place), anchor="w",
                              font=theme.font(9, "bold"),
                              fill=mix(theme.OK, theme.TEXT, 0.18))
                c.create_text(w - 18, 22, text=i18n.t("dash.watching"), anchor="e",
                              font=theme.font(8),
                              fill=theme.OK)
            c.bind("<Configure>", draw)
            self.after(10, draw)
            return
        for i, alert in enumerate(alerts):
            pill = AlertPill(self.inner, alert, lambda: self.app.go_to("alerts"),
                             width=440 if len(alerts) == 1 else 300)
            pill.pack(side="left", fill="x", expand=True, padx=(0, 8))


class MetricCard(RoundCard):
    def __init__(self, master, title, icon, color=theme.ACCENT, visual="gauge"):
        super().__init__(master, radius=18, pad=14, hoverable=True)
        self.color = color
        head = tk.Frame(self.body, bg=self.fill)
        head.pack(fill="x")
        ic = tk.Canvas(head, width=18, height=18, bg=self.fill, highlightthickness=0, bd=0)
        ic.pack(side="left")
        draw_icon(ic, icon, 9, 9, 15, color, 1.7)
        label(head, title.upper(), 8, "bold", theme.MUTED, bg=self.fill).pack(side="left", padx=(6, 0))

        content = tk.Frame(self.body, bg=self.fill)
        content.pack(fill="both", expand=True, pady=(2, 0))
        self.visual_holder = tk.Frame(content, bg=self.fill, width=72, height=72)
        self.visual_holder.pack(side="left")
        self.visual_holder.pack_propagate(False)
        right = tk.Frame(content, bg=self.fill)
        right.pack(side="left", fill="both", expand=True, padx=(4, 0))
        self.value = label(right, "—", 16, "bold", theme.TEXT, bg=self.fill)
        self.value.pack(anchor="w", pady=(8, 0))
        self.caption = label(right, "", 8, "normal", theme.MUTED, bg=self.fill,
                             justify="left", wraplength=104)
        self.caption.pack(anchor="w", pady=(2, 0))

        self.viz = None
        if visual == "gauge":
            self.viz = Gauge(self.visual_holder, size=68, color=color, bg=self.fill,
                             show_text=False, thickness=7)
        elif visual == "compass":
            self.viz = Compass(self.visual_holder, size=68, color=color, bg=self.fill, show_speed=False)
        elif visual == "thermo":
            self.viz = Thermo(self.visual_holder, width=17, height=54, color=color, bg=self.fill)
        if self.viz:
            self.viz.pack(pady=2)

    def set(self, value_text, caption_text="", fraction=None, raw=None, direction=None):
        self.value.config(text=value_text)
        self.caption.config(text=caption_text)
        if isinstance(self.viz, Gauge) and fraction is not None:
            self.viz.set(fraction, animate=True)
        elif isinstance(self.viz, Compass) and direction is not None:
            self.viz.set(direction, raw or 0)
        elif isinstance(self.viz, Thermo) and fraction is not None:
            self.viz.set(fraction, color=temp_color(raw))


class DayTile(tk.Canvas):
    def __init__(self, master, day, code, tmax, tmin, prob, is_today, unit="c", bg=theme.CARD):
        super().__init__(master, bg=bg, height=118, width=96, highlightthickness=0, bd=0)
        self.day = day
        self.code = code
        self.tmax = tmax
        self.tmin = tmin
        self.prob = prob or 0
        self.is_today = is_today
        self.unit = unit
        self.bg = bg
        self.hover = False
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _set_hover(self, value):
        self.hover = value
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width() or 96
        h = 126
        if self.hover or self.is_today:
            paint.round_rect(self, 0, 0, w, h, 12,
                             fill=mix(self.bg, theme.ACCENT, 0.12 if self.hover else 0.08), outline="")
        self.create_text(w / 2, 16, text=self.day.upper(), font=theme.font(8, "bold"),
                         fill=theme.ACCENT if self.is_today else theme.MUTED)
        kind = theme.condition_kind(self.code)
        draw_weather_icon(self, kind, w / 2, 47, 27)
        hx = fmt_temp(self.tmax, self.unit)
        lx = fmt_temp(self.tmin, self.unit)
        self.create_text(w / 2 - 12, 82, text=f"{hx}°", anchor="e", font=theme.font(11, "bold"),
                         fill=theme.TEXT)
        self.create_text(w / 2 + 2, 82, text=f"{lx}°", anchor="w", font=theme.font(9),
                         fill=theme.MUTED)
        bar_w = w - 26
        paint.round_rect(self, 13, 100, 13 + bar_w, 104, 2, fill="#1C273D", outline="")
        if self.prob:
            paint.round_rect(self, 13, 100, 13 + max(4, bar_w * self.prob / 100), 104, 2,
                             fill=theme.ACCENT, outline="")
        self.create_text(w / 2, 114, text=f"{self.prob:.0f}% rain", font=theme.font(7),
                         fill=theme.MUTED_DIM)


class ForecastStrip(RoundCard):
    def __init__(self, master, app):
        super().__init__(master, radius=18, pad=16)
        self.app = app
        head = tk.Frame(self.body, bg=self.fill)
        head.pack(fill="x")
        label(head, i18n.t("dash.forecast").upper(), 8, "bold", theme.MUTED,
              bg=self.fill).pack(side="left")
        self.link = tk.Label(head, text=i18n.t("dash.details") + " →",
                             font=theme.font(8, "bold"), fg=theme.ACCENT,
                             bg=self.fill, cursor="hand2")
        self.link.pack(side="right")
        self.link.bind("<Button-1>", lambda e: self.app.go_to("forecast"))
        self.best = label(self.body, "", 8, fg=theme.ACCENT2, bg=self.fill,
                          justify="left", anchor="w")
        self.best.pack(fill="x", pady=(3, 0))
        self.row = tk.Frame(self.body, bg=self.fill)
        self.row.pack(fill="both", expand=True, pady=(6, 0))
        self.tiles = []

    def refresh_data(self):
        for child in self.row.winfo_children():
            child.destroy()
        weather = self.app.weather
        if not weather:
            label(self.row, "Waiting for forecast data…", 9, fg=theme.MUTED, bg=self.fill).pack()
            self.best.config(text="")
            return
        self._show_best(weather)
        daily = weather["daily"]
        unit = self.app.settings.temp_unit()
        for i in range(min(7, len(daily.get("time", [])))):
            from ..utils import day_name
            tile = DayTile(self.row, day_name(daily["time"][i], today=(i == 0)),
                           (daily.get("code") or [0])[i], (daily.get("tmax") or [None])[i],
                           (daily.get("tmin") or [None])[i], (daily.get("prob_max") or [0])[i],
                           i == 0, unit=unit, bg=self.fill)
            tile.pack(side="left", fill="both", expand=True)
            self.tiles.append(tile)

    def _show_best(self, weather):
        hourly = weather.get("hourly") or {}
        times = (hourly.get("time") or [])[:12]
        temp = (hourly.get("temp") or [])[:12]
        prob = (hourly.get("prob") or [])[:12]
        rain = (hourly.get("precip") or [])[:12]
        wind = (hourly.get("wind") or [])[:12]
        uv = (hourly.get("uv") or [])[:12]
        daily = weather.get("daily") or {}
        dates = daily.get("time") or []
        sunrise = daily.get("sunrise") or []
        sunset = daily.get("sunset") or []

        def daylight(stamp):
            day = str(stamp)[:10]
            if day not in dates:
                return True
            idx = dates.index(day)
            try:
                rise, down = str(sunrise[idx])[11:16], str(sunset[idx])[11:16]
            except (IndexError, TypeError):
                return True
            return bool(rise and down) and rise <= str(stamp)[11:16] < down

        best = None
        saw_day = False
        for i in range(max(0, len(times) - 1)):
            vals = [i, i + 1]
            if not daylight(times[i]) or not daylight(times[i + 1]):
                continue
            saw_day = True
            p = max((prob[j] if j < len(prob) and isinstance(prob[j], (int, float)) else 0)
                    for j in vals)
            r = sum((rain[j] if j < len(rain) and isinstance(rain[j], (int, float)) else 0)
                    for j in vals)
            if p >= 55 or r >= 0.6:
                continue
            w = max((wind[j] if j < len(wind) and isinstance(wind[j], (int, float)) else 0)
                    for j in vals)
            u = max((uv[j] if j < len(uv) and isinstance(uv[j], (int, float)) else 0)
                    for j in vals)
            t = sum((temp[j] if j < len(temp) and isinstance(temp[j], (int, float)) else 15)
                    for j in vals) / 2
            score = (100 - p * 0.7 - max(0, w - 20) * 1.5 - max(0, u - 7) * 10
                     - max(0, t - 27) * 6 - max(0, 8 - t) * 4)
            if best is None or score > best[0]:
                best = (score, i, p, w)
        parts = []
        if best:
            _score, i, p, w = best
            start = times[i][11:16]
            try:
                end = (datetime.fromisoformat(times[i]) + timedelta(hours=2)).strftime("%H:%M")
            except (TypeError, ValueError):
                end = times[i + 1][11:16]
            note = i18n.t("dash.best_window", start=start, end=end)
            if w < 20:
                note += " · " + i18n.t("dash.calm")
            parts.append(note)
        else:
            parts.append(i18n.t("dash.no_day_window" if not saw_day else "dash.no_dry_window"))
        commutes = []
        active_key = self.app.settings.place_key(self.app.settings.place)
        places = {self.app.settings.place_key(p): p for p in self.app.settings.places}
        rows = [(active_key, weather)] + [(k, v.get("weather")) for k, v in
                                          (self.app.place_data or {}).items() if k != active_key]
        for key, data in rows[:2]:
            h = (data or {}).get("hourly") or {}
            stamps = h.get("time") or []
            probs = h.get("prob") or []
            for j, stamp in enumerate(stamps):
                if str(stamp)[11:16] == "08:00" and j < len(probs) and isinstance(probs[j], (int, float)):
                    name = short_place(places.get(key) or {}) if key != active_key else ""
                    commutes.append((f"{name} " if name else "") + f"{probs[j]:.0f}%")
                    break
        if commutes:
            parts.append(i18n.t("dash.commute_multi", values=", ".join(commutes)))
        self.best.config(text="  ·  ".join(parts))


class HazardTimeline(RoundCard):
    """48-hour hazard timeline: rain, wind, temperature, UV, air and pollen."""

    ROW_H = 13
    ROW_GAP = 5
    TOP = 4
    # Limits for the timeline colors and the legend table. Each band is
    # (first value, level), with level 0 = Low, 1 = Moderate, 2 = High, 3 = Extreme.
    BANDS = {
        "rain": [(0.2, 0), (1, 1), (5, 2), (10, 3)],
        "rain_chance": [(50, 0), (70, 1)],
        "wind": [(35, 0), (50, 1), (75, 2), (100, 3)],
        "temp_hot": [(35, 2), (40, 3)],
        "uv": [(6, 1), (8, 2), (11, 3)],
        "air": [(100, 1), (150, 2), (200, 3)],
        "pollen": [(50, 1), (200, 2)],
    }
    COLD_LIGHT = -15

    def __init__(self, master, app):
        super().__init__(master, radius=16, pad=12)
        self.app = app
        head = tk.Frame(self.body, bg=self.fill)
        head.pack(fill="x")
        label(head, i18n.t("hazard.title").upper(), 8, "bold", theme.MUTED,
              bg=self.fill).pack(side="left")
        self.note = label(head, "", 7, fg=theme.MUTED_DIM, bg=self.fill)
        self.note.pack(side="right")
        self.canvas = tk.Canvas(self.body, height=132, bg=self.fill,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="x", expand=True, pady=(4, 0))
        self.canvas.bind("<Configure>", lambda e: self._draw())
        self.legend = tk.Frame(self.body, bg=self.fill)
        self._rows = []
        self._now_index = 0
        self._hours = 0

    def refresh_data(self):
        self._rows = []
        self._hours = 0
        place = self.app.settings.place
        key = self.app.settings.place_key(place)
        data = (self.app.place_data or {}).get(key) or {}
        weather = data.get("weather") or self.app.weather or {}
        hourly = weather.get("hourly") or {}
        times = [str(t) for t in (hourly.get("time") or [])[:48]]
        hours = len(times)
        self._hours = hours
        if hours == 0:
            self.note.config(text=i18n.t("hazard.no_data"))
            self._rows = []
            self._build_legend()
            self.canvas.config(height=132)
            self._draw()
            return
        current_hour = str((weather.get("current") or {}).get("time") or times[0])[:13]
        self._now_index = next((i for i, t in enumerate(times) if t[:13] >= current_hour), 0)

        def series(name):
            vals = hourly.get(name) or []
            return [vals[i] if i < len(vals) and isinstance(vals[i], (int, float)) else None
                    for i in range(hours)]

        air = data.get("air") or {}
        air_hourly = air.get("hourly") or {}
        air_times = {str(t)[:13]: i for i, t in enumerate(air_hourly.get("time") or [])}

        def air_series(names):
            out = []
            for stamp in times:
                idx = air_times.get(stamp[:13])
                best = None
                if idx is not None:
                    for name in names:
                        vals = air_hourly.get(name) or []
                        if idx < len(vals) and isinstance(vals[idx], (int, float)):
                            best = max(best or 0, float(vals[idx]))
                out.append(best)
            return out

        precip = series("precip")
        prob = series("prob")
        rain_vals = [(precip[i], prob[i]) for i in range(hours)]
        rows = [("rain", i18n.t("hazard.rain"), rain_vals, self._rain_color)]
        rows.append(("wind", i18n.t("hazard.wind"), series("gust"),
                     lambda v: self._band_color(v, self.BANDS["wind"])))
        temp = series("feels") if any(v is not None for v in series("feels")) else series("temp")
        rows.append(("temp", i18n.t("hazard.temp"), temp, self._temp_color))
        rows.append(("uv", i18n.t("hazard.uv"), series("uv"),
                     lambda v: self._band_color(v, self.BANDS["uv"])))
        air_vals = air_series(("us_aqi", "european_aqi"))
        rows.append(("air", i18n.t("hazard.air"), air_vals,
                     lambda v: self._band_color(v, self.BANDS["air"])))
        pollen_names = [str(p) for p in (self.app.settings.get("allergens", []) or [])]
        pollen_vals = air_series(pollen_names) if pollen_names else [None] * hours
        if any(v is not None for v in pollen_vals):
            rows.append(("pollen", i18n.t("hazard.pollen"), pollen_vals,
                         lambda v: self._band_color(v, self.BANDS["pollen"])))
        self._rows = rows
        self.note.config(text=i18n.t("hazard.window", hours=hours))
        self.canvas.config(height=self.TOP + len(rows) * (self.ROW_H + self.ROW_GAP) + 2)
        self._build_legend()
        self._draw()

    @classmethod
    def _band_level(cls, value, bands):
        level = None
        for start, idx in bands:
            if value >= start:
                level = idx
        return level

    @classmethod
    def _band_color(cls, value, bands):
        level = cls._band_level(value, bands)
        if level is None:
            return None
        return (theme.ACCENT, theme.WARN, theme.SEVERE, theme.EXTREME)[level]

    @classmethod
    def _rain_color(cls, pair):
        precip, prob = pair
        if isinstance(prob, (int, float)) and prob >= cls.BANDS["rain_chance"][0][0]:
            return cls._band_color(prob, cls.BANDS["rain_chance"])
        if precip is None:
            return None
        return cls._band_color(precip, cls.BANDS["rain"])

    @classmethod
    def _temp_color(cls, value):
        if value <= 0:
            return "#5AA9FF" if value <= cls.COLD_LIGHT else theme.ACCENT
        return cls._band_color(value, cls.BANDS["temp_hot"])

    @classmethod
    def _band_cells(cls, bands, fmt, suffix="", dash="—"):
        """Legend cells for a band list, with the same limits as the colors."""
        cells = [dash] * 4
        for i, (start, level) in enumerate(bands):
            end = bands[i + 1][0] if i + 1 < len(bands) else None
            if end is None:
                cells[level] = f"≥ {fmt(start)}{suffix}"
            else:
                cells[level] = f"{fmt(start)}–{fmt(end)}{suffix}"
        return cells

    def _legend_cells(self, key):
        """Limits for each color level, in the units chosen in Settings."""
        settings = self.app.settings
        if key == "rain":
            return self._band_cells(self.BANDS["rain"], lambda v: f"{v:g}", " mm/h")
        if key == "wind":
            unit = settings.wind_unit()
            return self._band_cells(self.BANDS["wind"], lambda v: fmt_speed(v, unit),
                                    " " + speed_unit_label(unit))
        if key == "temp":
            unit = settings.temp_unit()
            cells = self._band_cells(self.BANDS["temp_hot"], lambda v: fmt_temp(v, unit),
                                     temp_unit_label(unit))
            cells[0] = f"≤ {fmt_temp(0, unit, with_unit=True)}"
            return cells
        if key == "uv":
            return self._band_cells(self.BANDS["uv"], str)
        if key == "air":
            return self._band_cells(self.BANDS["air"], str)
        if key == "pollen":
            return self._band_cells(self.BANDS["pollen"], str)
        return ["—"] * 4

    def _build_legend(self):
        """Small table below the timeline that explains the colors."""
        for child in self.legend.winfo_children():
            child.destroy()
        if not self._rows:
            self.legend.pack_forget()
            self.after(20, self._resize_card)
            return
        if not self.legend.winfo_manager():
            self.legend.pack(fill="x", pady=(8, 0))
        fill = self.fill
        label(self.legend, i18n.t("hazard.legend_title").upper(), 7, "bold",
              theme.MUTED, bg=fill).pack(anchor="w")
        grid = tk.Frame(self.legend, bg=fill)
        grid.pack(fill="x", pady=(3, 0))
        grid.grid_columnconfigure(0, weight=0)
        for col in range(1, 5):
            grid.grid_columnconfigure(col, weight=1, uniform="hazard_legend")
        label(grid, i18n.t("hazard.legend_hazard").upper(), 7, "bold", theme.MUTED,
              bg=fill, anchor="w").grid(row=0, column=0, sticky="w", pady=(0, 2))
        levels = (("outdoors.risk_low", theme.ACCENT),
                  ("outdoors.risk_moderate", theme.WARN),
                  ("outdoors.risk_high", theme.SEVERE),
                  ("outdoors.risk_extreme", theme.EXTREME))
        for col, (key, color) in enumerate(levels, start=1):
            cell = tk.Frame(grid, bg=fill)
            cell.grid(row=0, column=col, sticky="w", padx=(8, 0), pady=(0, 2))
            swatch = tk.Frame(cell, bg=color, width=9, height=9)
            swatch.pack(side="left")
            swatch.pack_propagate(False)
            label(cell, i18n.t(key), 7, "bold", theme.MUTED,
                  bg=fill).pack(side="left", padx=(4, 0))
        names = {"air": i18n.t("hazard.legend_air"), "pollen": i18n.t("hazard.legend_pollen")}
        for r, (key, name, _values, _fn) in enumerate(self._rows, start=1):
            label(grid, names.get(key, name), 7, fg=theme.TEXT_SOFT, bg=fill,
                  anchor="w").grid(row=r, column=0, sticky="w", pady=1)
            for col, text in enumerate(self._legend_cells(key), start=1):
                label(grid, text, 7, fg=theme.TEXT_SOFT if text != "—" else theme.MUTED,
                      bg=fill, anchor="w").grid(row=r, column=col, sticky="w",
                                                padx=(8, 0), pady=1)
        cold = fmt_temp(self.COLD_LIGHT, self.app.settings.temp_unit(), with_unit=True)
        note_text = " ".join((i18n.t("hazard.legend_note"),
                               i18n.t("hazard.legend_cold", cold=cold),
                               i18n.t("hazard.legend_rain")))
        note = label(self.legend, note_text, 7, fg=theme.MUTED, bg=fill,
                     anchor="w", justify="left")
        note.pack(fill="x", anchor="w", pady=(4, 0))
        self.legend.bind("<Configure>",
                         lambda e, w=note: w.configure(wraplength=max(160, e.width)))
        self.after(20, self._resize_card)

    def _resize_card(self):
        """Re-measure the card after the legend rows were added or removed."""
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            self.refresh_height()
            self.update_idletasks()
            self.refresh_height()
        except tk.TclError:
            pass

    def _draw(self):
        c = self.canvas
        c.delete("all")
        w = c.winfo_width()
        if w < 80:
            return
        if not self._rows or not self._hours:
            c.create_text(w / 2, 54, text=i18n.t("hazard.no_data"),
                          font=theme.font(8), fill=theme.MUTED_DIM)
            return
        left = 74
        right = 8
        top = self.TOP
        row_h = self.ROW_H
        gap = self.ROW_GAP
        span = max(1, w - left - right)
        cell = span / max(1, self._hours)
        for r, (_key, name, values, color_fn) in enumerate(self._rows):
            y = top + r * (row_h + gap)
            c.create_text(2, y + row_h / 2, text=name, anchor="w", font=theme.font(7),
                          fill=theme.MUTED)
            c.create_rectangle(left, y, left + span, y + row_h, fill=theme.CARD_HI, outline="")
            for i in range(self._hours):
                v = values[i] if i < len(values) else None
                try:
                    color = color_fn(v) if v is not None else None
                except Exception:
                    color = None
                if color:
                    x0 = left + i * cell
                    c.create_rectangle(x0, y, x0 + max(2, cell - 1), y + row_h,
                                       fill=color, outline="")
            # hour ticks every 12 hours
            for i in range(0, self._hours, 12):
                x = left + i * cell
                c.create_line(x, y, x, y + row_h, fill=theme.BG, width=1)
        # current-hour marker
        x_now = left + self._now_index * cell
        bottom = top + len(self._rows) * (row_h + gap)
        c.create_line(x_now, top - 2, x_now, bottom, fill=theme.TEXT, width=1, dash=(2, 2))
        c.create_text(min(w - 4, x_now + 4), 0, text=i18n.t("hazard.now"), anchor="nw",
                      font=theme.font(6, "bold"), fill=theme.TEXT)


class StationStrip(RoundCard):
    """One-line live summary from the home weather station."""

    def __init__(self, master, app):
        super().__init__(master, radius=16, pad=12)
        self.app = app
        head = tk.Frame(self.body, bg=self.fill)
        head.pack(fill="x")
        icon = tk.Canvas(head, width=18, height=18, bg=self.fill, highlightthickness=0, bd=0)
        icon.pack(side="left")
        draw_icon(icon, "home", 9, 9, 15, "#5FD3C4", 1.7)
        label(head, i18n.t("station.title").upper(), 8, "bold", theme.MUTED,
              bg=self.fill).pack(side="left", padx=(6, 0))
        self.note = label(head, "", 7, fg=theme.MUTED_DIM, bg=self.fill)
        self.note.pack(side="right")
        self.value = label(self.body, "", 10, "bold", theme.TEXT_SOFT, bg=self.fill,
                           anchor="w", justify="left")
        self.value.pack(fill="x", anchor="w", pady=(4, 0))

    def refresh_data(self):
        cfg = self.app.settings.get("station", {}) or {}
        if not cfg.get("enabled") or not str(cfg.get("source") or "").strip():
            self.note.config(text=i18n.t("station.off"))
            self.value.config(text=i18n.t("station.off_note"), fg=theme.MUTED)
            return
        data = getattr(self.app, "station_data", None)
        if not isinstance(data, dict):
            self.note.config(text=i18n.t("station.waiting"))
            self.value.config(text=i18n.t("station.waiting_note"), fg=theme.MUTED)
            return
        if data.get("ok") is False:
            self.note.config(text=i18n.t("station.error"))
            self.value.config(text=str(data.get("error") or i18n.t("station.error")),
                              fg=theme.WARN)
            return
        summary = station.station_summary(data, self.app.settings.temp_unit(),
                                          self.app.settings.wind_unit())
        extras = []
        if isinstance(data.get("humidity"), (int, float)):
            extras.append(f"{data['humidity']:.0f}% RH")
        if isinstance(data.get("pressure_hpa"), (int, float)):
            extras.append(f"{data['pressure_hpa']:.0f} hPa")
        if isinstance(data.get("rain_mm"), (int, float)) and "mm" not in summary:
            extras.append(f"{data['rain_mm']:.1f} mm")
        self.value.config(text=(" · ".join([summary] + extras) or i18n.t("station.no_values")),
                          fg=theme.TEXT if station.is_fresh(data) else theme.WARN)
        tag = i18n.t("station.fresh") if station.is_fresh(data) else i18n.t("station.stale")
        self.note.config(text=tag)


class DashboardPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.scroll = ScrollFrame(self, bg=theme.BG)
        self.scroll.pack(fill="both", expand=True)
        content = self.scroll.inner
        content.grid_columnconfigure(0, weight=1)

        self.alert_strip = AlertStrip(content, app)
        self.alert_strip.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.alert_strip.grid_propagate(False)

        self.hero = HeroCard(content, app)
        self.hero.configure(height=250)
        self.hero.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        metrics = tk.Frame(content, bg=theme.BG, height=134)
        metrics.grid(row=2, column=0, sticky="nsew", pady=(0, 8))
        metrics.grid_propagate(False)
        metrics.grid_rowconfigure(0, weight=1)
        for i in range(4):
            metrics.grid_columnconfigure(i, weight=1, uniform="m")
        self.m_feels = MetricCard(metrics, i18n.t("dash.feels"), "thermo", "#FFB35C", "thermo")
        self.m_humidity = MetricCard(metrics, i18n.t("dash.humidity"), "fog", "#4FC3F7", "gauge")
        self.m_wind = MetricCard(metrics, i18n.t("dash.wind"), "wind", "#5FD3C4", "compass")
        self.m_pressure = MetricCard(metrics, i18n.t("dash.pressure"), "gauge", "#B98CFF", "gauge")
        for card in (self.m_feels, self.m_humidity, self.m_wind, self.m_pressure):
            card.configure(height=134)
        for i, card in enumerate((self.m_feels, self.m_humidity, self.m_wind, self.m_pressure)):
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))

        self.hazard = HazardTimeline(content, app)
        self.hazard.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.forecast = ForecastStrip(content, app)
        self.forecast.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        self.station_strip = StationStrip(content, app)
        self.station_strip.grid(row=5, column=0, sticky="ew", pady=(0, 12))
        self._shown = False

    # ------------------------------------------------------------------
    def on_show(self):
        self._shown = True
        self.refresh_data()

    def on_hide(self):
        self._shown = False

    def on_place_changed(self):
        self.refresh_data()

    def refresh_data(self):
        self.alert_strip.refresh_data()
        self.hero.refresh_data()
        self.hazard.refresh_data()
        self.forecast.refresh_data()
        self.station_strip.refresh_data()
        self._refresh_metrics()
        self.after(30, self.scroll.bind_children_wheel)

    def _refresh_metrics(self):
        weather = self.app.weather
        unit = self.app.settings.temp_unit()
        wind_unit = self.app.settings.wind_unit()
        pressure_unit = self.app.settings.pressure_unit()
        if not weather:
            return
        cur = weather["current"]
        feels = cur.get("feels")
        actual = cur.get("temp")
        if feels is not None and actual is not None:
            delta = feels - actual
            if abs(delta) < 0.5:
                note = "Same as the air temperature"
            else:
                delta_text = fmt_temp_delta(abs(delta), unit)
                note = (f"{delta_text}° {'warmer' if delta > 0 else 'colder'} "
                        "than the air temperature")
            self.m_feels.set(f"{fmt_temp(feels, unit)}°", note,
                             fraction=clamp((feels + 25) / 75, 0.02, 1), raw=feels)

        humidity = cur.get("humidity")
        if humidity is not None:
            desc = ("Very dry" if humidity < 30 else "Dry" if humidity < 45 else
                    "Comfortable" if humidity < 65 else "Humid" if humidity < 85 else "Very humid")
            dew = cur.get("dew_point")
            note = f"{desc} · dew point {fmt_temp(dew, unit)}°" if dew is not None else desc
            self.m_humidity.set(f"{humidity:.0f}%", note, fraction=humidity / 100)

        wind = cur.get("wind")
        if wind is not None:
            from ..utils import compass_long
            direction = cur.get("wind_dir")
            note = f"From {compass_long(direction)}"
            gust = cur.get("gust")
            if gust:
                note += f" · gusts {fmt_speed(gust, wind_unit)}"
            self.m_wind.set(f"{fmt_speed(wind, wind_unit)} {speed_unit_label(wind_unit)}",
                            note, raw=wind, direction=direction)

        pressure = cur.get("pressure")
        if pressure is not None:
            trend = "High" if pressure >= 1015 else "Low" if pressure <= 1005 else "Normal"
            self.m_pressure.set(f"{fmt_pressure(pressure, pressure_unit)} {pressure_unit_label(pressure_unit)}",
                                f"{trend} for the area", fraction=clamp((pressure - 970) / 70, 0.05, 1))
