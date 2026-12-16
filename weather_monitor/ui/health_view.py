"""Health page: air quality, pollen, UV, visibility and sea data."""
from __future__ import annotations

import tkinter as tk

from .. import i18n, theme
from ..utils import compass_long, day_name, fmt_temp, human_time_ago, mix
from . import paint
from .icons import draw_icon
from .widgets import RoundCard, label


POLLEN_ROWS = (
    ("grass_pollen", "Grass"),
    ("birch_pollen", "Birch"),
    ("alder_pollen", "Alder"),
    ("olive_pollen", "Olive"),
    ("ragweed_pollen", "Ragweed"),
    ("mugwort_pollen", "Mugwort"),
)


def pollen_word(value) -> tuple[str, str]:
    if value is None:
        return "—", theme.MUTED
    if value < 10:
        return "Low", theme.OK
    if value < 50:
        return "Moderate", theme.WARN
    if value < 200:
        return "High", theme.SEVERE
    return "Very high", theme.EXTREME


class LineMini(tk.Canvas):
    """Small line chart for the air quality forecast."""

    def __init__(self, master, height=52, bg=theme.CARD):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.h = height
        self.bg = bg
        self.times = []
        self.values = []
        self.bind("<Configure>", lambda e: self._draw())

    def set_data(self, times, values):
        self.times = list(times)[:24]
        self.values = list(values)[:24]
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.h
        if w < 30:
            return
        pairs = [(t, v) for t, v in zip(self.times, self.values)
                 if isinstance(v, (int, float))]
        if len(pairs) < 2 or not any(v > 0 for _t, v in pairs):
            self.create_text(w / 2, h / 2, text=i18n.t("health.no_data"), font=theme.font(8),
                             fill=theme.MUTED_DIM)
            return
        values = [v for _t, v in pairs]
        lo, hi = min(values), max(values)
        span = max(4.0, hi - lo)
        pad_l, pad_r, pad_t, pad_b = 4, 4, 8, 14
        n = len(pairs)
        step = (w - pad_l - pad_r) / max(1, n - 1)
        points = []
        for i, (_t, v) in enumerate(pairs):
            x = pad_l + i * step
            y = pad_t + (h - pad_t - pad_b) * (1 - (v - lo) / span)
            points.extend((x, y))
        area = points + [points[-2], h - pad_b, points[0], h - pad_b]
        self.create_polygon(area, fill=mix(self.bg, theme.ACCENT, 0.13), outline="")
        self.create_line(points, fill=theme.ACCENT, width=2, smooth=True, splinesteps=12)
        self.create_text(2, h - 7, text=str(pairs[0][0])[11:16], anchor="w",
                         font=theme.font(7), fill=theme.MUTED_DIM)
        self.create_text(w - 2, h - 7, text=str(pairs[-1][0])[11:16], anchor="e",
                         font=theme.font(7), fill=theme.MUTED_DIM)
        self.create_text(w - 2, 7, text=f"max {hi:.0f}", anchor="e", font=theme.font(7),
                         fill=theme.MUTED)


class HealthPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=3, minsize=270)
        self.grid_rowconfigure(2, weight=2, minsize=220)

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("health.title"), 16, "bold", theme.TEXT).pack(side="left")
        self.place_chip = tk.Label(head, text="", font=theme.font(8, "bold"),
                                   fg=theme.ACCENT, bg=theme.BG)
        self.place_chip.pack(side="left", padx=10)
        self.updated = tk.Label(head, text="", font=theme.font(8), fg=theme.MUTED, bg=theme.BG)
        self.updated.pack(side="right")

        top = tk.Frame(self, bg=theme.BG)
        top.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        top.grid_columnconfigure(0, weight=2)
        top.grid_columnconfigure(1, weight=1)
        top.grid_rowconfigure(0, weight=1)

        # ---------------------------------------------------------- air
        air_card = RoundCard(top, radius=18, pad=18)
        air_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.air_fill = air_card.fill
        a_head = tk.Frame(air_card.body, bg=air_card.fill)
        a_head.pack(fill="x")
        icon = tk.Canvas(a_head, width=18, height=18, bg=air_card.fill, highlightthickness=0, bd=0)
        icon.pack(side="left")
        draw_icon(icon, "fog", 9, 9, 15, theme.ACCENT, 1.7)
        label(a_head, i18n.t("health.air").upper(), 8, "bold", theme.MUTED,
              bg=air_card.fill).pack(side="left", padx=(8, 0))
        self.aqi_badge = label(a_head, "", 8, "bold", theme.MUTED, bg=air_card.fill)
        self.aqi_badge.pack(side="right")

        body = tk.Frame(air_card.body, bg=air_card.fill)
        body.pack(fill="both", expand=True, pady=(8, 0))
        left = tk.Frame(body, bg=air_card.fill)
        left.pack(side="left", anchor="n")
        self.aqi_value = label(left, "—", 42, "bold", theme.TEXT, bg=air_card.fill)
        self.aqi_value.pack(anchor="w")
        self.aqi_label = label(left, "", 10, "bold", theme.MUTED, bg=air_card.fill)
        self.aqi_label.pack(anchor="w")
        self.aqi_kind = label(left, i18n.t("health.aqi"), 8, fg=theme.MUTED_DIM, bg=air_card.fill)
        self.aqi_kind.pack(anchor="w", pady=(2, 0))
        self.aqi_advice = label(left, "", 9, fg=theme.TEXT_SOFT, bg=air_card.fill,
                                wraplength=300, justify="left")
        self.aqi_advice.pack(anchor="w", pady=(8, 0))

        right = tk.Frame(body, bg=air_card.fill)
        right.pack(side="right", anchor="n", padx=(18, 0))
        self.us_aqi = self._stat(right, i18n.t("health.us_aqi"))
        self.pm25 = self._stat(right, i18n.t("health.pm25"))
        self.pm10 = self._stat(right, i18n.t("health.pm10"))
        self.ozone = self._stat(right, i18n.t("health.ozone"))
        self.air_note = label(air_card.body, "", 8, fg=theme.WARN, bg=air_card.fill,
                              wraplength=640, justify="left")
        self.air_note.pack(anchor="w", pady=(6, 0))
        aq_head = tk.Frame(air_card.body, bg=air_card.fill)
        aq_head.pack(fill="x", pady=(6, 0))
        label(aq_head, i18n.t("health.air_forecast").upper(), 7, "bold", theme.MUTED,
              bg=air_card.fill).pack(side="left")
        self.air_chart = LineMini(air_card.body, height=48, bg=air_card.fill)
        self.air_chart.pack(fill="x", expand=True)

        # ---------------------------------------------------------- pollen
        pollen_card = RoundCard(top, radius=18, pad=18)
        pollen_card.grid(row=0, column=1, sticky="nsew")
        self.pollen_fill = pollen_card.fill
        p_head = tk.Frame(pollen_card.body, bg=pollen_card.fill)
        p_head.pack(fill="x")
        p_icon = tk.Canvas(p_head, width=18, height=18, bg=pollen_card.fill,
                           highlightthickness=0, bd=0)
        p_icon.pack(side="left")
        draw_icon(p_icon, "sun", 9, 9, 15, theme.WARN, 1.7)
        label(p_head, i18n.t("health.pollen").upper(), 8, "bold", theme.MUTED,
              bg=pollen_card.fill).pack(side="left", padx=(8, 0))
        self.pollen_rows = {}
        self.pollen_note = label(pollen_card.body, "", 8, fg=theme.MUTED_DIM,
                                 bg=pollen_card.fill, wraplength=280, justify="left")
        for key, name in POLLEN_ROWS:
            row = tk.Frame(pollen_card.body, bg=pollen_card.fill)
            row.pack(fill="x", pady=2)
            label(row, name, 9, fg=theme.TEXT_SOFT, bg=pollen_card.fill).pack(side="left")
            value = label(row, "—", 9, "bold", theme.MUTED, bg=pollen_card.fill)
            value.pack(side="right")
            self.pollen_rows[key] = value
        self.pollen_note.pack(anchor="w", pady=(8, 0))
        self.pollen_forecast = label(pollen_card.body, "", 8, fg=theme.TEXT_SOFT,
                                     bg=pollen_card.fill, wraplength=300, justify="left")
        self.pollen_forecast.pack(anchor="w", pady=(6, 0))

        # ---------------------------------------------------------- UV / sea
        bottom = tk.Frame(self, bg=theme.BG)
        bottom.grid(row=2, column=0, sticky="nsew")
        bottom.grid_columnconfigure(0, weight=1)
        bottom.grid_columnconfigure(1, weight=1)
        bottom.grid_rowconfigure(0, weight=1)

        uv_card = RoundCard(bottom, radius=18, pad=18)
        uv_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.uv_fill = uv_card.fill
        u_head = tk.Frame(uv_card.body, bg=uv_card.fill)
        u_head.pack(fill="x")
        u_icon = tk.Canvas(u_head, width=18, height=18, bg=uv_card.fill, highlightthickness=0, bd=0)
        u_icon.pack(side="left")
        draw_icon(u_icon, "sun", 9, 9, 15, theme.WARN, 1.7)
        label(u_head, i18n.t("health.uv").upper(), 8, "bold", theme.MUTED,
              bg=uv_card.fill).pack(side="left", padx=(8, 0))
        grid = tk.Frame(uv_card.body, bg=uv_card.fill)
        grid.pack(fill="both", expand=True, pady=(8, 0))
        self.uv_value = self._big(grid, "—", i18n.t("health.uv"))
        self.vis_value = self._big(grid, "—", i18n.t("health.visibility"))
        self.dew_value = self._big(grid, "—", "Dew point")
        self.uv_advice = label(uv_card.body, "", 8, fg=theme.MUTED, bg=uv_card.fill,
                               wraplength=430, justify="left")
        self.uv_advice.pack(anchor="w", pady=(4, 0))

        sea_card = RoundCard(bottom, radius=18, pad=18)
        sea_card.grid(row=0, column=1, sticky="nsew")
        self.sea_fill = sea_card.fill
        s_head = tk.Frame(sea_card.body, bg=sea_card.fill)
        s_head.pack(fill="x")
        s_icon = tk.Canvas(s_head, width=18, height=18, bg=sea_card.fill, highlightthickness=0, bd=0)
        s_icon.pack(side="left")
        draw_icon(s_icon, "wave", 9, 9, 15, "#4FC3F7", 1.7)
        label(s_head, i18n.t("health.marine").upper(), 8, "bold", theme.MUTED,
              bg=sea_card.fill).pack(side="left", padx=(8, 0))
        sgrid = tk.Frame(sea_card.body, bg=sea_card.fill)
        sgrid.pack(fill="both", expand=True, pady=(8, 0))
        self.wave_value = self._big(sgrid, "—", i18n.t("health.waves"))
        self.period_value = self._big(sgrid, "—", i18n.t("health.period"))
        self.sea_value = self._big(sgrid, "—", i18n.t("health.sea_temp"))
        self.sea_dir = label(sea_card.body, "", 8, fg=theme.MUTED, bg=sea_card.fill)
        self.sea_dir.pack(anchor="w")

    # ------------------------------------------------------------------ helpers
    def _stat(self, parent, title: str) -> tk.Label:
        row = tk.Frame(parent, bg=self.air_fill)
        row.pack(fill="x", pady=2)
        label(row, title, 8, fg=theme.MUTED, bg=self.air_fill).pack(side="left")
        value = label(row, "—", 9, "bold", theme.TEXT, bg=self.air_fill)
        value.pack(side="right", padx=(18, 0))
        return value

    def _big(self, parent, value: str, title: str) -> tk.Label:
        box = tk.Frame(parent, bg=parent["bg"])
        box.pack(side="left", fill="both", expand=True)
        big = label(box, value, 19, "bold", theme.TEXT, bg=parent["bg"])
        big.pack(anchor="w")
        label(box, title.upper(), 7, "bold", theme.MUTED, bg=parent["bg"]).pack(anchor="w")
        return big

    # ------------------------------------------------------------------ data
    def on_show(self) -> None:
        self.refresh_data()

    def on_hide(self) -> None:
        pass

    def on_place_changed(self) -> None:
        self.refresh_data()

    def refresh_data(self) -> None:
        place = self.app.settings.place
        self.place_chip.config(text=place.get("name") or i18n.t("app.no_location"))
        key = self.app.settings.place_key(place)
        data = (self.app.place_data or {}).get(key, {})
        air = data.get("air")
        marine = data.get("marine")
        weather = data.get("weather") or self.app.weather or {}
        cur = weather.get("current") or {}
        self._now_key = str(cur.get("time") or "")[:13]
        if self.app.last_update:
            self.updated.config(text=f"{i18n.t('app.updated')} "
                                     f"{human_time_ago(__import__('time').time() - self.app.last_update)}")
        self._show_air(air)
        self._show_pollen(air)
        self._show_uv(cur)
        self._show_marine(marine, cur)

    def _show_air(self, air) -> None:
        cur = (air or {}).get("current") or {}
        unavailable = (not air) or bool(air.get("unavailable"))
        stale = bool(air and air.get("stale"))
        note = ""
        note_color = theme.WARN
        if unavailable and not stale:
            self.aqi_value.config(text="—", fg=theme.MUTED)
            self.aqi_label.config(text=i18n.t("health.no_data"), fg=theme.MUTED)
            self.aqi_badge.config(text=i18n.t("health.no_data").upper(), fg=theme.MUTED)
            self.us_aqi.config(text="—")
            for widget in (self.pm25, self.pm10, self.ozone):
                widget.config(text="—")
            self.air_note.config(text=i18n.t("health.no_air"), fg=theme.WARN)
            self.aqi_advice.config(text="")
            self.air_chart.set_data([], [])
            return
        eu = cur.get("european_aqi")
        us = cur.get("us_aqi")
        value = eu if isinstance(eu, (int, float)) and eu > 0 else (us if isinstance(us, (int, float)) and us > 0 else None)
        if value is None:
            self.aqi_value.config(text="—", fg=theme.MUTED)
            self.aqi_label.config(text=i18n.t("health.no_data"), fg=theme.MUTED)
            self.aqi_badge.config(text=i18n.t("health.no_data").upper(), fg=theme.MUTED)
        else:
            word, color = theme.aqi_label(value)
            self.aqi_value.config(text=f"{value:.0f}", fg=color)
            self.aqi_label.config(text=word, fg=color)
            self.aqi_badge.config(text=word.upper(), fg=color)
        self.us_aqi.config(text=f"{us:.0f}" if isinstance(us, (int, float)) and us > 0 else "—")
        for widget, key, unit in ((self.pm25, "pm2_5", "µg/m³"),
                                  (self.pm10, "pm10", "µg/m³"),
                                  (self.ozone, "ozone", "µg/m³")):
            val = cur.get(key)
            widget.config(text=f"{val:.1f} {unit}" if isinstance(val, (int, float)) and val > 0 else "—")
        if stale:
            seconds = air.get("stale_seconds") or 0
            age = human_time_ago(max(0, float(seconds)))
            note = i18n.t("health.stale_air", age=age)
            note_color = theme.WARN
        self.air_note.config(text=note, fg=note_color)
        if value is None:
            advice = ""
        elif value <= 20:
            advice = i18n.t("health.advice_good")
        elif value <= 40:
            advice = i18n.t("health.advice_fair")
        elif value <= 60:
            advice = i18n.t("health.advice_moderate")
        elif value <= 80:
            advice = i18n.t("health.advice_poor")
        else:
            advice = i18n.t("health.advice_bad")
        self.aqi_advice.config(text=advice)
        self._show_air_forecast(air)

    def _show_air_forecast(self, air) -> None:
        hourly = (air or {}).get("hourly") or {}
        times = hourly.get("time") or []
        values = hourly.get("european_aqi") or []
        if not any(isinstance(v, (int, float)) and v > 0 for v in values):
            values = hourly.get("us_aqi") or []
        start = 0
        now = getattr(self, "_now_key", "")
        for i, stamp in enumerate(times):
            if str(stamp)[:13] >= now:
                start = i
                break
        self.air_chart.set_data(times[start:start + 24], values[start:start + 24])

    def _show_pollen(self, air) -> None:
        cur = (air or {}).get("current") or {}
        found = False
        for key, _name in POLLEN_ROWS:
            val = cur.get(key)
            word, color = pollen_word(val)
            self.pollen_rows[key].config(text=word if val is not None else "—", fg=color)
            found = found or val is not None
        self.pollen_note.config(text="" if found else i18n.t("health.pollen_note"))
        self._show_pollen_forecast(air)

    def _show_pollen_forecast(self, air) -> None:
        hourly = (air or {}).get("hourly") or {}
        times = hourly.get("time") or []
        rows = {key: hourly.get(key) or [] for key, _name in POLLEN_ROWS}
        days = {}
        for i, stamp in enumerate(times[:72]):
            vals = [series[i] for series in rows.values()
                    if i < len(series) and isinstance(series[i], (int, float))]
            if not vals:
                continue
            day = str(stamp)[:10]
            days[day] = max(days.get(day, 0), max(vals))
        parts = []
        for day, value in list(days.items())[:3]:
            word, _color = pollen_word(value)
            try:
                name = day_name(day, today=(day == str(times[0])[:10]))
            except Exception:
                name = day[5:]
            parts.append(f"{name} {word.lower()}")
        self.pollen_forecast.config(
            text=(i18n.t("health.pollen_forecast") + "  " + " · ".join(parts)) if parts else "")

    def _show_uv(self, cur) -> None:
        uv = cur.get("uv")
        word, color = theme.uv_label(uv)
        self.uv_value.config(text=f"{uv:.1f}" if isinstance(uv, (int, float)) else "—",
                             fg=color)
        self.uv_advice.config(text=f"{word}. {i18n.t('health.uv_advice')}"
                              if isinstance(uv, (int, float)) else "")
        vis = cur.get("visibility")
        self.vis_value.config(text=f"{vis / 1000:.1f} km" if isinstance(vis, (int, float)) else "—")
        dew = cur.get("dew_point")
        self.dew_value.config(text=fmt_temp(dew, self.app.settings.temp_unit(), 1, with_unit=True))

    def _show_marine(self, marine, cur) -> None:
        mc = (marine or {}).get("current") or {}
        wave = mc.get("wave_height")
        self.wave_value.config(text=f"{wave:.1f} m" if isinstance(wave, (int, float)) else "—")
        period = mc.get("wave_period")
        self.period_value.config(text=f"{period:.0f} s" if isinstance(period, (int, float)) else "—")
        sea = mc.get("sea_surface_temperature")
        self.sea_value.config(text=fmt_temp(sea, self.app.settings.temp_unit(), 1, with_unit=True))
        direction = mc.get("wave_direction")
        self.sea_dir.config(text=(f"Waves from {compass_long(direction)}" if isinstance(direction, (int, float))
                                  else i18n.t("health.no_marine")))
