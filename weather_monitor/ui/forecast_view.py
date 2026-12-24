"""Forecast page: 24-hour curve and the week ahead in detail."""
from __future__ import annotations

import tkinter as tk

from .. import diary, i18n, theme
from ..utils import (clamp, day_name, fmt_speed, fmt_temp, hour_label, mix, speed_unit_label,
                     temp_unit_label)
from . import paint
from .dashboard import temp_color
from .scene import BarMeter, Sparkline, draw_weather_icon
from .widgets import Chip, RoundCard, ScrollFrame, label


def pressure_text(value):
    return f"{value:.0f}" if value is not None else "--"


class WeekRow(tk.Canvas):
    def __init__(self, master, height=46, bg=theme.CARD):
        super().__init__(master, bg=bg, height=height, highlightthickness=0, bd=0)
        self.h = height
        self.bg = bg
        self.data = None
        self.range = (0, 1)
        self.hover = False
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Configure>", lambda e: self._draw())

    def _hover(self, value):
        self.hover = value
        self._draw()

    def set(self, data, week_range):
        self.data = data
        self.range = week_range
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.h
        if w < 40 or not self.data:
            return
        if self.hover:
            paint.round_rect(self, 0, 2, w, h - 2, 10, fill=mix(self.bg, theme.CARD_HI, 0.55), outline="")
        d = self.data
        self.create_text(8, h / 2, text=d["day"].upper(), anchor="w", font=theme.font(9, "bold"),
                         fill=theme.ACCENT if d["today"] else theme.TEXT_SOFT)
        draw_weather_icon(self, theme.condition_kind(d["code"]), 88, h / 2, 22)
        self.create_text(118, h / 2, text=d["condition"], anchor="w", font=theme.font(9),
                         fill=theme.TEXT_SOFT)
        self.create_text(w - 190, h / 2, text=d.get("spread") or "—", anchor="e",
                         font=theme.font(8), fill=d.get("conf_color") or theme.MUTED_DIM)
        # temperature range bar
        x0, x1 = w - 400, w - 270
        lo, hi = self.range
        span = max(1.0, hi - lo)
        bx0 = x0 + (d["min"] - lo) / span * (x1 - x0)
        bx1 = x0 + (d["max"] - lo) / span * (x1 - x0)
        self.create_line(x0, h / 2, x1, h / 2, fill="#1E2940", width=4, capstyle="round")
        if bx1 - bx0 < 6:
            bx1 = bx0 + 6
        self.create_line(bx0, h / 2, bx1, h / 2, fill=temp_color((d["min"] + d["max"]) / 2),
                         width=6, capstyle="round")
        self.create_text(bx0 - 6, h / 2, text=f"{d['min_show']}°", anchor="e",
                         font=theme.font(8), fill=theme.MUTED)
        self.create_text(bx1 + 6, h / 2, text=f"{d['max_show']}°", anchor="w",
                         font=theme.font(9, "bold"), fill=theme.TEXT)
        # rain and wind
        self.create_text(w - 130, h / 2, text=f"{d['prob']:.0f}%", anchor="e",
                         font=theme.font(9), fill=theme.ACCENT)
        self.create_text(w - 8, h / 2, text=d["wind"], anchor="e", font=theme.font(9),
                         fill=theme.MUTED)


class StatTile(tk.Frame):
    def __init__(self, master, title, icon, color=theme.ACCENT):
        super().__init__(master, bg=theme.CARD)
        self.columnconfigure(0, weight=1)
        top = tk.Frame(self, bg=theme.CARD)
        top.grid(row=0, column=0, sticky="ew")
        self.canvas = tk.Canvas(top, width=16, height=16, bg=theme.CARD, highlightthickness=0, bd=0)
        self.canvas.pack(side="left")
        from .icons import draw_icon
        draw_icon(self.canvas, icon, 8, 8, 13, color, 1.6)
        label(top, title.upper(), 7, "bold", theme.MUTED, bg=theme.CARD).pack(side="left", padx=4)
        self.value = label(self, "—", 13, "bold", theme.TEXT, bg=theme.CARD)
        self.value.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.sub = label(self, "", 7, fg=theme.MUTED, bg=theme.CARD)
        self.sub.grid(row=2, column=0, sticky="w")


class ForecastPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=2, minsize=196)
        self.grid_rowconfigure(2, weight=5, minsize=300)

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        head.grid_columnconfigure(0, weight=1)
        self.chart_card = RoundCard(head, radius=18, pad=16)
        self.chart_card.grid(row=0, column=0, sticky="nsew")
        top = tk.Frame(self.chart_card.body, bg=self.chart_card.fill)
        top.pack(fill="x")
        label(top, i18n.t("forecast.hours").upper(), 8, "bold", theme.MUTED,
              bg=self.chart_card.fill).pack(side="left")
        self.confidence = Chip(top, "", theme.MUTED, bg=self.chart_card.fill, height=22)
        self.confidence.pack(side="left", padx=(10, 0))
        self.summary = label(top, "", 8, fg=theme.TEXT_SOFT, bg=self.chart_card.fill)
        self.summary.pack(side="right")
        self.chart = Sparkline(self.chart_card.body, height=150, bg=self.chart_card.fill)
        self.chart.pack(fill="both", expand=True, pady=(6, 0))

        stats = tk.Frame(self, bg=theme.BG, height=88)
        stats.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        stats.grid_propagate(False)
        for i in range(5):
            stats.grid_columnconfigure(i, weight=1, uniform="s")
        specs = (("s_rain", i18n.t("forecast.rain"), "radar", theme.ACCENT),
                 ("s_snow", i18n.t("forecast.snow"), "snow", "#9ED0FF"),
                 ("s_uv", i18n.t("forecast.uv"), "sun", theme.WARN),
                 ("s_wind", i18n.t("forecast.max_wind"), "wind", "#5FD3C4"),
                 ("s_sun", i18n.t("forecast.daylight"), "sun", "#FFC857"))
        for i, (attr, title, icon, color) in enumerate(specs):
            card = RoundCard(stats, radius=14, pad=12)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            tile = StatTile(card.body, title, icon, color)
            tile.pack(fill="both", expand=True)
            setattr(self, attr, tile)

        list_card = RoundCard(self, radius=18, pad=14)
        list_card.grid(row=2, column=0, sticky="nsew")
        ltop = tk.Frame(list_card.body, bg=list_card.fill)
        ltop.pack(fill="x")
        label(ltop, i18n.t("forecast.week").upper(), 8, "bold", theme.MUTED,
              bg=list_card.fill).pack(side="left")
        label(ltop, "spread °C/mm   rain %   max wind", 8, fg=theme.MUTED_DIM,
              bg=list_card.fill).pack(side="right")
        self.climate_note = label(list_card.body, "", 8, fg=theme.TEXT_SOFT, bg=list_card.fill,
                                  justify="left", anchor="w")
        self.climate_note.pack(fill="x", pady=(2, 0))
        self.report = label(list_card.body, "", 8, "bold", theme.ACCENT2, bg=list_card.fill,
                            justify="left", anchor="w")
        self.report.pack(fill="x", pady=(3, 0))
        self.scroll = ScrollFrame(list_card.body, bg=list_card.fill)
        self.scroll.pack(fill="both", expand=True, pady=(6, 0))
        self.rows = []
        for _ in range(7):
            row = WeekRow(self.scroll.inner, bg=list_card.fill)
            row.pack(fill="x", pady=1)
            self.rows.append(row)
        self.fill_color = list_card.fill

    def on_show(self):
        self.app.load_climate()
        self.refresh_data()

    def on_hide(self):
        pass

    def on_place_changed(self):
        self.refresh_data()

    def refresh_data(self):
        weather = self.app.weather
        if not weather:
            return
        unit = self.app.settings.temp_unit()
        wind_unit = self.app.settings.wind_unit()
        daily = weather["daily"]
        hourly = weather["hourly"]
        times = (hourly.get("time") or [])[:24]
        temps = (hourly.get("temp") or [])[:24]
        precip = (hourly.get("precip") or [])[:24]
        self.chart.set_data(times, temps, precip)
        if temps:
            hi = max(t for t in temps if t is not None)
            lo = min(t for t in temps if t is not None)
            total = sum(p for p in precip if p)
            self.summary.config(text=f"{fmt_temp(lo, unit)}° to {fmt_temp(hi, unit)}° · {total:.1f} mm rain")

        rain = (daily.get("precip_sum") or [0])[0]
        prob = (daily.get("prob_max") or [0])[0]
        uv = (daily.get("uv_max") or [0])[0]
        wind = (daily.get("wind_max") or [0])[0]
        gust = (daily.get("gust_max") or [0])[0]
        wind = wind if wind is not None else 0
        gust = gust if gust is not None else 0
        try:
            sunrise = weather["daily"]["sunrise"][0][11:16]
            sunset = weather["daily"]["sunset"][0][11:16]
        except (KeyError, IndexError, TypeError):
            sunrise = sunset = "--:--"
        self.s_rain.value.config(text=f"{rain:.1f} mm" if rain is not None else "--")
        self.s_rain.sub.config(text=f"{prob:.0f}% chance" if prob is not None else "—")
        snow_days = daily.get("snow_sum") or []
        snow_today = snow_days[0] if len(snow_days) > 0 and isinstance(snow_days[0], (int, float)) else None
        snow_tomorrow = snow_days[1] if len(snow_days) > 1 and isinstance(snow_days[1], (int, float)) else None
        self.s_snow.value.config(text=f"{snow_today:.1f} cm" if snow_today is not None else "—")
        self.s_snow.sub.config(
            text=(f"{i18n.t('outdoors.solar_tomorrow')} {snow_tomorrow:.1f} cm"
                  if snow_tomorrow is not None else "—"))
        uv_text, uv_color = theme.uv_label(uv)
        self.s_uv.value.config(text=f"{uv:.1f}" if uv is not None else "--", fg=uv_color)
        self.s_uv.sub.config(text=uv_text)
        self.s_wind.value.config(text=f"{fmt_speed(wind, wind_unit)} {speed_unit_label(wind_unit)}")
        self.s_wind.sub.config(text=f"gusts {fmt_speed(gust, wind_unit)}")
        self.s_sun.value.config(text=f"{sunrise} – {sunset}")
        self.s_sun.sub.config(text="local time")
        self._show_confidence(daily)
        self._show_climate(daily)
        self._show_report_card()

        week_lo = min((t for t in (daily.get("tmin") or []) if t is not None), default=0)
        week_hi = max((t for t in (daily.get("tmax") or []) if t is not None), default=1)
        for i, row in enumerate(self.rows):
            if i >= len(daily.get("time", [])):
                row.set(None, (week_lo, week_hi))
                continue
            conf = self._conf_day(daily["time"][i]) or {}
            row.set({
                "day": day_name(daily["time"][i], today=(i == 0)),
                "today": i == 0,
                "code": (daily.get("code") or [0])[i],
                "condition": theme.condition_text((daily.get("code") or [0])[i]),
                "min": (daily.get("tmin") or [0])[i] or 0,
                "max": (daily.get("tmax") or [0])[i] or 0,
                "min_show": fmt_temp((daily.get("tmin") or [0])[i], unit),
                "max_show": fmt_temp((daily.get("tmax") or [0])[i], unit),
                "prob": (daily.get("prob_max") or [0])[i] or 0,
                "wind": f"{fmt_speed((daily.get('wind_max') or [0])[i], wind_unit)} {speed_unit_label(wind_unit)}",
                "spread": (f"±{conf.get('temp', 0):.1f}°/{conf.get('rain', 0):.0f}mm"
                           if conf else "—"),
                "conf_color": (theme.OK if conf.get("level") == "high"
                               else theme.WARN if conf.get("level") == "medium"
                               else theme.EXTREME if conf else theme.MUTED_DIM),
            }, (week_lo, week_hi))

    def _show_report_card(self):
        place = self.app.settings.place
        card = diary.report_card(place, 7)
        days = card.get("days") or 0
        if not days or card.get("high_mae") is None:
            self.report.config(text=i18n.t("forecast.report_wait"))
            return
        unit = self.app.settings.temp_unit()
        factor = 9 / 5 if unit == "f" else 1.0
        wind_unit = self.app.settings.wind_unit()
        parts = [i18n.t("forecast.report_days", days=days)]
        parts.append(i18n.t("forecast.report_high",
                            value=f"{card['high_mae'] * factor:.1f}"))
        if card.get("low_mae") is not None:
            parts.append(i18n.t("forecast.report_low",
                                value=f"{card['low_mae'] * factor:.1f}"))
        if card.get("rain_mae") is not None:
            parts.append(i18n.t("forecast.report_rain", value=f"{card['rain_mae']:.1f}"))
        if card.get("wind_mae") is not None:
            parts.append(i18n.t("forecast.report_wind",
                                value=f"{fmt_speed(card['wind_mae'], wind_unit)}",
                                unit=speed_unit_label(wind_unit)))
        if card.get("rain_hit_pct") is not None:
            parts.append(i18n.t("forecast.report_hits",
                                value=f"{card['rain_hit_pct']:.0f}"))
        self.report.config(text=" ".join(parts))

    def _conf_day(self, date):
        data = self.app.confidence or {}
        return (data.get("by_date") or {}).get(str(date)[:10])

    def _show_confidence(self, daily):
        data = self.app.confidence
        if not data:
            self.confidence.set(i18n.t("forecast.confidence", level="—"), theme.MUTED)
            return
        level = data.get("level") or "medium"
        color = theme.OK if level == "high" else theme.WARN if level == "medium" else theme.EXTREME
        self.confidence.set(
            i18n.t("forecast.confidence", level=i18n.t(f"confidence.{level}")), color)

    def _show_climate(self, daily):
        normal = self.app.climate
        if not normal:
            self.climate_note.config(text=i18n.t("forecast.climate_wait"))
            self.app.load_climate()
            return
        highs = [v for v in (daily.get("tmax") or [])[:7] if isinstance(v, (int, float))]
        rain = sum(v for v in (daily.get("precip_sum") or [])[:7]
                   if isinstance(v, (int, float)))
        if not highs:
            self.climate_note.config(text="")
            return
        diff = sum(highs) / len(highs) - float(normal.get("temp") or 0)
        unit = self.app.settings.temp_unit()
        delta = abs(diff) * (9 / 5 if unit == "f" else 1)
        years = f"{normal.get('first_year')}–{normal.get('last_year')}"
        if abs(diff) < 1.0:
            temp_line = i18n.t("forecast.climate_close", years=years)
        elif diff > 0:
            temp_line = i18n.t("forecast.climate_warmer", delta=f"{delta:.1f}", years=years)
        else:
            temp_line = i18n.t("forecast.climate_cooler", delta=f"{delta:.1f}", years=years)
        usual = float(normal.get("rain") or 0)
        if abs(rain - usual) <= max(3.0, usual * 0.35):
            rain_line = i18n.t("forecast.rain_usual", rain=f"{rain:.0f}", usual=f"{usual:.0f}")
        else:
            rain_line = i18n.t(
                "forecast.rain_wetter" if rain > usual else "forecast.rain_drier",
                rain=f"{rain:.0f}", usual=f"{usual:.0f}")
        self.climate_note.config(text=f"{temp_line} · {rain_line}")
