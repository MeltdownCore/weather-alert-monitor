"""Outdoors page: snow, river, tides, cyclones, smoke, garden, solar and indoor."""
from __future__ import annotations

import time
import tkinter as tk

from .. import garden as garden_mod
from .. import i18n, indoor as indoor_mod, snow as snow_mod, theme
from ..utils import fmt_speed, fmt_temp, human_time_ago, speed_unit_label
from . import paint
from .icons import draw_icon
from .widgets import Chip, RoundCard, ScrollFrame, Toggle, label


def _risk_chip(chip: Chip, level: str, bg: str) -> None:
    level = str(level or "none")
    if level in ("none", "", "unknown", "no_data"):
        text, color = i18n.t("common.none"), theme.MUTED
    else:
        text = i18n.t(f"outdoors.risk_{level}")
        color = {"low": theme.ACCENT, "watch": theme.WARN, "moderate": theme.WARN,
                 "high": theme.EXTREME, "severe": theme.EXTREME,
                 "extreme": theme.EXTREME}.get(level, theme.MUTED)
    chip.set(text, color)


class OutdoorsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._cards: dict[str, dict] = {}
        self._entries: dict[str, tk.Entry] = {}

        head = tk.Frame(self, bg=theme.BG)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        label(head, i18n.t("nav.outdoors"), 16, "bold", theme.TEXT).pack(side="left")
        label(head, i18n.t("outdoors.subtitle"), 9, fg=theme.MUTED,
              bg=theme.BG).pack(side="left", padx=(12, 0))
        self.updated = label(head, "", 8, fg=theme.MUTED, bg=theme.BG)
        self.updated.pack(side="right")

        self.scroll = ScrollFrame(self, bg=theme.BG)
        self.scroll.grid(row=1, column=0, sticky="nsew")
        self._build_snow()
        self._build_river()
        self._build_tides()
        self._build_cyclones()
        self._build_smoke()
        self._build_garden()
        self._build_solar()
        self._build_indoor()

    # ------------------------------------------------------------------ layout helpers
    def _card(self, key: str, title: str, icon: str, color=theme.ACCENT):
        holder = RoundCard(self.scroll.inner, radius=16, pad=14)
        holder.pack(fill="x", pady=(0, 10))
        top = tk.Frame(holder.body, bg=holder.fill)
        top.pack(fill="x")
        ic = tk.Canvas(top, width=20, height=20, bg=holder.fill, highlightthickness=0, bd=0)
        ic.pack(side="left")
        draw_icon(ic, icon, 10, 10, 15, color, 1.7)
        label(top, title, 11, "bold", theme.TEXT, bg=holder.fill).pack(side="left", padx=(8, 0))
        chip = Chip(top, "", theme.MUTED, bg=holder.fill, height=22)
        chip.pack(side="right")
        controls = tk.Frame(holder.body, bg=holder.fill)
        controls.pack(fill="x", pady=(6, 0))
        body = tk.Frame(holder.body, bg=holder.fill)
        body.pack(fill="x", pady=(4, 0))
        self._cards[key] = {"holder": holder, "chip": chip, "body": body,
                            "controls": controls, "fill": holder.fill}
        return self._cards[key]

    @staticmethod
    def _row(body, fill, name: str, value: str, color=None):
        row = tk.Frame(body, bg=fill)
        row.pack(fill="x", pady=1)
        label(row, name, 9, fg=theme.MUTED, bg=fill).pack(side="left", anchor="w")
        label(row, value, 9, "bold", color or theme.TEXT_SOFT, bg=fill,
              justify="right", wraplength=430, anchor="e").pack(side="right", padx=(12, 0))

    def _note(self, body, fill, text: str):
        label(body, text, 8, fg=theme.MUTED, bg=fill, justify="left",
              wraplength=760, anchor="w").pack(anchor="w", pady=(4, 0))

    def _source(self, body, fill, text: str):
        label(body, text, 7, fg=theme.MUTED_DIM, bg=fill, justify="left",
              wraplength=760, anchor="w").pack(anchor="w", pady=(6, 0))

    def _num_entry(self, key: str, parent, fill, title: str, dotted: str,
                   default, integer: bool = False, refresh: bool = False, width: int = 7):
        label(parent, title, 8, fg=theme.MUTED, bg=fill).pack(side="left", padx=(0, 4))
        value = self.app.settings.get(dotted, default)
        var = tk.StringVar(value=str(value if value is not None else default))
        entry = tk.Entry(parent, textvariable=var, width=width, bd=0, relief="flat",
                         bg=theme.CARD_HI, fg=theme.TEXT, insertbackground=theme.ACCENT,
                         font=theme.font(8), justify="center", highlightthickness=1,
                         highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT)
        entry.pack(side="left", padx=(0, 12))

        def save(_event=None):
            raw = var.get().strip().replace(",", ".")
            try:
                number = int(float(raw)) if integer else float(raw)
            except ValueError:
                var.set(str(self.app.settings.get(dotted, default)))
                return
            number = max(0, number)
            if key in ("solar_tilt",):
                number = min(90, number)
            elif key in ("solar_kwp",):
                number = max(0.05, min(100.0, number))
            elif key in ("solar_low_kwh", "solar_azimuth", "river_rise", "coast_limit",
                         "smoke_limit", "soil_limit"):
                number = float(number)
            self.app.settings.set(dotted, number)
            self.app.settings.save()
            self.refresh_data()
            if refresh:
                try:
                    self.app.request_refresh(manual=False)
                except Exception:
                    pass

        entry.bind("<Return>", save)
        entry.bind("<FocusOut>", save)
        self._entries[key] = entry
        return entry

    def _clear(self, body):
        for child in body.winfo_children():
            child.destroy()

    # ------------------------------------------------------------------ snow
    def _build_snow(self):
        c = self._card("snow", i18n.t("outdoors.snow"), "snow", "#9ED0FF")
        c["controls"].pack_forget()

    def _render_snow(self):
        c = self._cards["snow"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        weather = self.app.weather
        if not weather:
            self._note(body, fill, i18n.t("outdoors.waiting"))
            return
        data = snow_mod.report(weather)
        _risk_chip(c["chip"], data.get("risk"), fill)
        self._row(body, fill, i18n.t("outdoors.snow_depth"),
                  f"{data['depth_now_cm']:.1f} cm" if data.get("depth_now_cm") is not None else "—")
        self._row(body, fill, i18n.t("outdoors.snow_24h"), f"{data.get('next_24h_cm', 0):.1f} cm")
        self._row(body, fill, i18n.t("outdoors.snow_week"), f"{data.get('week_cm', 0):.1f} cm")
        peak_time = str(data.get("peak_1h_time") or "")[11:16]
        peak = f"{data.get('peak_1h_cm', 0):.1f} cm" + (f" · {peak_time}" if peak_time else "")
        self._row(body, fill, i18n.t("outdoors.snow_peak"), peak)
        wind_unit = self.app.settings.wind_unit()
        gust = data.get("peak_gust_snow_kmh")
        self._row(body, fill, i18n.t("outdoors.snow_gust"),
                  f"{fmt_speed(gust, wind_unit)} {speed_unit_label(wind_unit)}"
                  if isinstance(gust, (int, float)) else "—")
        vis = data.get("min_vis_snow_m")
        if isinstance(vis, (int, float)):
            vis_text = f"{vis / 1000:.1f} km" if vis >= 1000 else f"{int(vis)} m"
        else:
            vis_text = "—"
        self._row(body, fill, i18n.t("outdoors.snow_vis"), vis_text)
        freeze = data.get("freezing_level_now_m")
        self._row(body, fill, i18n.t("outdoors.freezing"),
                  f"{freeze:.0f} m" if isinstance(freeze, (int, float)) else "—")
        for key, label_key in (("black_ice_risk", "outdoors.black_ice"),
                               ("blowing_snow_risk", "outdoors.blowing_snow")):
            level = str(data.get(key) or "none")
            self._row(body, fill, i18n.t(label_key),
                      i18n.t("common.none") if level == "none" else i18n.t(f"outdoors.risk_{level}"))
        self._source(body, fill, i18n.t("outdoors.source_snow"))

    # ------------------------------------------------------------------ river
    def _build_river(self):
        c = self._card("river", i18n.t("outdoors.river"), "wave", "#4FC3F7")
        self._num_entry("river_radius", c["controls"], c["fill"], i18n.t("outdoors.radius_km"),
                        "river.radius_km", 80, integer=True, refresh=True, width=5)
        self._num_entry("river_rise", c["controls"], c["fill"], i18n.t("outdoors.rise_limit"),
                        "river.rise_m", 0.5)

    def _render_river(self):
        c = self._cards["river"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        key = self.app.settings.place_key(self.app.settings.place)
        data = ((self.app.place_data or {}).get(key) or {}).get("river")
        if not data:
            self._note(body, fill, i18n.t("outdoors.waiting"))
            return
        if data.get("covered") is False:
            c["chip"].set(i18n.t("outdoors.not_here"), theme.MUTED)
            self._note(body, fill, i18n.t("outdoors.river_coverage"))
            return
        gauges = data.get("gauges") or []
        if not gauges:
            text = i18n.t("outdoors.river_none") if data.get("available") else (
                str(data.get("error") or i18n.t("health.no_data")))
            self._note(body, fill, text)
            return
        for gauge in gauges[:2]:
            title = f"{gauge.get('name') or gauge.get('id')} · {gauge.get('id')}"
            if isinstance(gauge.get("distance_km"), (int, float)):
                title += f" · {gauge['distance_km']:.0f} km"
            label(body, title, 9, "bold", theme.TEXT, bg=fill).pack(anchor="w", pady=(6, 1))
            stage = gauge.get("stage_m")
            stage_text = f"{stage:.2f} m" if isinstance(stage, (int, float)) else "—"
            if gauge.get("observed_category") not in (None, "", "none"):
                stage_text += f" · {gauge['observed_category']}"
            self._row(body, fill, i18n.t("outdoors.river_stage"), stage_text)
            fc = gauge.get("forecast_stage_m")
            if isinstance(fc, (int, float)):
                fc_text = f"{fc:.2f} m"
                if gauge.get("forecast_category") not in (None, "", "none"):
                    fc_text += f" · {gauge['forecast_category']}"
                self._row(body, fill, i18n.t("outdoors.river_forecast"), fc_text)
            trend = str(gauge.get("trend") or "steady")
            trend_text = i18n.t(f"outdoors.river_{trend}") if trend in (
                "rising", "falling", "steady") else "—"
            rise = gauge.get("rise_6h_m")
            if isinstance(rise, (int, float)):
                trend_text += f" ({rise:+.2f} m/6 h)"
            self._row(body, fill, i18n.t("outdoors.river_trend"), trend_text)
        self._source(body, fill, i18n.t("outdoors.source_river"))

    # ------------------------------------------------------------------ tides
    def _build_tides(self):
        c = self._card("tides", i18n.t("outdoors.tides"), "wave", "#4FC3F7")
        self._num_entry("coast_limit", c["controls"], c["fill"], "MHHW +m",
                        "coast.threshold_m", 0.3, refresh=True, width=5)

    @staticmethod
    def _tide_event(event) -> str:
        if not isinstance(event, dict):
            return "—"
        height = event.get("height_m")
        when = str(event.get("time") or "")
        text = f"{height:.2f} m" if isinstance(height, (int, float)) else "—"
        return f"{text} · {when}" if when else text

    def _render_tides(self):
        c = self._cards["tides"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        key = self.app.settings.place_key(self.app.settings.place)
        data = ((self.app.place_data or {}).get(key) or {}).get("tides")
        if not data:
            self._note(body, fill, i18n.t("outdoors.waiting"))
            return
        station = data.get("station") or {}
        if data.get("covered") is False:
            c["chip"].set(i18n.t("outdoors.not_here"), theme.MUTED)
            self._note(body, fill, i18n.t("outdoors.tide_coverage"))
            return
        if not station:
            self._note(body, fill, i18n.t("outdoors.tide_none"))
            return
        label(body, f"{station.get('name') or station.get('id')} · {station.get('id')}",
              9, "bold", theme.TEXT, bg=fill).pack(anchor="w", pady=(2, 2))
        level = data.get("risk_level") or "none"
        _risk_chip(c["chip"], level, fill)
        self._row(body, fill, i18n.t("outdoors.tide_high"), self._tide_event(data.get("next_high")))
        self._row(body, fill, i18n.t("outdoors.tide_low"), self._tide_event(data.get("next_low")))
        self._row(body, fill, i18n.t("outdoors.tide_peak"), self._tide_event(data.get("peak")))
        mhhw = data.get("mhhw_m")
        excess = data.get("excess_m")
        if isinstance(mhhw, (int, float)):
            text = f"MHHW {mhhw:.2f} m"
            if isinstance(excess, (int, float)):
                text += f" · {excess:+.2f} m"
            self._row(body, fill, "MHHW", text)
        self._row(body, fill, i18n.t("outdoors.tide_risk"), i18n.t(f"outdoors.risk_{level}")
                  if level in ("low", "moderate", "severe", "high", "watch") else i18n.t("common.none"))
        self._source(body, fill, i18n.t("outdoors.source_tides"))

    # ------------------------------------------------------------------ cyclones
    def _build_cyclones(self):
        c = self._card("cyclones", i18n.t("outdoors.cyclones"), "hurricane", "#FF8A6A")
        c["controls"].pack_forget()

    def _render_cyclones(self):
        c = self._cards["cyclones"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        key = self.app.settings.place_key(self.app.settings.place)
        data = ((self.app.place_data or {}).get(key) or {}).get("cyclones")
        if not data:
            self._note(body, fill, i18n.t("outdoors.waiting"))
            return
        storms = data.get("storms") or []
        if data.get("covered") is False:
            c["chip"].set(i18n.t("outdoors.not_here"), theme.MUTED)
            self._note(body, fill, i18n.t("outdoors.cyclone_coverage"))
            return
        if not data.get("available"):
            self._note(body, fill, str(data.get("error") or i18n.t("health.no_data")))
            return
        if not storms:
            self._note(body, fill, i18n.t("outdoors.cyclone_none"))
            return
        for storm in storms[:3]:
            name = f"{storm.get('classification_label') or i18n.t('outdoors.cyclone_default')} {storm.get('name') or ''}".strip()
            label(body, name, 9, "bold", theme.TEXT, bg=fill).pack(anchor="w", pady=(6, 1))
            wind = storm.get("wind_kmh")
            self._row(body, fill, i18n.t("outdoors.cyclone_wind"),
                      f"{wind:.0f} km/h" if isinstance(wind, (int, float)) else "—")
            pressure = storm.get("pressure_hpa")
            self._row(body, fill, i18n.t("outdoors.cyclone_pressure"),
                      f"{pressure:.0f} hPa" if isinstance(pressure, (int, float)) else "—")
            move_kmh = storm.get("movement_kmh")
            move = str(storm.get("movement_compass") or "")
            if isinstance(move_kmh, (int, float)):
                move = f"{move} {move_kmh:.0f} km/h".strip()
            self._row(body, fill, i18n.t("outdoors.cyclone_move"), move or "—")
            dist = storm.get("distance_km")
            closest = storm.get("closest_km")
            bits = []
            if isinstance(dist, (int, float)):
                bits.append(f"{dist:.0f} km")
            if isinstance(closest, (int, float)):
                hours = int(storm.get("closest_hours") or 0)
                bits.append(f"{closest:.0f} km / {hours} h")
            if bits:
                self._row(body, fill, "→", " · ".join(bits))
        self._source(body, fill, i18n.t("outdoors.source_cyclones"))

    # ------------------------------------------------------------------ smoke
    def _build_smoke(self):
        c = self._card("smoke", i18n.t("outdoors.smoke"), "fire", "#FFB35C")
        self._num_entry("smoke_limit", c["controls"], c["fill"], i18n.t("outdoors.pm25_limit"),
                        "smoke.pm25_limit", 35.0, width=5)

    def _render_smoke(self):
        c = self._cards["smoke"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        key = self.app.settings.place_key(self.app.settings.place)
        data = ((self.app.place_data or {}).get(key) or {}).get("smoke")
        if not data or not data.get("available"):
            self._note(body, fill, i18n.t("outdoors.smoke_none") if data is None
                       else str(data.get("error") or i18n.t("outdoors.smoke_none")))
            return
        risk = data.get("risk") or "none"
        _risk_chip(c["chip"], risk, fill)
        now = data.get("pm25_now")
        peak = data.get("pm25_max_24h")
        self._row(body, fill, i18n.t("outdoors.smoke_pm25"),
                  f"{now:.1f} µg/m³" if isinstance(now, (int, float)) else "—")
        self._row(body, fill, i18n.t("outdoors.smoke_max"),
                  f"{peak:.1f} µg/m³" if isinstance(peak, (int, float)) else "—")
        nearest = data.get("nearest_fire")
        upwind = data.get("upwind_fire")
        if isinstance(nearest, dict):
            text = str(nearest.get("title") or i18n.t("outdoors.wildfire"))
            if isinstance(nearest.get("distance_km"), (int, float)):
                text += f" · {nearest['distance_km']:.0f} km {nearest.get('direction') or ''}".rstrip()
            self._row(body, fill, i18n.t("outdoors.smoke_fire"), text)
        if isinstance(upwind, dict):
            text = str(upwind.get("title") or i18n.t("outdoors.wildfire"))
            if isinstance(upwind.get("distance_km"), (int, float)):
                text += f" · {upwind['distance_km']:.0f} km {upwind.get('direction') or ''}".rstrip()
            self._row(body, fill, i18n.t("outdoors.smoke_upwind"), text)
        if not isinstance(nearest, dict):
            self._note(body, fill, i18n.t("outdoors.smoke_none"))
        self._source(body, fill, i18n.t("outdoors.source_smoke"))

    # ------------------------------------------------------------------ garden
    def _build_garden(self):
        c = self._card("garden", i18n.t("outdoors.garden"), "sun", "#7BE495")
        self._num_entry("soil_limit", c["controls"], c["fill"], i18n.t("outdoors.soil_pct"),
                        "garden.soil_min_pct", 15.0, width=5)

    def _render_garden(self):
        c = self._cards["garden"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        weather = self.app.weather
        if not weather:
            self._note(body, fill, i18n.t("outdoors.waiting"))
            return
        limit = float((self.app.settings.get("garden", {}) or {}).get("soil_min_pct", 15) or 15)
        data = garden_mod.analyze(weather, soil_min_pct=limit)
        if not data.get("available"):
            self._note(body, fill, i18n.t("health.no_data"))
            return
        unit = self.app.settings.temp_unit()
        moisture = data.get("soil_moisture_pct")
        self._row(body, fill, i18n.t("outdoors.soil_moisture"),
                  f"{moisture:.0f}%" if isinstance(moisture, (int, float)) else "—")
        soil_temp = data.get("soil_temp_c")
        self._row(body, fill, i18n.t("outdoors.soil_temp"),
                  fmt_temp(soil_temp, unit, 1, with_unit=True)
                  if isinstance(soil_temp, (int, float)) else "—")
        et0 = data.get("et0_mm")
        self._row(body, fill, "ET0", f"{et0:.1f} mm" if isinstance(et0, (int, float)) else "—")
        rain = data.get("rain_24h_mm")
        self._row(body, fill, i18n.t("outdoors.rain_24h"),
                  f"{rain:.1f} mm" if isinstance(rain, (int, float)) else "—")
        gdd = data.get("gdd_7d")
        self._row(body, fill, i18n.t("outdoors.gdd_7d"), f"{gdd:.0f}" if isinstance(gdd, (int, float)) else "—")
        frost = data.get("frost_risk") or "none"
        frost_text = {"frost": i18n.t("outdoors.frost_frost"),
                      "hard_frost": i18n.t("outdoors.frost_hard")}.get(frost, i18n.t("common.none"))
        self._row(body, fill, i18n.t("outdoors.frost"), frost_text)
        advice = data.get("advice") or "no_data"
        advice_text = {"water": i18n.t("outdoors.advice_water"),
                       "watch": i18n.t("outdoors.advice_watch"),
                       "no_water": i18n.t("outdoors.advice_no_water")}.get(
                           advice, i18n.t("health.no_data"))
        self._row(body, fill, i18n.t("outdoors.advice"), advice_text, theme.ACCENT2)
        _risk_chip(c["chip"], {"frost": "moderate", "hard_frost": "severe"}.get(frost, "none"),
                   fill)
        self._source(body, fill, i18n.t("outdoors.source_garden"))

    # ------------------------------------------------------------------ solar
    def _build_solar(self):
        c = self._card("solar", i18n.t("outdoors.solar"), "sun", "#FFC857")
        cfg = self.app.settings.get("solar", {}) or {}
        self.solar_toggle = Toggle(c["controls"], bool(cfg.get("enabled", True)),
                                   self._set_solar_enabled, width=36, height=20,
                                   bg=c["fill"])
        self.solar_toggle.pack(side="right")
        label(c["controls"], i18n.t("outdoors.solar_toggle"), 8, fg=theme.MUTED, bg=c["fill"]).pack(side="left")
        self._num_entry("solar_kwp", c["controls"], c["fill"], "kWp", "solar.kwp", 1.0,
                        refresh=True, width=4)
        self._num_entry("solar_tilt", c["controls"], c["fill"], i18n.t("outdoors.solar_tilt"), "solar.tilt", 30,
                        refresh=True, width=4)
        self._num_entry("solar_azimuth", c["controls"], c["fill"], i18n.t("outdoors.solar_azimuth"),
                        "solar.azimuth", 180, refresh=True, width=4)
        self._num_entry("solar_low_kwh", c["controls"], c["fill"], i18n.t("outdoors.solar_limit"),
                        "solar.low_kwh", 1.0, width=4)

    def _set_solar_enabled(self, value):
        cfg = dict(self.app.settings.get("solar", {}) or {})
        cfg["enabled"] = bool(value)
        self.app.settings.set("solar", cfg)
        self.app.settings.save()
        self.refresh_data()
        try:
            self.app.request_refresh(manual=False)
        except Exception:
            pass

    def _render_solar(self):
        c = self._cards["solar"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        cfg = self.app.settings.get("solar", {}) or {}
        if not cfg.get("enabled", True):
            self._note(body, fill, i18n.t("outdoors.solar_none"))
            return
        key = self.app.settings.place_key(self.app.settings.place)
        data = ((self.app.place_data or {}).get(key) or {}).get("solar")
        if not data or not data.get("available"):
            self._note(body, fill, i18n.t("outdoors.solar_none"))
            return
        today = data.get("today_kwh")
        tomorrow = data.get("tomorrow_kwh")
        self._row(body, fill, i18n.t("outdoors.solar_today"),
                  f"{today:.1f} kWh" if isinstance(today, (int, float)) else "—")
        self._row(body, fill, i18n.t("outdoors.solar_tomorrow"),
                  f"{tomorrow:.1f} kWh" if isinstance(tomorrow, (int, float)) else "—")
        days = data.get("days") or []
        if len(days) > 2 and isinstance(days[2], dict):
            kwh = days[2].get("kwh")
            if isinstance(kwh, (int, float)):
                self._row(body, fill, str(days[2].get("date") or "—"), f"{kwh:.1f} kWh")
        self._source(body, fill, i18n.t("outdoors.source_solar"))

    # ------------------------------------------------------------------ indoor
    def _build_indoor(self):
        c = self._card("indoor", i18n.t("outdoors.indoor"), "home", "#B98CFF")
        c["controls"].pack_forget()

    def _render_indoor(self):
        c = self._cards["indoor"]
        body, fill = c["body"], c["fill"]
        self._clear(body)
        c["chip"].set("", theme.MUTED)
        key = self.app.settings.place_key(self.app.settings.place)
        item = (self.app.place_data or {}).get(key) or {}
        weather = item.get("weather") or self.app.weather
        data = indoor_mod.analyze(self.app.station_data, weather, item.get("air"),
                                  settings=self.app.settings)
        if not data.get("available"):
            self._note(body, fill, i18n.t("outdoors.indoor_note"))
            return
        unit = self.app.settings.temp_unit()
        temp = data.get("indoor_temp_c")
        rh = data.get("indoor_humidity")
        self._row(body, fill, i18n.t("outdoors.indoor_temp"),
                  fmt_temp(temp, unit, 1, with_unit=True) if isinstance(temp, (int, float)) else "—")
        self._row(body, fill, i18n.t("outdoors.indoor_humidity"),
                  f"{rh:.0f}%" if isinstance(rh, (int, float)) else "—")
        dew = data.get("indoor_dew_point_c")
        self._row(body, fill, i18n.t("outdoors.dew_point"),
                  fmt_temp(dew, unit, 1, with_unit=True) if isinstance(dew, (int, float)) else "—")

        def level_text(value, watch_is_risk=False):
            if value in ("low", "watch", "high"):
                text = i18n.t(f"outdoors.risk_{value}")
                color = theme.EXTREME if value == "high" else theme.WARN if value == "watch" else theme.OK
                return text, color
            return "—", theme.MUTED

        cond, cond_color = level_text(data.get("condensation_risk"))
        self._row(body, fill, i18n.t("outdoors.condensation"), cond, cond_color)
        mold, mold_color = level_text(data.get("mold_risk"))
        self._row(body, fill, i18n.t("outdoors.mold"), mold, mold_color)
        comfort = str(data.get("comfort") or "unknown")
        comfort_text = i18n.t(f"outdoors.comfort_{comfort}") if comfort in (
            "comfortable", "dry", "humid", "cool", "warm") else "—"
        self._row(body, fill, i18n.t("outdoors.comfort"), comfort_text)
        window = str(data.get("window") or "closed")
        window_key = {"open": "outdoors.window_open", "short": "outdoors.window_short",
                      "closed": "outdoors.window_closed"}.get(window, "outdoors.window_closed")
        reasons = [i18n.t(f"outdoors.reason_{code}") for code in (data.get("window_reasons") or [])
                   if code in ("fresh", "hot", "cold", "precip", "wind", "air", "pollen")]
        advice = i18n.t(window_key) + (f" ({' · '.join(reasons)})" if reasons else "")
        self._row(body, fill, i18n.t("outdoors.window"), advice, theme.ACCENT2)
        if data.get("stale"):
            self._note(body, fill, i18n.t("station.stale"))
        self._source(body, fill, i18n.t("outdoors.source_home"))

    # ------------------------------------------------------------------ data
    def on_show(self):
        self.refresh_data()

    def on_hide(self):
        pass

    def on_place_changed(self):
        self.refresh_data()

    def refresh_data(self):
        if self.app.last_update:
            self.updated.config(
                text=f"{i18n.t('app.updated')} "
                     f"{human_time_ago(time.time() - self.app.last_update)}")
        else:
            self.updated.config(text="")
        try:
            cfg = self.app.settings.get("solar", {}) or {}
            self.solar_toggle.set(bool(cfg.get("enabled", True)))
        except Exception:
            pass
        for renderer in (self._render_snow, self._render_river, self._render_tides,
                         self._render_cyclones, self._render_smoke, self._render_garden,
                         self._render_solar, self._render_indoor):
            try:
                renderer()
            except Exception as exc:  # keep one broken card from hiding the others
                key = renderer.__name__.replace("_render_", "")
                card = self._cards.get(key)
                if card:
                    self._clear(card["body"])
                    self._note(card["body"], card["fill"], f"{i18n.t('health.no_data')} ({exc})")
        try:
            self.after(30, self.scroll.bind_children_wheel)
        except Exception:
            pass
