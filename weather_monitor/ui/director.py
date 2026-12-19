"""Director window for the developer copy.

A separate Toplevel keeps every scene control outside the main window, so the
main app looks and reads like the normal Weather Alert Monitor. The window
title and all labels avoid test or demo wording.
"""
from __future__ import annotations

import tkinter as tk

from .. import devtools, theme
from .icons import set_window_icon
from .widgets import ScrollFrame


class DirectorHost:
    """Owns the single Director window and its show/hide hotkey."""

    def __init__(self, app, store):
        self.app = app
        self.store = store
        self.window = None

    def open(self):
        if self.window is not None:
            try:
                if self.window.winfo_exists():
                    self.window.deiconify()
                    self.window.lift()
                    self.window.focus_force()
                    return self.window
            except tk.TclError:
                pass
        self.window = DirectorWindow(self)
        return self.window

    def close(self):
        window = self.window
        self.window = None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    def toggle(self):
        if self.window is not None:
            try:
                if self.window.winfo_exists():
                    self.close()
                    return
            except tk.TclError:
                pass
            self.window = None
        self.open()


class DirectorWindow(tk.Toplevel):
    TABS = (("weather", "Weather"), ("health", "Health"), ("alerts", "Alerts"),
            ("place", "Place"))

    def __init__(self, host: DirectorHost):
        super().__init__(host.app)
        self.host = host
        self.app = host.app
        self.store = host.store
        self._loading = True
        self._editing_id = ""
        self._tab = "weather"
        self._topmost = False
        self.C = {
            "bg": theme.BG, "card": theme.CARD, "input": theme.CARD_HI,
            "border": theme.BORDER, "border_hi": theme.BORDER_HI,
            "text": theme.TEXT, "soft": theme.TEXT_SOFT, "muted": theme.MUTED,
            "accent": theme.ACCENT, "accent2": theme.ACCENT2, "ok": theme.OK,
            "warn": theme.WARN, "extreme": theme.EXTREME, "on_accent": theme.ON_ACCENT,
        }
        self.title("Director")
        self.configure(bg=self.C["bg"])
        self.protocol("WM_DELETE_WINDOW", self._close)
        try:
            set_window_icon(self)
            self.attributes("-toolwindow", True)
        except Exception:
            pass
        self._cond_labels = [theme.condition_text(code) for code in devtools.CONDITION_CODES]
        self._cond_to_code = {theme.condition_text(code): code
                              for code in devtools.CONDITION_CODES}
        self._cat_labels = [devtools.CATEGORY_LABELS[key] for key in devtools.CATEGORY_ORDER]
        self._cat_to_key = {devtools.CATEGORY_LABELS[key]: key
                            for key in devtools.CATEGORY_ORDER}
        self._init_vars()
        self._build()
        self._fill_weather_fields()
        self._fill_health_fields()
        self._new_alert_form()
        self._render_alerts()
        self._update_place_label()
        self._fill_place_fields()
        self._show_tab("weather")
        self._loading = False
        self._set_status("Ready")
        self._place_window()

    # ------------------------------------------------------------------ layout
    def _place_window(self):
        try:
            self.update_idletasks()
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = min(490, max(420, sw - 60))
            h = min(860, max(560, sh - 90))
            x = max(20, sw - w - 26)
            y = max(20, (sh - h) // 2)
            self.geometry(f"{w}x{h}+{x}+{y}")
            self.minsize(420, 540)
        except tk.TclError:
            pass

    def _init_vars(self):
        st = self.store.state
        w = st.get("weather") or {}
        h = st.get("health") or {}
        self._weather_labels = {}
        self._health_labels = {}
        self.weather_preset_var = tk.StringVar(value=st.get("weather_preset") or "Partly cloudy")
        self.w_vars = {key: tk.StringVar() for key in (
            "temp", "feels", "high", "low", "rain_prob", "humidity", "wind", "gust",
            "wind_dir", "pressure", "cloud", "precip", "snow", "visibility", "uv",
            "normal_high", "normal_rain",
        )}
        self.cond_var = tk.StringVar()
        self.week_var = tk.StringVar()
        self.conf_var = tk.StringVar()
        self.day_var = tk.BooleanVar(value=bool(w.get("is_day", True)))
        self.forecast_var = tk.BooleanVar(value=bool(st.get("forecast_alerts", False)))

        self.health_preset_var = tk.StringVar(value=st.get("health_preset") or "Clean air")
        self.h_vars = {key: tk.StringVar() for key in (
            "eu", "us", "pm25", "pm10", "ozone", "no2", "grass", "birch", "ragweed",
            "alder", "olive", "mugwort", "wave_height", "wave_period", "sea_temp",
            "wave_dir",
        )}
        self.air_unavailable_var = tk.BooleanVar(value=bool(h.get("air_unavailable", False)))

        self.template_var = tk.StringVar(value="Custom")
        self.title_var = tk.StringVar()
        self.severity_var = tk.StringVar(value="Severe")
        self.category_var = tk.StringVar(value=devtools.CATEGORY_LABELS["thunderstorm"])
        self.kind_var = tk.StringVar(value=devtools.KIND_OFFICIAL)
        self.source_var = tk.StringVar(value="National Weather Service")
        self.area_var = tk.StringVar()
        self.headline_var = tk.StringVar()
        self.link_var = tk.StringVar()
        self.notify_var = tk.BooleanVar(value=True)

        self.p_name_var = tk.StringVar()
        self.p_region_var = tk.StringVar()
        self.p_country_var = tk.StringVar()
        self.p_code_var = tk.StringVar()
        self.p_lat_var = tk.StringVar()
        self.p_lon_var = tk.StringVar()
        self.p_offset_var = tk.StringVar(value="1")

    def _build(self):
        C = self.C
        header = tk.Frame(self, bg=C["bg"])
        header.pack(fill="x", padx=14, pady=(12, 4))
        title_box = tk.Frame(header, bg=C["bg"])
        title_box.pack(side="left", fill="x", expand=True)
        tk.Label(title_box, text="Director", font=theme.font(15, "bold"), fg=C["text"],
                 bg=C["bg"], anchor="w").pack(anchor="w")
        tk.Label(title_box, text="Live scene controls  ·  Ctrl+Shift+D", font=theme.font(8),
                 fg=C["muted"], bg=C["bg"], anchor="w").pack(anchor="w", pady=(1, 0))
        self.pin_btn = self._button(header, "Keep on top: Off", self._toggle_topmost,
                                    kind="ghost", small=True)
        self.pin_btn.pack(side="right", anchor="n", pady=(4, 0))

        tabbar = tk.Frame(self, bg=C["bg"])
        tabbar.pack(fill="x", padx=14, pady=(4, 6))
        self.tab_buttons = {}
        for index, (key, text) in enumerate(self.TABS):
            btn = tk.Button(tabbar, text=text, command=lambda k=key: self._show_tab(k),
                            relief="flat", bd=0, highlightthickness=0, padx=8, pady=5,
                            font=theme.font(8, "bold"), cursor="hand2")
            btn.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 4, 0))
            tabbar.grid_columnconfigure(index, weight=1, uniform="tab")
            self.tab_buttons[key] = btn

        self.body = tk.Frame(self, bg=C["bg"])
        self.body.pack(fill="both", expand=True, padx=14)
        self.tab_frames = {}
        self.tab_scrolls = {}
        builders = {
            "weather": self._build_weather_tab, "health": self._build_health_tab,
            "alerts": self._build_alerts_tab, "place": self._build_place_tab,
        }
        for key, _text in self.TABS:
            outer = tk.Frame(self.body, bg=C["bg"])
            scroll = ScrollFrame(outer, bg=C["bg"])
            scroll.pack(fill="both", expand=True)
            wrap = tk.Frame(scroll.inner, bg=C["bg"])
            wrap.pack(fill="x", padx=(0, 8), pady=(0, 8))
            self.tab_frames[key] = outer
            self.tab_scrolls[key] = scroll
            builders[key](wrap)
            scroll.bind_children_wheel()

        footer = tk.Frame(self, bg=C["bg"])
        footer.pack(fill="x", padx=14, pady=(4, 10))
        self.status_label = tk.Label(footer, text="Ready", font=theme.font(8),
                                     fg=C["muted"], bg=C["bg"], anchor="w")
        self.status_label.pack(side="left", fill="x", expand=True)
        self._button(footer, "Close", self._close, kind="ghost", small=True).pack(
            side="right", padx=(8, 0))

    # ------------------------------------------------------------------ widgets
    def _card(self, parent, title):
        C = self.C
        card = tk.Frame(parent, bg=C["card"], highlightbackground=C["border"],
                        highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        head = tk.Frame(card, bg=C["card"])
        head.pack(fill="x", padx=10, pady=(8, 0))
        tk.Label(head, text=title, font=theme.font(9, "bold"), fg=C["text"],
                 bg=C["card"], anchor="w").pack(anchor="w")
        body = tk.Frame(card, bg=C["card"])
        body.pack(fill="x", padx=10, pady=(6, 10))
        return body

    def _row(self, parent, pady=(0, 6)):
        row = tk.Frame(parent, bg=self.C["card"])
        row.pack(fill="x", pady=pady)
        return row

    def _entry_cell(self, row, label, var, width=8, expand=True, pad=(0, 6)):
        C = self.C
        cell = tk.Frame(row, bg=C["card"])
        cell.pack(side="left", fill="x", expand=expand, padx=pad)
        tk.Label(cell, text=label, font=theme.font(7, "bold"), fg=C["muted"],
                 bg=C["card"], anchor="w").pack(anchor="w")
        entry = tk.Entry(cell, textvariable=var, width=width, bg=C["input"], fg=C["text"],
                         insertbackground=C["accent"], relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=C["border"],
                         highlightcolor=C["accent"], font=theme.font(9))
        entry.pack(fill="x", pady=(2, 0), ipady=3)
        return entry

    def _wide_cell(self, parent, label, var):
        row = self._row(parent)
        self._entry_cell(row, label, var, pad=(0, 0))
        return row

    def _option_cell(self, row, label, var, values, width=9, command=None, pad=(0, 6)):
        C = self.C
        cell = tk.Frame(row, bg=C["card"])
        cell.pack(side="left", fill="x", expand=True, padx=pad)
        tk.Label(cell, text=label, font=theme.font(7, "bold"), fg=C["muted"],
                 bg=C["card"], anchor="w").pack(anchor="w")
        menu = tk.OptionMenu(cell, var, *values)
        menu.configure(bg=C["input"], fg=C["text"], activebackground=C["accent"],
                       activeforeground=C["on_accent"], highlightthickness=0, bd=0,
                       font=theme.font(8), width=max(5, width), anchor="w")
        menu["menu"].configure(bg=C["card"], fg=C["text"], activebackground=C["accent"],
                               activeforeground=C["on_accent"], bd=0, font=theme.font(8))
        menu.pack(fill="x", anchor="w", pady=(2, 0))
        if command is not None:
            var.trace_add("write", lambda *_args, fn=command, v=var: self._option_changed(fn, v))
        return menu

    def _option_changed(self, fn, var):
        if self._loading:
            return
        try:
            fn(var.get())
        except Exception:
            pass

    def _check(self, parent, text, var):
        C = self.C
        return tk.Checkbutton(
            parent, text=text, variable=var, bg=C["card"], fg=C["text"],
            selectcolor=C["input"], activebackground=C["card"], activeforeground=C["text"],
            highlightthickness=0, bd=0, font=theme.font(8), anchor="w", cursor="hand2")

    def _button(self, parent, text, command, kind="soft", small=False):
        C = self.C
        if kind == "primary":
            bg, fg = C["accent"], C["on_accent"]
            hover = theme.mix(C["accent"], "#FFFFFF", 0.16)
        elif kind == "danger":
            bg, fg = C["extreme"], "#FFFFFF"
            hover = theme.mix(C["extreme"], "#FFFFFF", 0.16)
        elif kind == "ghost":
            bg, fg = C["card"], C["soft"]
            hover = C["input"]
        else:
            bg, fg = C["input"], C["text"]
            hover = C["border_hi"]
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg, activebackground=hover,
            activeforeground=fg, relief="flat", bd=0, highlightthickness=0,
            padx=7 if small else 10, pady=3 if small else 6,
            font=theme.font(7 if small else 8, "bold"), cursor="hand2")

    def _text_area(self, parent, label, height):
        C = self.C
        row = self._row(parent)
        cell = tk.Frame(row, bg=C["card"])
        cell.pack(fill="x", padx=(0, 0))
        tk.Label(cell, text=label, font=theme.font(7, "bold"), fg=C["muted"],
                 bg=C["card"], anchor="w").pack(anchor="w")
        widget = tk.Text(cell, height=height, wrap="word", bg=C["input"], fg=C["text"],
                         insertbackground=C["accent"], relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=C["border"],
                         highlightcolor=C["accent"], font=theme.font(9), padx=4, pady=3)
        widget.pack(fill="x", pady=(2, 0))
        return widget

    @staticmethod
    def _set_text(widget, text):
        widget.delete("1.0", "end")
        widget.insert("1.0", text or "")

    @staticmethod
    def _get_text(widget):
        return widget.get("1.0", "end-1c").strip()

    @staticmethod
    def _fmt(value):
        if value is None:
            return ""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if abs(number - round(number)) < 1e-9:
            return str(int(round(number)))
        return f"{number:.4f}".rstrip("0").rstrip(".")

    def _set_status(self, text):
        try:
            self.status_label.config(text=text)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ tabs
    def _show_tab(self, key):
        if key not in self.tab_frames:
            return
        self._tab = key
        for name, frame in self.tab_frames.items():
            if name == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        C = self.C
        for name, btn in self.tab_buttons.items():
            active = name == key
            btn.configure(bg=C["accent"] if active else C["card"],
                          fg=C["on_accent"] if active else C["muted"],
                          activebackground=C["accent"] if active else C["input"],
                          activeforeground=C["on_accent"] if active else C["soft"])
        scroll = self.tab_scrolls.get(key)
        if scroll is not None:
            try:
                scroll.bind_children_wheel()
                scroll.scroll_to_top()
            except Exception:
                pass
        if key == "place":
            self._update_place_label()

    # ------------------------------------------------------------------ weather tab
    def _build_weather_tab(self, wrap):
        body = self._card(wrap, "Scene preset")
        row = self._row(body, pady=(0, 0))
        self._option_cell(row, "Preset", self.weather_preset_var,
                          list(devtools.WEATHER_PRESETS), width=18,
                          command=self._on_weather_preset, pad=(0, 0))

        body = self._card(wrap, "Weather values")
        def field_row(specs):
            row = self._row(body)
            for index, spec in enumerate(specs):
                last = index == len(specs) - 1
                kind = spec[0]
                if kind == "entry":
                    self._weather_labels[spec[2]] = spec[1]
                    self._entry_cell(row, spec[1], self.w_vars[spec[2]],
                                     pad=(0, 0 if last else 6))
                elif kind == "option":
                    self._option_cell(row, spec[1], spec[2], spec[3],
                                      pad=(0, 0 if last else 6))
                elif kind == "cond":
                    self._option_cell(row, spec[1], self.cond_var, self._cond_labels,
                                      width=10, pad=(0, 0 if last else 6))
                elif kind == "week":
                    self._option_cell(row, spec[1], self.week_var,
                                      list(devtools.WEEK_PATTERNS), pad=(0, 0 if last else 6))
                elif kind == "conf":
                    self._option_cell(row, spec[1], self.conf_var,
                                      list(devtools.CONFIDENCE_LABELS), pad=(0, 0 if last else 6))

        field_row([("entry", "Temperature °C", "temp"),
                   ("entry", "Feels like °C", "feels"), ("cond", "Condition")])
        field_row([("entry", "High °C", "high"), ("entry", "Low °C", "low"),
                   ("entry", "Rain chance %", "rain_prob")])
        field_row([("entry", "Humidity %", "humidity"), ("entry", "Wind km/h", "wind"),
                   ("entry", "Gusts km/h", "gust")])
        field_row([("entry", "Wind dir °", "wind_dir"), ("entry", "Pressure hPa", "pressure"),
                   ("entry", "Cloud %", "cloud")])
        field_row([("entry", "Rain mm/h", "precip"), ("entry", "Snow cm/h", "snow"),
                   ("entry", "Visibility m", "visibility")])
        field_row([("entry", "UV index", "uv"), ("week", "Week"), ("conf", "Confidence")])
        field_row([("entry", "Normal high °C", "normal_high"),
                   ("entry", "Normal rain mm", "normal_rain")])
        toggles = self._row(body)
        self._check(toggles, "Daytime", self.day_var).pack(side="left")
        self._check(toggles, "Forecast alerts from weather", self.forecast_var).pack(
            side="left", padx=(14, 0))
        tk.Label(body, text="Forecast alerts from weather adds alerts from the values above.",
                 font=theme.font(7), fg=self.C["muted"], bg=self.C["card"],
                 anchor="w", wraplength=400, justify="left").pack(anchor="w", pady=(0, 6))
        self._button(body, "Apply scene", self._apply_weather, kind="primary").pack(
            fill="x", pady=(2, 0))

    def _fill_weather_fields(self):
        was = self._loading
        self._loading = True
        st = self.store.state
        w = st.get("weather") or {}
        preset = st.get("weather_preset") or "Partly cloudy"
        self.weather_preset_var.set(preset if preset in devtools.WEATHER_PRESETS else "Partly cloudy")
        for key, var in self.w_vars.items():
            var.set(self._fmt(w.get(key)))
        code = int(w.get("code") or 0)
        label = theme.condition_text(code)
        if label not in self._cond_to_code:
            code = devtools.CONDITION_CODES[0]
            label = theme.condition_text(code)
        self.cond_var.set(label)
        pattern = str(w.get("week_pattern") or "Stable")
        if pattern not in devtools.WEEK_PATTERNS:
            pattern = "Stable"
        self.week_var.set(pattern)
        confidence = str(w.get("confidence") or "medium").lower()
        self.conf_var.set(devtools.CONFIDENCE_NAMES.get(confidence, "Medium"))
        self.day_var.set(bool(w.get("is_day", True)))
        self.forecast_var.set(bool(st.get("forecast_alerts", False)))
        self._loading = was

    def _read_weather_fields(self) -> str:
        """Read the form. Return the label of a bad number, or "" on success."""
        values = {}
        for key, var in self.w_vars.items():
            raw = str(var.get() or "").strip().replace(",", ".")
            try:
                values[key] = float(raw)
            except ValueError:
                return self._weather_labels.get(key, key)
        w = self.store.state.setdefault("weather", {})
        w.update(values)
        code = self._cond_to_code.get(self.cond_var.get(), w.get("code", 0))
        w["code"] = int(code)
        w["is_day"] = bool(self.day_var.get())
        w["week_pattern"] = self.week_var.get() if self.week_var.get() in devtools.WEEK_PATTERNS else "Stable"
        w["confidence"] = devtools.CONFIDENCE_LABELS.get(self.conf_var.get(), "medium")
        self.store.state["forecast_alerts"] = bool(self.forecast_var.get())
        return ""

    def _on_weather_preset(self, name):
        if self._loading or name not in devtools.WEATHER_PRESETS:
            return
        self.store.apply_weather_preset(name)
        self._fill_weather_fields()
        if self._apply_weather():
            self._set_status(f"Scene: {name}")

    def _apply_weather(self):
        if self._loading:
            return None
        bad = self._read_weather_fields()
        if bad:
            self._set_status(f"Check the number: {bad}.")
            return False
        self.store.save()
        ok = self.store.push(mark_seen=True)
        if not ok:
            self._set_status("Choose a place on the Place tab first.")
            return False
        self._set_status("Scene applied.")
        return True

    # ------------------------------------------------------------------ health tab
    def _build_health_tab(self, wrap):
        body = self._card(wrap, "Health preset")
        row = self._row(body, pady=(0, 0))
        self._option_cell(row, "Preset", self.health_preset_var,
                          list(devtools.HEALTH_PRESETS), width=18,
                          command=self._on_health_preset, pad=(0, 0))

        body = self._card(wrap, "Air, pollen and sea values")
        def field_row(specs):
            row = self._row(body)
            for index, (label, key) in enumerate(specs):
                last = index == len(specs) - 1
                self._health_labels[key] = label
                self._entry_cell(row, label, self.h_vars[key], pad=(0, 0 if last else 6))

        field_row([("EU AQI", "eu"), ("US AQI", "us"), ("PM2.5", "pm25")])
        field_row([("PM10", "pm10"), ("Ozone", "ozone"), ("NO2", "no2")])
        field_row([("Grass pollen", "grass"), ("Birch pollen", "birch"),
                   ("Ragweed pollen", "ragweed")])
        field_row([("Alder pollen", "alder"), ("Olive pollen", "olive"),
                   ("Mugwort pollen", "mugwort")])
        field_row([("Wave height m", "wave_height"), ("Wave period s", "wave_period"),
                   ("Sea temp °C", "sea_temp")])
        field_row([("Wave dir °", "wave_dir")])
        self._check(body, "Air quality unavailable", self.air_unavailable_var).pack(
            anchor="w", pady=(0, 6))
        tk.Label(body, text="Leave pollen or wave height blank to hide those readings.",
                 font=theme.font(7), fg=self.C["muted"], bg=self.C["card"],
                 anchor="w", wraplength=400, justify="left").pack(anchor="w", pady=(0, 6))
        self._button(body, "Apply health data", self._apply_health, kind="primary").pack(
            fill="x", pady=(2, 0))

    def _fill_health_fields(self):
        was = self._loading
        self._loading = True
        st = self.store.state
        h = st.get("health") or {}
        preset = st.get("health_preset") or "Clean air"
        self.health_preset_var.set(preset if preset in devtools.HEALTH_PRESETS else "Clean air")
        for key, var in self.h_vars.items():
            var.set(self._fmt(h.get(key)))
        self.air_unavailable_var.set(bool(h.get("air_unavailable", False)))
        self._loading = was

    def _read_health_fields(self) -> str:
        """Read the form. Return the label of a bad number, or "" on success."""
        blank_ok = {"grass", "birch", "ragweed", "alder", "olive", "mugwort",
                    "wave_height", "wave_period", "sea_temp", "wave_dir"}
        values = {}
        for key, var in self.h_vars.items():
            raw = str(var.get() or "").strip().replace(",", ".")
            if not raw and key in blank_ok:
                values[key] = None
                continue
            try:
                values[key] = float(raw)
            except ValueError:
                return self._health_labels.get(key, key)
        h = self.store.state.setdefault("health", {})
        h.update(values)
        h["air_unavailable"] = bool(self.air_unavailable_var.get())
        return ""

    def _on_health_preset(self, name):
        if self._loading or name not in devtools.HEALTH_PRESETS:
            return
        self.store.apply_health_preset(name)
        self._fill_health_fields()
        if self._apply_health():
            self._set_status(f"Health: {name}")

    def _apply_health(self):
        if self._loading:
            return None
        bad = self._read_health_fields()
        if bad:
            self._set_status(f"Check the number: {bad}.")
            return False
        self.store.save()
        ok = self.store.push(mark_seen=True)
        if not ok:
            self._set_status("Choose a place on the Place tab first.")
            return False
        self._set_status("Health data applied.")
        return True

    # ------------------------------------------------------------------ alerts tab
    def _build_alerts_tab(self, wrap):
        body = self._card(wrap, "Scene alerts")
        self.alert_list_box = tk.Frame(body, bg=self.C["card"])
        self.alert_list_box.pack(fill="x")
        actions = self._row(body, pady=(4, 0))
        self._button(actions, "Clear scene alerts", self._clear_alerts,
                     kind="ghost", small=True).pack(side="left")
        self._button(actions, "Reset delivery", self._reset_delivery,
                     kind="ghost", small=True).pack(side="left", padx=(6, 0))

        body = self._card(wrap, "Alert builder")
        row = self._row(body)
        self._option_cell(row, "Template", self.template_var,
                          self.store.template_names(), width=22,
                          command=self._on_template, pad=(0, 6))
        self.new_btn = self._button(row, "New", self._new_alert_form, kind="soft", small=True)
        self.new_btn.pack(side="left", anchor="s", padx=(0, 0), pady=(0, 1))
        self._wide_cell(body, "Title", self.title_var)
        row = self._row(body)
        self._option_cell(row, "Severity", self.severity_var,
                          list(devtools.SEVERITY_LABELS.values()), width=8, pad=(0, 6))
        self._option_cell(row, "Category", self.category_var, self._cat_labels,
                          width=11, pad=(0, 6))
        self._option_cell(row, "Kind", self.kind_var, list(devtools.KINDS),
                          width=12, pad=(0, 0))
        row = self._row(body)
        self._option_cell(row, "Source", self.source_var, list(devtools.SOURCES),
                          width=18, pad=(0, 6))
        self._entry_cell(row, "Area", self.area_var, pad=(0, 0))
        self._wide_cell(body, "Headline", self.headline_var)
        self.desc_text = self._text_area(body, "Description", 3)
        self.instr_text = self._text_area(body, "What to do", 2)
        self._wide_cell(body, "Link", self.link_var)
        row = self._row(body, pady=(2, 0))
        self._check(row, "Send notification", self.notify_var).pack(side="left")
        self.save_btn = self._button(row, "Save alert", self._save_alert, kind="primary")
        self.save_btn.pack(side="right")

    def _fill_alert_form(self, raw: dict | None, editing_id: str = ""):
        was = self._loading
        self._loading = True
        raw = raw or {}
        self._editing_id = editing_id
        self.template_var.set("Custom")
        self.title_var.set(raw.get("title") or "")
        severity = str(raw.get("severity") or "severe").lower()
        self.severity_var.set(devtools.SEVERITY_LABELS.get(severity, "Severe"))
        category = raw.get("category") or "thunderstorm"
        self.category_var.set(devtools.CATEGORY_LABELS.get(category, "Weather alert"))
        kind = raw.get("kind") if raw.get("kind") in devtools.KINDS else devtools.KIND_OFFICIAL
        self.kind_var.set(kind)
        source = raw.get("source") or "National Weather Service"
        self.source_var.set(source if source in devtools.SOURCES else "Weather Alert Monitor")
        self.area_var.set(raw.get("area") or "")
        self.headline_var.set(raw.get("headline") or "")
        self.link_var.set(raw.get("link") or "")
        self._set_text(self.desc_text, raw.get("description") or "")
        self._set_text(self.instr_text, raw.get("instruction") or "")
        self.save_btn.config(text="Update alert" if self._editing_id else "Save alert")
        self._loading = was

    def _new_alert_form(self):
        self._fill_alert_form({
            "severity": "severe", "category": "thunderstorm", "kind": devtools.KIND_OFFICIAL,
            "source": "National Weather Service", "link": "https://www.weather.gov",
        })
        self._set_status("New alert form.")

    def _on_template(self, name):
        if self._loading:
            return
        if name == "Custom":
            self._set_status("Custom alert.")
            return
        data = self.store.template(name)
        if not data:
            return
        self._fill_alert_form(data)
        was = self._loading
        self._loading = True
        self.template_var.set(name)
        self._loading = was
        self._set_status(f"Template: {name}")

    def _read_alert_form(self):
        source = self.source_var.get().strip() or "Weather Alert Monitor"
        return {
            "title": self.title_var.get().strip(),
            "severity": devtools.SEVERITY_KEYS.get(self.severity_var.get().lower(), "moderate"),
            "category": self._cat_to_key.get(self.category_var.get(), "other"),
            "kind": self.kind_var.get() if self.kind_var.get() in devtools.KINDS
            else devtools.KIND_OFFICIAL,
            "source": source,
            "area": self.area_var.get().strip(),
            "headline": self.headline_var.get().strip(),
            "description": self._get_text(self.desc_text),
            "instruction": self._get_text(self.instr_text),
            "link": self.link_var.get().strip(),
        }

    def _save_alert(self):
        if self._loading:
            return
        raw = self._read_alert_form()
        if not raw["title"]:
            self._set_status("Enter a title first.")
            return
        alert = self.store.upsert_alert(raw, self._editing_id)
        self._editing_id = alert["id"]
        self.save_btn.config(text="Update alert")
        notify = bool(self.notify_var.get())
        if notify:
            ok = self.store.trigger_alert(alert["id"])
        else:
            ok = self.store.push(mark_seen=True)
        self._render_alerts()
        if not ok:
            self._set_status("Alert saved. Choose a place to show it.")
        elif notify:
            self._set_status(f"Alert saved and sent: {alert['title']}")
        else:
            self._set_status(f"Alert saved: {alert['title']}")

    def _render_alerts(self):
        C = self.C
        for child in self.alert_list_box.winfo_children():
            child.destroy()
        alerts = self.store.state.get("alerts") or []
        if not alerts:
            tk.Label(self.alert_list_box, text="No scene alerts yet. Pick a template below or fill the fields.",
                     font=theme.font(8), fg=C["muted"], bg=C["card"], anchor="w",
                     justify="left", wraplength=420).pack(anchor="w", pady=(0, 2))
        else:
            for raw in alerts:
                row = tk.Frame(self.alert_list_box, bg=C["card"],
                               highlightbackground=C["border"], highlightthickness=1)
                row.pack(fill="x", pady=(0, 4))
                info = tk.Frame(row, bg=C["card"])
                info.pack(side="left", fill="x", expand=True, padx=8, pady=5)
                tk.Label(info, text=raw.get("title") or "Weather alert",
                         font=theme.font(9, "bold"), fg=C["text"], bg=C["card"],
                         anchor="w", justify="left", wraplength=210).pack(anchor="w")
                severity = devtools.SEVERITY_LABELS.get(raw.get("severity"), "Moderate")
                category = devtools.CATEGORY_LABELS.get(raw.get("category"), "Weather alert")
                source = raw.get("source") or ""
                meta = f"{severity} · {category}" + (f" · {source}" if source else "")
                tk.Label(info, text=meta, font=theme.font(7), fg=C["muted"],
                         bg=C["card"], anchor="w", justify="left", wraplength=210).pack(anchor="w")
                buttons = tk.Frame(row, bg=C["card"])
                buttons.pack(side="right", padx=(2, 5), pady=5)
                alert_id = raw.get("id") or ""
                self._button(buttons, "Load", lambda a=alert_id: self._load_alert(a),
                             kind="ghost", small=True).pack(side="left")
                self._button(buttons, "Notify", lambda a=alert_id: self._trigger_alert(a),
                             kind="primary", small=True).pack(side="left", padx=3)
                self._button(buttons, "Remove", lambda a=alert_id: self._remove_alert(a),
                             kind="danger", small=True).pack(side="left")
        scroll = self.tab_scrolls.get("alerts")
        if scroll is not None:
            try:
                scroll.bind_children_wheel()
            except Exception:
                pass

    def _load_alert(self, alert_id):
        raw = self.store.get_alert(alert_id)
        if raw is None:
            return
        self._fill_alert_form(raw, editing_id=alert_id)
        self._set_status(f"Loaded: {raw.get('title')}")

    def _trigger_alert(self, alert_id):
        raw = self.store.get_alert(alert_id)
        if raw is None:
            return
        ok = self.store.trigger_alert(alert_id)
        if ok:
            self._set_status(f"Alert sent: {raw.get('title')}")
        else:
            self._set_status("Choose a place on the Place tab first.")

    def _remove_alert(self, alert_id):
        if not self.store.remove_alert(alert_id):
            return
        if self._editing_id == alert_id:
            self._new_alert_form()
        self.store.push(mark_seen=True)
        self._render_alerts()
        self._set_status("Alert removed.")

    def _clear_alerts(self):
        self.store.clear_alerts()
        self._new_alert_form()
        self.store.push(mark_seen=True)
        self._render_alerts()
        self._set_status("Scene alerts cleared.")

    def _reset_delivery(self):
        if self.store.reset_delivery_all():
            self._set_status("Delivery history cleared.")
        else:
            self._set_status("No place set.")

    # ------------------------------------------------------------------ place tab
    def _build_place_tab(self, wrap):
        body = self._card(wrap, "Current place")
        self.place_label = tk.Label(body, text="", font=theme.font(11, "bold"),
                                    fg=self.C["text"], bg=self.C["card"], anchor="w",
                                    justify="left", wraplength=420)
        self.place_label.pack(anchor="w")
        self.place_note = tk.Label(body, text="", font=theme.font(7), fg=self.C["muted"],
                                   bg=self.C["card"], anchor="w", justify="left",
                                   wraplength=420)
        self.place_note.pack(anchor="w", pady=(2, 0))

        body = self._card(wrap, "Quick places")
        grid = tk.Frame(body, bg=self.C["card"])
        grid.pack(fill="x")
        for index, place in enumerate(devtools.QUICK_PLACES):
            btn = self._button(grid, place["name"],
                               lambda p=dict(place): self._set_place(p), small=True)
            btn.grid(row=index // 4, column=index % 4, sticky="ew", padx=2, pady=2)
        for col in range(4):
            grid.grid_columnconfigure(col, weight=1, uniform="qp")

        body = self._card(wrap, "Custom place")
        row = self._row(body)
        self._entry_cell(row, "Name", self.p_name_var, pad=(0, 6))
        self._entry_cell(row, "Region", self.p_region_var, pad=(0, 6))
        self._entry_cell(row, "Country", self.p_country_var, pad=(0, 0))
        row = self._row(body)
        self._entry_cell(row, "Country code", self.p_code_var, pad=(0, 6))
        self._entry_cell(row, "Latitude", self.p_lat_var, pad=(0, 6))
        self._entry_cell(row, "Longitude", self.p_lon_var, pad=(0, 0))
        row = self._row(body)
        self._entry_cell(row, "UTC offset (hours)", self.p_offset_var, pad=(0, 6))
        self._button(row, "Set place", self._set_custom_place, kind="primary").pack(
            side="left", anchor="s", pady=(14, 0))
        tk.Label(body, text="The scene weather works for any place. The quick places also set a UTC offset.",
                 font=theme.font(7), fg=self.C["muted"], bg=self.C["card"],
                 anchor="w", justify="left", wraplength=420).pack(anchor="w", pady=(6, 0))
        self._update_place_label()

    def _fill_place_fields(self):
        offset, _local = devtools.place_offset(self.app.settings.place)
        self.p_offset_var.set(self._fmt(offset / 3600.0))

    def _update_place_label(self):
        try:
            place = self.app.settings.place
        except Exception:
            place = {}
        name = place.get("name") if place else ""
        if not name:
            self.place_label.config(text="No place set")
            self.place_note.config(text="Pick a quick place or enter a custom place below.")
            return
        parts = [name] + [p for p in (place.get("admin1"), place.get("country")) if p]
        self.place_label.config(text=", ".join(parts))
        note = f"{place.get('country_code') or '--'} · {place.get('lat')}, {place.get('lon')} · {place.get('timezone') or 'auto'}"
        self.place_note.config(text=note)

    def _set_place(self, place):
        place = dict(place)
        # Director uses one scene place. Keep only the selected place so old
        # locations cannot mix into the header, weather or forecast alerts.
        if getattr(self.app, "welcome", None) is not None:
            # The first-run setup is open: finish it so the main window has a
            # top bar and pages before the scene is applied.
            try:
                self.app.settings.set_place(place)
                self.app.settings.set("places", [self.app.settings.place])
                self.app.settings.save()
                self.app.finish_setup()
            except Exception:
                pass
        try:
            self.app.set_place(place)
        except Exception:
            try:
                self.app.settings.set_place(place)
            except Exception:
                pass
        try:
            self.app.settings.set("places", [self.app.settings.place])
            self.app.settings.save()
        except Exception:
            pass
        self.store.push(mark_seen=True)
        try:
            self.app._update_clock()
        except Exception:
            pass
        self._update_place_label()
        self._set_status(f"Place set: {place.get('name') or 'Custom place'}")

    def _set_custom_place(self):
        name = self.p_name_var.get().strip() or "Custom place"
        try:
            lat = float(self.p_lat_var.get().strip().replace(",", "."))
            lon = float(self.p_lon_var.get().strip().replace(",", "."))
        except ValueError:
            self._set_status("Enter latitude and longitude numbers.")
            return
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            self._set_status("Latitude must be -90 to 90 and longitude -180 to 180.")
            return
        offset = devtools.parse_utc_offset(self.p_offset_var.get())
        if offset is None:
            self._set_status("UTC offset must be a number, for example 1 or -5.")
            return
        place = {
            "name": name,
            "admin1": self.p_region_var.get().strip(),
            "country": self.p_country_var.get().strip(),
            "country_code": self.p_code_var.get().strip().upper()[:2],
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "timezone": devtools.format_utc_offset(offset),
            "population": 0,
        }
        self._set_place(place)

    # ------------------------------------------------------------------ window
    def _toggle_topmost(self):
        self._topmost = not self._topmost
        try:
            self.attributes("-topmost", self._topmost)
        except tk.TclError:
            pass
        self.pin_btn.config(text="Keep on top: On" if self._topmost else "Keep on top: Off")

    def _close(self):
        self.host.close()
