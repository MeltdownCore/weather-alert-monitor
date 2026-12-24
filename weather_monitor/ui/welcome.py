"""First-run setup wizard."""
from __future__ import annotations

import threading
import tkinter as tk

from .. import api, config, i18n, sounds, theme, toasts
from ..utils import mix
from . import paint
from .icons import draw_icon
from .scene import SceneState, draw_scene
from .widgets import (GradientCard, PillButton, RoundCard, ScrollFrame, Segmented, StyledEntry,
                      Toggle, label)


class StepDots(tk.Canvas):
    def __init__(self, master, count, bg=None):
        bg = bg or theme.CARD
        super().__init__(master, width=count * 22, height=16, bg=bg, highlightthickness=0, bd=0)
        self.count = count
        self.bg = bg
        self.index = 0
        self._draw()

    def set(self, index):
        self.index = index
        self._draw()

    def _draw(self):
        self.delete("all")
        for i in range(self.count):
            color = theme.ACCENT if i == self.index else "#2A3A57"
            self.create_oval(4 + i * 22, 6, 14 + i * 22, 16 if i == self.index else 14,
                             fill=color, outline="")


class WelcomeView(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.step = 0
        self.steps = 5
        self.pending_sounds = {}
        self.detected_place = None
        self._build()
        self._show_step(0)

    # ------------------------------------------------------------------ layout
    def _build(self):
        self.grid_columnconfigure(0, weight=3, uniform="welcome")
        self.grid_columnconfigure(1, weight=2, uniform="welcome")
        self.grid_rowconfigure(0, weight=1)

        self.hero = GradientCard(self, top="#123257", bottom="#070C17", radius=0,
                                 border="#0B1220", glow="#2A6FBF", glow_xy=(0.35, 0.35))
        self.hero.grid(row=0, column=0, sticky="nsew")
        self.hero.bind("<Configure>", lambda e: self._draw_hero(), add="+")
        self.scene_state = SceneState()
        self._anim = None
        self.after(60, self._start_anim)

        self.panel = tk.Frame(self, bg=theme.CARD)
        self.panel.grid(row=0, column=1, sticky="nsew")
        self.panel.grid_columnconfigure(0, weight=1)
        self.panel.grid_rowconfigure(1, weight=1)

        top = tk.Frame(self.panel, bg=theme.CARD)
        top.grid(row=0, column=0, sticky="ew", padx=38, pady=(34, 0))
        brand = tk.Canvas(top, width=34, height=34, bg=theme.CARD, highlightthickness=0, bd=0)
        brand.pack(side="left")
        paint.round_rect(brand, 0, 0, 34, 34, 10, fill=theme.ACCENT, outline="")
        draw_icon(brand, "radar", 17, 17, 15, "#FFFFFF", 1.6)
        label(top, "WEATHER ALERT MONITOR", 9, "bold", theme.TEXT, bg=theme.CARD).pack(
            side="left", padx=10)
        self.dots = StepDots(top, self.steps, bg=theme.CARD)
        self.dots.pack(side="right")

        self.body = tk.Frame(self.panel, bg=theme.CARD)
        self.body.grid(row=1, column=0, sticky="nsew", padx=38, pady=(26, 0))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.footer = tk.Frame(self.panel, bg=theme.CARD)
        self.footer.grid(row=2, column=0, sticky="ew", padx=38, pady=(10, 30))
        self.back_btn = PillButton(self.footer, "Back", command=self.back, variant="ghost",
                                   height=40, width=96, font=theme.font(9, "bold"))
        self.back_btn.pack(side="left")
        self.next_btn = PillButton(self.footer, "Continue", command=self.next, height=40,
                                   width=150, icon="arrow", font=theme.font(9, "bold"))
        self.next_btn.pack(side="right")
        self.skip = tk.Label(self.footer, text="Skip setup", font=theme.font(8), fg=theme.MUTED,
                             bg=theme.CARD, cursor="hand2")
        self.skip.pack(side="right", padx=12)
        self.skip.bind("<Button-1>", lambda e: self.finish())

        self.pages = [self._step_welcome(), self._step_location(), self._step_units(),
                      self._step_sounds(), self._step_notify()]
        for page in self.pages:
            page.grid(row=0, column=0, sticky="nsew")
        # restore default place if the user already has one
        if self.app.settings.has_place:
            p = self.app.settings.place
            self.detected_place = p
            self.location_line.config(text=f"Current: {p['name']}")

    def _start_anim(self):
        self._draw_hero()
        self._tick()

    def _tick(self):
        self._draw_scene()
        self.after(45, self._tick)

    def _draw_hero(self):
        self.hero.delete("art")
        w, h = self.hero.winfo_width(), self.hero.winfo_height()
        if w < 80 or h < 80:
            return
        pad = min(64, int(w * 0.08))
        text_w = max(240, w - pad * 2 - 40)
        self.hero.create_text(pad, h * 0.17, text="Weather alerts that\nreach you first.",
                              anchor="nw", font=theme.font(26, "bold"), fill="#F2F7FF",
                              width=text_w, tags="art")
        self.hero.create_text(pad, h * 0.17 + 104, anchor="nw", tags="art", fill="#9DBCDA",
                              font=theme.font(10), width=text_w,
                              text="Live conditions, alerts and rain radar for any place on Earth. "
                                   "Free data. No account. Runs on your desktop.")
        bullets = [
            ("bell", "Windows notifications for tornado, storm, flood and more"),
            ("radar", "Animated rain radar for your area"),
            ("sun", "Current weather, feels-like, humidity, wind and pressure"),
            ("forecast", "7-day and 24-hour forecast"),
        ]
        y = h * 0.52
        for icon, text in bullets:
            draw_icon(self.hero, icon, pad, y, 16, theme.ACCENT, 1.7, tags="art")
            self.hero.create_text(pad + 28, y, text=text, anchor="w", font=theme.font(10),
                                  fill="#C7D8EA", width=max(200, w - pad * 2 - 40), tags="art")
            y += 32
        if not hasattr(self, "_scene_tag"):
            self._scene_tag = "scene"

    def _draw_scene(self):
        w, h = self.hero.winfo_width(), self.hero.winfo_height()
        if w < 80:
            return
        size = min(300, w * 0.34, h * 0.36)
        draw_scene(self.hero, w - size - 16, h - size - 10, size, size, "partly", True,
                   self.scene_state, 0.045, tags="scene", moon_bg="#123257")

    # ------------------------------------------------------------------ steps
    def _step_welcome(self):
        page = tk.Frame(self.body, bg=theme.CARD)
        label(page, "Welcome", 20, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w", pady=(10, 6))
        label(page, "This monitor checks the weather for your location and tells you about "
                    "dangerous conditions, even when the window is closed.",
              9, fg=theme.MUTED, bg=theme.CARD, wraplength=330, justify="left").pack(anchor="w")
        card = RoundCard(page, radius=16, pad=18)
        card.pack(fill="x", pady=22)
        rows = [
            ("pin", "1. Pick your place", "Any city, town or village on Earth."),
            ("refresh", "2. Choose a refresh time", "Five minutes is a good default."),
            ("sound", "3. Add your alert sounds", "Use your own .mp3 files for the four big warnings."),
            ("bell", "4. Turn on notifications", "Windows toasts and optional sound."),
        ]
        for icon, title, text in rows:
            r = tk.Frame(card.body, bg=card.fill)
            r.pack(fill="x", pady=6)
            ic = tk.Canvas(r, width=26, height=26, bg=card.fill, highlightthickness=0, bd=0)
            ic.pack(side="left")
            draw_icon(ic, icon, 13, 13, 17, theme.ACCENT, 1.7)
            t = tk.Frame(r, bg=card.fill)
            t.pack(side="left", padx=10)
            label(t, title, 9, "bold", theme.TEXT, bg=card.fill).pack(anchor="w")
            label(t, text, 8, fg=theme.MUTED, bg=card.fill).pack(anchor="w")
        label(page, "Everything runs offline-friendly: your last weather data is saved "
                    "and shown again if the connection drops.",
              8, fg=theme.MUTED_DIM, bg=theme.CARD, wraplength=330, justify="left").pack(anchor="w")
        return page

    def _step_location(self):
        page = tk.Frame(self.body, bg=theme.CARD)
        label(page, "Where are you?", 18, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w", pady=(6, 4))
        label(page, "Search for a town or city, or let the app find you from your internet address.",
              9, fg=theme.MUTED, bg=theme.CARD, wraplength=330, justify="left").pack(anchor="w")
        row = tk.Frame(page, bg=theme.CARD)
        row.pack(fill="x", pady=(16, 8))
        self.search_var = tk.StringVar()
        self.search_entry = StyledEntry(row, textvariable=self.search_var, icon="search", height=42,
                                        bg=theme.CARD)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.entry.bind("<Return>", lambda e: self.do_search())
        PillButton(row, "Search", command=self.do_search, height=40, width=86,
                   font=theme.font(9, "bold")).pack(side="left", padx=(8, 0))
        detect = PillButton(page, "Detect my location", command=self.detect, variant="soft",
                            icon="pin", height=36, font=theme.font(9, "bold"))
        detect.pack(anchor="w")
        picker = PillButton(page, i18n.t("settings.map_pick"), command=self._open_map_picker,
                            variant="ghost", icon="pin", height=34, font=theme.font(9, "bold"))
        picker.pack(anchor="w", pady=(6, 0))
        self.location_line = label(page, "No place selected yet.", 8, fg=theme.MUTED, bg=theme.CARD)
        self.location_line.pack(anchor="w", pady=(12, 4))
        self.results_box = tk.Frame(page, bg=theme.CARD)
        self.results_box.pack(fill="both", expand=True)
        self.results_scroll = None
        return page

    def _step_units(self):
        page = tk.Frame(self.body, bg=theme.CARD)
        label(page, "Your units", 18, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w", pady=(6, 4))
        label(page, "Change these later in Settings.", 9, fg=theme.MUTED, bg=theme.CARD).pack(anchor="w")
        card = RoundCard(page, radius=16, pad=18)
        card.pack(fill="x", pady=18)
        self.temp_seg = self._row(card, "Temperature", [("c", "Celsius"), ("f", "Fahrenheit")], "c")
        self.wind_seg = self._row(card, "Wind", [("kmh", "km/h"), ("mph", "mph"), ("ms", "m/s")], "kmh")
        self.pressure_seg = self._row(card, "Pressure", [("hpa", "hPa"), ("inhg", "inHg")], "hpa")
        self.refresh_seg = self._row(card, "Refresh every", [(str(m), f"{m} min") for m in
                                                              config.REFRESH_CHOICES], "5")
        note = label(page, "A refresh every 5 minutes is recommended. Faster refresh uses a little "
                           "more data; 1 minute is the fastest.",
                     8, fg=theme.MUTED_DIM, bg=theme.CARD, wraplength=330, justify="left")
        note.pack(anchor="w")
        return page

    def _row(self, card, title, options, value):
        row = tk.Frame(card.body, bg=card.fill)
        row.pack(fill="x", pady=6)
        label(row, title, 9, fg=theme.TEXT_SOFT, bg=card.fill).pack(side="left")
        seg = Segmented(row, options, value, None, bg=card.fill, height=30, font=theme.font(8, "bold"))
        seg.pack(side="right")
        return seg

    def _step_sounds(self):
        page = tk.Frame(self.body, bg=theme.CARD)
        label(page, "Alert sounds", 18, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w", pady=(6, 4))
        label(page, "Choose your .mp3 files for the four most urgent warnings. "
                    "If you skip this, the app uses the emergency tone of your country.",
              9, fg=theme.MUTED, bg=theme.CARD, wraplength=330, justify="left").pack(anchor="w")
        card = RoundCard(page, radius=16, pad=16)
        card.pack(fill="x", pady=14)
        self.sound_labels = {}
        for key in config.SOUND_KEYS:
            row = tk.Frame(card.body, bg=card.fill)
            row.pack(fill="x", pady=5)
            left = tk.Frame(row, bg=card.fill)
            left.pack(side="left", fill="x", expand=True)
            label(left, config.SOUND_LABELS[key], 9, "bold", theme.TEXT, bg=card.fill).pack(anchor="w")
            status = label(left, "Built-in tone", 8, fg=theme.MUTED, bg=card.fill)
            status.pack(anchor="w")
            self.sound_labels[key] = status
            PillButton(row, "Choose", command=lambda k=key: self.choose_sound(k), height=30,
                       width=84, variant="soft", font=theme.font(8, "bold")).pack(side="right")
            PillButton(row, "Test", command=lambda k=key: self.test_sound(k), height=30, width=64,
                       variant="ghost", font=theme.font(8)).pack(side="right", padx=6)
        r = tk.Frame(page, bg=theme.CARD)
        r.pack(fill="x", pady=8)
        label(r, "Play a sound with alerts", 9, fg=theme.TEXT_SOFT, bg=theme.CARD).pack(side="left")
        self.sound_toggle = Toggle(r, self.app.settings.get("sound_enabled", True),
                                   self._set_sound_enabled, bg=theme.CARD)
        self.sound_toggle.pack(side="right")
        return page

    def _step_notify(self):
        page = tk.Frame(self.body, bg=theme.CARD)
        label(page, "Never miss a warning", 18, "bold", theme.TEXT, bg=theme.CARD).pack(anchor="w",
                                                                                       pady=(6, 4))
        label(page, "Windows shows a notification for each new alert. The app also flashes its "
                    "taskbar button.", 9, fg=theme.MUTED, bg=theme.CARD, wraplength=330,
              justify="left").pack(anchor="w")
        card = RoundCard(page, radius=16, pad=18)
        card.pack(fill="x", pady=18)
        r1 = tk.Frame(card.body, bg=card.fill)
        r1.pack(fill="x", pady=6)
        label(r1, "Windows notifications", 9, "bold", theme.TEXT, bg=card.fill).pack(side="left")
        self.notify_toggle = Toggle(r1, self.app.settings.get("notifications", True), None, bg=card.fill)
        self.notify_toggle.pack(side="right")
        r2 = tk.Frame(card.body, bg=card.fill)
        r2.pack(fill="x", pady=6)
        label(r2, "Official warnings (US NWS, GDACS)", 9, fg=theme.TEXT_SOFT, bg=card.fill).pack(side="left")
        self.official_toggle = Toggle(r2, True, None, bg=card.fill)
        self.official_toggle.pack(side="right")
        r3 = tk.Frame(card.body, bg=card.fill)
        r3.pack(fill="x", pady=6)
        label(r3, "Forecast alerts (every country)", 9, fg=theme.TEXT_SOFT, bg=card.fill).pack(side="left")
        self.forecast_toggle = Toggle(r3, True, None, bg=card.fill)
        self.forecast_toggle.pack(side="right")
        label(card.body, "You can test this now. A test notification will appear in the corner "
                         "of your screen.", 8, fg=theme.MUTED_DIM, bg=card.fill,
              wraplength=380, justify="left").pack(anchor="w", pady=(8, 4))
        PillButton(card.body, "Send a test notification", command=self.test_toast, height=34,
                   variant="soft", icon="bell", font=theme.font(9, "bold")).pack(anchor="w")
        label(page, "Free data from Open-Meteo, RainViewer, NASA GIBS, NWS and GDACS. "
                    "No account is needed and no data is sent anywhere else.",
              8, fg=theme.MUTED_DIM, bg=theme.CARD, wraplength=330, justify="left").pack(anchor="w")
        return page

    # ------------------------------------------------------------------ actions
    def _show_step(self, index):
        self.step = max(0, min(self.steps - 1, index))
        self.pages[self.step].tkraise()
        self.dots.set(self.step)
        labels = ["Get started", "Continue", "Continue", "Continue", "Finish"]
        self.next_btn.set_text(labels[self.step])
        self.back_btn.set_text("Back")

    def next(self):
        if self.step == 1 and not self._place_selected():
            self.location_line.config(text="Please choose a place first, or press Detect.",
                                      fg=theme.WARN)
            return
        if self.step == 1:
            self.app.settings.set_place(self.detected_place)
        if self.step == 2:
            self._save_units()
        if self.step >= self.steps - 1:
            self.finish()
            return
        self._show_step(self.step + 1)

    def back(self):
        self._show_step(self.step - 1)

    def _place_selected(self):
        return bool(self.detected_place and self.detected_place.get("lat") is not None)

    def _save_units(self):
        s = self.app.settings
        s.set("units.temp", self.temp_seg.value)
        s.set("units.wind", self.wind_seg.value)
        s.set("units.pressure", self.pressure_seg.value)
        try:
            s.set("refresh_minutes", int(self.refresh_seg.value))
        except (TypeError, ValueError):
            s.set("refresh_minutes", 5)
        s.save()

    def do_search(self):
        query = self.search_var.get().strip()
        if len(query) < 2:
            self.location_line.config(text="Type at least 2 letters of the place name.", fg=theme.WARN)
            return
        self.location_line.config(text=f"Searching for “{query}”…", fg=theme.MUTED)
        threading.Thread(target=self._search_worker, args=(query,), daemon=True).start()

    def _ui(self, callback):
        """Run callback on the Tk main thread from a worker thread."""
        def run():
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            callback()
        post = getattr(self.app, "post_ui", None)
        if callable(post):
            post(run)
            return
        try:
            self.after(0, run)
        except (tk.TclError, RuntimeError):
            pass

    def _search_worker(self, query):
        try:
            results = api.geocode(query, count=6)
        except Exception:
            results = []
        self._ui(lambda: self._show_results(results))

    def _show_results(self, results):
        for child in self.results_box.winfo_children():
            child.destroy()
        if not results:
            self.location_line.config(text="No place found. Try another spelling.", fg=theme.WARN)
            return
        self.location_line.config(text=f"{len(results)} places found. Pick one:", fg=theme.MUTED)
        for place in results:
            card = RoundCard(self.results_box, radius=12, pad=10, hoverable=True, height=54)
            card.pack(fill="x", pady=2)
            detail = ", ".join([p for p in (place.get("admin1"), place.get("country")) if p])
            label(card.body, place["name"], 9, "bold", theme.TEXT, bg=card.fill).pack(anchor="w")
            label(card.body, detail or "—", 8, fg=theme.MUTED, bg=card.fill).pack(anchor="w")
            for widget in (card, card.body, *card.body.winfo_children()):
                widget.bind("<Button-1>", lambda e, p=place: self._pick(p))
                try:
                    widget.configure(cursor="hand2")
                except tk.TclError:
                    pass

    def _pick(self, place):
        self.detected_place = place
        detail = ", ".join([p for p in (place.get("admin1"), place.get("country")) if p])
        self.location_line.config(text=f"Selected: {place['name']}" + (f" · {detail}" if detail else ""),
                                  fg=theme.OK)
        for child in self.results_box.winfo_children():
            child.destroy()

    def _open_map_picker(self):
        from .map_picker import MapPickerDialog
        MapPickerDialog(self, self.app,
                        initial_place=self.detected_place or self.app.settings.place,
                        on_pick=self._pick)

    def detect(self):
        self.location_line.config(text="Looking up your location…", fg=theme.MUTED)
        threading.Thread(target=self._detect_worker, daemon=True).start()

    def _detect_worker(self):
        place = api.locate_by_ip()
        self._ui(lambda: self._detected(place))

    def _detected(self, place):
        if not place:
            self.location_line.config(text="Could not detect you. Search for your city instead.",
                                      fg=theme.WARN)
            return
        self._pick(place)
        if place.get("approximate"):
            self.location_line.config(
                text=f"Selected: {place['name']} (approximate, from your internet address)",
                fg=theme.OK)

    def choose_sound(self, key):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title=f"Choose the sound for {config.SOUND_LABELS[key]}",
            filetypes=[("MP3 audio", "*.mp3"), ("WAV audio", "*.wav"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            target = sounds.import_sound(path, key)
            self.app.settings.set(f"sounds.{key}", str(target))
            self.app.settings.save()
            self.sound_labels[key].config(text=f"Your file: {target.name}", fg=theme.OK)
            self.test_sound(key)
        except ValueError as exc:
            self.sound_labels[key].config(text=str(exc), fg=theme.EXTREME)
        except OSError as exc:
            self.sound_labels[key].config(text=f"Could not copy: {exc}", fg=theme.EXTREME)

    def test_sound(self, key):
        if not self.app.settings.get("sound_enabled", True):
            return
        from ..sounds import player
        if key == "tornado":
            player().play(key, self.app.settings, loop=False)
        else:
            player().play(key, self.app.settings)

    def _set_sound_enabled(self, value):
        self.app.settings.set("sound_enabled", value)
        self.app.settings.save()
        if not value:
            from ..sounds import player
            player().stop()

    def test_toast(self):
        toasts.show_test_toast()
        if self.sound_toggle.value:
            path = sounds.resolve_sound("flood", self.app.settings)
            if path:
                sounds.player().play_file(path, volume=int(self.app.settings.get("sound_volume", 85)))
        self.app.settings.set("notifications", self.notify_toggle.value)
        self.app.settings.set("notify_official", self.official_toggle.value)
        self.app.settings.set("notify_derived", self.forecast_toggle.value)
        self.app.settings.save()

    def finish(self):
        if self._place_selected():
            self.app.settings.set_place(self.detected_place)
        elif not self.app.settings.has_place:
            # no fake location: finish, then the app opens Settings for a real place
            self.app.settings.set("setup_complete", True)
            self.app.settings.save()
        self._save_units()
        self.app.settings.set("notifications", self.notify_toggle.value)
        self.app.settings.set("notify_official", self.official_toggle.value)
        self.app.settings.set("notify_derived", self.forecast_toggle.value)
        self.app.settings.set("sound_enabled", self.sound_toggle.value)
        self.app.settings.set("last_seen_version", config.VERSION)
        self.app.settings.save()
        self.app.finish_setup()
