"""Main window, navigation, refresh loop and notification dispatch."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import (alert_text, alert_tracking, api, automation, commands, config, cyclones, diagnostics,
               diary, events, i18n, lightning, official, phoneview, river, smoke, snow,
               solar, space, station, stations, theme, tides, toasts, tray, updater, voice)
from .alerts import (ack_repeat_due, build_alerts, diff_forecast, event_alerts,
                     explain_notifications, filter_for_notifications,
                     forecast_change_alerts, forecast_snapshot, in_quiet_hours,
                     merge_forecast_changes, should_ack)
from .mini import MiniWindow
from .sounds import player as sound_player, probe_duration, resolve_sound
from .store import (JsonCache, Settings, append_history, append_notification_log)
from .ui import paint
from .ui.anim import Anim
from .ui.icons import draw_icon, set_window_icon
from .ui.overlay import AlertToast
from .ui.scene import Spinner
from .ui.close_dialog import CloseDialog
from .ui.widgets import Chip, IconButton
from .utils import (clamp, fmt_speed, fmt_temp, human_time_ago, mix, short_place,
                    speed_unit_label, truncate)

NAV = (
    ("dashboard", "nav.dashboard", "dashboard"),
    ("radar", "nav.radar", "radar"),
    ("forecast", "nav.forecast", "forecast"),
    ("outdoors", "nav.outdoors", "sun"),
    ("health", "nav.health", "shield"),
    ("alerts", "nav.alerts", "alerts"),
    ("places", "nav.places", "pin"),
    ("plans", "nav.plans", "clock"),
    ("settings", "nav.settings", "settings"),
    ("changelog", "nav.changelog", "changelog"),
)
NAV_KEYS = {item[0] for item in NAV}


class NavItem(tk.Canvas):
    def __init__(self, master, key, title, icon, command, bg=None):
        bg = bg or theme.SIDEBAR
        super().__init__(master, bg=bg, height=44, highlightthickness=1,
                         highlightbackground=bg, highlightcolor=theme.ACCENT,
                         takefocus=1, bd=0, width=196)
        self.key = key
        self.title = title
        self.icon = icon
        self.command = command
        self.bg = bg
        self.active = False
        self.hover = 0.0
        self.badge = 0
        self._anim = Anim(self)
        self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Button-1>", lambda e: self._pick())
        self.bind("<Return>", lambda e: self._pick())
        self.bind("<space>", lambda e: self._pick())
        self.bind("<Configure>", lambda e: self._draw())

    def _pick(self):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self.command(self.key)
        return "break"

    def set_active(self, active):
        self.active = active
        self._draw()

    def set_badge(self, count):
        if count != self.badge:
            self.badge = count
            self._draw()

    def _hover(self, inside):
        start = self.hover
        target = 1.0 if inside else 0.0
        self._anim.tween(150, lambda t: self._frame(start + (target - start) * t))

    def _frame(self, v):
        self.hover = v
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width() or 196
        h = 44
        if self.active:
            paint.round_rect(self, 0, 0, w, h, 0, fill=mix(theme.ACCENT, theme.SIDEBAR, 0.88),
                             outline="")
            paint.round_rect(self, 0, 0, 3, h, 0, fill=theme.ACCENT, outline="")
        elif self.hover > 0.02:
            paint.round_rect(self, 0, 2, w, h - 2, 12,
                             fill=mix(theme.SIDEBAR, theme.CARD_HI, self.hover * 0.55),
                             outline="")
        color = theme.TEXT if self.active else mix(theme.MUTED, theme.TEXT_SOFT, self.hover)
        draw_icon(self, self.icon, 24, h / 2, 17, color, 1.7)
        self.create_text(44, h / 2 + 1, text=self.title, anchor="w",
                         font=theme.font(10, "bold" if self.active else "normal"), fill=color)
        if self.badge:
            bx = w - 16
            self.create_oval(bx - 10, h / 2 - 9, bx + 10, h / 2 + 9,
                             fill=theme.EXTREME, outline="")
            self.create_text(bx, h / 2 + 1, text=str(min(9, self.badge)),
                             font=theme.font(8, "bold"), fill="#FFFFFF")


class Sidebar(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.SIDEBAR, width=228)
        self.pack_propagate(False)
        self.app = app
        self.items = {}

        brand = tk.Frame(self, bg=theme.SIDEBAR, height=92)
        brand.pack(fill="x", pady=(18, 6), padx=16)
        logo = tk.Canvas(brand, width=42, height=42, bg=theme.SIDEBAR, highlightthickness=0, bd=0)
        logo.pack(side="left")
        paint.round_rect(logo, 0, 0, 42, 42, 13, fill=theme.ACCENT, outline="")
        paint.round_rect(logo, 3, 3, 39, 39, 10, fill=mix(theme.ACCENT, "#000000", 0.16),
                         outline="")
        draw_icon(logo, "sun", 21, 21, 24, theme.ON_ACCENT, 2.0)
        names = tk.Frame(brand, bg=theme.SIDEBAR)
        names.pack(side="left", padx=(10, 0))
        tk.Label(names, text="WEATHER", font=theme.font(10, "bold"), fg=theme.TEXT,
                 bg=theme.SIDEBAR).pack(anchor="w")
        tk.Label(names, text="Alert Monitor", font=theme.font(9), fg=theme.MUTED,
                 bg=theme.SIDEBAR).pack(anchor="w")

        nav = tk.Frame(self, bg=theme.SIDEBAR)
        nav.pack(fill="x", padx=16, pady=(6, 0))
        for key, title_key, icon in NAV:
            item = NavItem(nav, key, i18n.t(title_key), icon, self.app.go_to)
            item.pack(fill="x", pady=1)
            self.items[key] = item

        self.spacer = tk.Frame(self, bg=theme.SIDEBAR)
        self.spacer.pack(fill="both", expand=True)

        footer = tk.Frame(self, bg=theme.SIDEBAR)
        footer.pack(fill="x", padx=20, pady=14)
        tk.Label(footer, text=i18n.t("app.free_data"), font=theme.font(8, "bold"), fg=theme.OK,
                 bg=theme.SIDEBAR).pack(anchor="w")
        tk.Label(footer, text="Open-Meteo · RainViewer\nNWS · SPC · ECCC · DWD\nMeteoAlarm · BOM · GDACS",
                 font=theme.font(8), fg=theme.MUTED_DIM, bg=theme.SIDEBAR,
                 justify="left").pack(anchor="w", pady=(4, 6))
        tk.Label(footer, text=f"v{config.VERSION}", font=theme.font(8), fg=theme.MUTED_DIM,
                 bg=theme.SIDEBAR).pack(anchor="w")

    def set_active(self, key):
        for k, item in self.items.items():
            item.set_active(k == key)

    def set_badge(self, key, count):
        if key in self.items:
            self.items[key].set_badge(count)


class RefreshRing(tk.Canvas):
    def __init__(self, master, size=34, bg=None):
        super().__init__(master, width=size, height=size, bg=bg or theme.BG,
                         highlightthickness=0, bd=0)
        self.size = size
        self.progress = 1.0
        self.value_text = "5m"
        self._draw()

    def set(self, progress, text):
        self.progress = clamp(progress, 0, 1)
        self.value_text = text
        self._draw()

    def _draw(self):
        self.delete("all")
        s = self.size
        r = s / 2 - 3
        self.create_oval(s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r, outline=theme.CARD_HI, width=3)
        if self.progress > 0.01:
            self.create_arc(s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r, start=90,
                            extent=-360 * self.progress, style="arc", width=3,
                            outline=theme.ACCENT)
        self.create_text(s / 2, s / 2 + 1, text=self.value_text, font=theme.font(7, "bold"),
                         fill=theme.TEXT_SOFT)


class WeatherApp(tk.Tk):
    def __init__(self, settings_path: Path | None = None, demo: bool = False):
        toasts.set_process_aumid()
        super().__init__()
        set_window_icon(self)
        self.settings = Settings(settings_path)
        i18n.set_language(self.settings.get("language", "en"))
        theme.set_font_scale(self.settings.get("text_scale", 1.0))
        theme.set_reduce_motion(self.settings.get("reduce_motion", False))
        theme.apply(self.settings.get("theme", "graphite"),
                    self.settings.get("theme_custom", {}) or {})
        self.title(f"{config.APP_NAME} {config.VERSION}")
        self.configure(bg=theme.BG)
        self.minsize(1080, 700)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(int(self.settings.get("window.w", 1220)), sw - 40)
        h = min(int(self.settings.get("window.h", 760)), sh - 90)
        w, h = max(1060, w), max(680, h)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2 - 24)
        self.geometry(f"{w}x{h}+{x}+{y}")

        self.weather = None
        self.alerts = []
        self.place_data: dict[str, dict] = {}
        self.official_coverage = None
        self.last_check_at = 0.0
        self._last_tick_at = time.time()
        self._away_since = 0.0
        self._pending_toasts: dict[str, dict] = {}
        self._failed_until: dict[str, float] = {}
        self._failed_errors: dict[str, str] = {}
        self._force_refresh = False
        self._retry_job = None
        self._toast_retry_delays = (30.0, 120.0)
        self.radar_index = None
        self.confidence = None
        self.space = None
        self.station_data = None
        self.phone_server = None
        self._phone_sig = None
        self._automation_sent: set[str] = set()
        self.climate = None
        self.climate_key = ""
        self.climate_busy = False
        self.last_update = 0.0
        self.next_refresh_at = time.time() + self.settings.refresh_seconds()
        self.status = "idle"
        self.error_text = ""
        self.busy = False
        self.paused = False
        self.seq = 0
        self.queue: queue.Queue = queue.Queue()
        self.pages = {}
        self.current_page = None
        self.shell = None
        self.overlay = None
        self.demo = demo
        self.mini = None
        self.tray = None
        self.update_info = None
        self._spinner = None
        self._start_time = time.time()
        self._tick_job = None
        self._closing = False
        self._close_dialog = None
        self._hidden_to_tray = False
        self._last_briefing = ""
        self._update_busy = False
        try:
            updater.cleanup_update_dir()
            updater.cleanup_old_copy()
        except Exception:
            pass

        diagnostics.log("start", version=config.VERSION, frozen=config.is_frozen(),
                        language=self.settings.get("language", "en"), demo=bool(demo))
        self.cache = JsonCache(config.WEATHER_CACHE)
        cached = self.cache.read()
        if self._cache_ok(cached):
            self.weather = cached.get("weather")
            self.last_update = float(cached.get("saved", 0))
        self.air_cache = JsonCache(config.AIR_CACHE)
        self._previous_alerts = []
        self._alert_records = {}
        self._ack_reminders: dict[str, dict] = {}
        state = self._read_alert_state()
        active_key = self.settings.place_key(self.settings.place)
        if state.get("place_key") == active_key:
            last = float(state.get("last_check") or 0)
            if last and time.time() - last > 120:
                self._away_since = last
            self._previous_alerts = state.get("alerts") or []
            if isinstance(state.get("records"), dict):
                self._alert_records = state["records"]

        self.protocol("WM_DELETE_WINDOW", self.request_close)
        self.bind("<F5>", lambda e: self.request_refresh())
        self.bind("<Control-r>", lambda e: self.request_refresh())
        self.bind("<Control-Key-1>", lambda e: self.go_to("dashboard"))
        self.bind("<Control-Key-2>", lambda e: self.go_to("radar"))
        self.bind("<Control-Key-3>", lambda e: self.go_to("forecast"))
        self.bind("<Control-Key-4>", lambda e: self.go_to("health"))
        self.bind("<Control-Key-5>", lambda e: self.go_to("alerts"))
        self.bind("<Control-Key-6>", lambda e: self.go_to("settings"))
        self.bind("<Control-Key-7>", lambda e: self.go_to("changelog"))
        self.bind("<Control-Key-8>", lambda e: self.go_to("places"))
        self.bind("<Control-Key-9>", lambda e: self.go_to("plans"))
        self.bind("<Control-f>", self._focus_search)
        self.bind("<Control-m>", lambda e: self.toggle_mini())
        self.bind("<Escape>", self._escape)
        self.bind("<space>", self._space)
        self.after(120, self._poll)
        self.after(500, self._tick)
        self.after(1500, self._poll_commands)
        self.after(2500, self._maybe_start_mini)
        self.after(9000, self._auto_update_check)
        if self._pending_update_version():
            self.after(6500, self._announce_update)

        if self.settings.get("setup_complete") or demo:
            self.build_shell()
            self.after(280, self.request_refresh)
        else:
            self.show_welcome()

    # ------------------------------------------------------------------ shell
    def build_shell(self):
        if self.shell:
            return
        self.shell = tk.Frame(self, bg=theme.BG)
        self.shell.pack(fill="both", expand=True)
        self.sidebar = Sidebar(self.shell, self)
        self.sidebar.pack(side="left", fill="y")
        tk.Frame(self.shell, bg=theme.BORDER, width=1).pack(side="left", fill="y")

        self.main = tk.Frame(self.shell, bg=theme.BG)
        self.main.pack(side="left", fill="both", expand=True)
        self._build_topbar()
        self.host = tk.Frame(self.main, bg=theme.BG)
        self.host.pack(fill="both", expand=True, padx=20, pady=(4, 16))

        self.overlay = AlertToast(self.main, bg=theme.BG)
        self.go_to("dashboard", animate=False)
        self._update_status_ui()
        self.after(300, lambda: toasts.set_dark_title_bar(self.winfo_id()))
        if not getattr(self, "_toast_registered", False):
            self._toast_registered = True
            toasts.set_process_aumid()
            toasts.register()
        self._start_tray()
        self._sync_phone_view()

    def _start_tray(self):
        if os.name != "nt":
            return
        if self.tray is not None:
            return
        labels = {
            "open": i18n.t("tray.open"), "refresh": i18n.t("tray.refresh"),
            "mini": i18n.t("tray.mini"), "pause": i18n.t("tray.pause"),
            "snooze": i18n.t("tray.snooze"), "settings": i18n.t("tray.settings"),
            "quit": i18n.t("tray.quit"),
        }
        icon = config.resource_path("assets", "icon.ico")
        try:
            self.tray = tray.TrayIcon(str(icon), self._tray_tip(), labels)
            self.tray.start()
            if getattr(self.tray, "hwnd", None) is None:
                self.tray = None
        except Exception:
            self.tray = None

    def _checked_text(self) -> str:
        if not self.last_check_at:
            return ""
        return time.strftime("%H:%M", time.localtime(self.last_check_at))

    def _tray_tip(self) -> str:
        cur = (self.weather or {}).get("current") or {}
        temp = fmt_temp(cur.get("temp"), self.settings.temp_unit(), with_unit=True)
        checked = self._checked_text()
        tail = (" - " + i18n.t("mini.checked", time=checked)) if checked else ""
        if cur.get("temp") is None:
            return config.APP_NAME + tail
        state = i18n.t("tray.paused") if self.paused else i18n.count_text(len(self.alerts))
        return f"{config.APP_NAME} - {temp}, {state}{tail}"

    def _build_topbar(self):
        bar = tk.Frame(self.main, bg=theme.BG, height=74)
        bar.pack(fill="x", padx=20, pady=(14, 4))
        bar.pack_propagate(False)

        left = tk.Frame(bar, bg=theme.BG)
        left.pack(side="left", fill="y")
        self.place_btn = tk.Frame(left, bg=theme.BG, cursor="hand2")
        self.place_btn.pack(side="left", anchor="w", pady=(6, 0))
        self.place_icon = tk.Canvas(self.place_btn, width=22, height=22, bg=theme.BG,
                                    highlightthickness=0, bd=0)
        self.place_icon.pack(side="left")
        draw_icon(self.place_icon, "pin", 11, 11, 15, theme.ACCENT, 1.8)
        self.place_label = tk.Label(self.place_btn, text=i18n.t("app.no_location"),
                                    font=theme.font(14, "bold"), fg=theme.TEXT, bg=theme.BG)
        self.place_label.pack(side="left", padx=(4, 0))
        self.place_count = tk.Label(self.place_btn, text="", font=theme.font(8, "bold"),
                                    fg=theme.MUTED, bg=theme.BG)
        self.place_count.pack(side="left", padx=(8, 0))
        for widget in (self.place_btn, self.place_label, self.place_count, self.place_icon):
            widget.bind("<Button-1>", self._show_place_menu)

        self.sub_label = tk.Label(left, text=i18n.t("app.setup_hint"),
                                  font=theme.font(9), fg=theme.MUTED, bg=theme.BG)
        self.sub_label.pack(side="bottom", anchor="w", pady=(0, 6))

        right = tk.Frame(bar, bg=theme.BG)
        right.pack(side="right", fill="y", pady=(6, 0))
        self.status_chip = Chip(right, i18n.t("app.ready"), theme.MUTED, bg=theme.BG)
        self.status_chip.pack(side="left", padx=(0, 12))
        self.ring = RefreshRing(right, bg=theme.BG)
        self.ring.pack(side="left", padx=(0, 6))
        self.refresh_btn = IconButton(right, "refresh", self.request_refresh, bg=theme.BG,
                                      color=theme.TEXT_SOFT)
        self.refresh_btn.pack(side="left", padx=2)
        self.spinner = Spinner(right, size=26, bg=theme.BG)
        self.sound_btn = IconButton(right,
                                    "sound" if self.settings.get("sound_enabled", True) else "mute",
                                    self.toggle_sound, bg=theme.BG, color=theme.TEXT_SOFT)
        self.sound_btn.pack(side="left", padx=2)
        self.mini_btn = IconButton(right, "gauge", self.toggle_mini, bg=theme.BG,
                                   color=theme.TEXT_SOFT)
        self.mini_btn.pack(side="left", padx=2)
        self.settings_btn = IconButton(right, "settings", lambda: self.go_to("settings"),
                                       bg=theme.BG, color=theme.TEXT_SOFT)
        self.settings_btn.pack(side="left", padx=(2, 0))

    # ------------------------------------------------------------------ places
    def _show_place_menu(self, event=None):
        menu = tk.Menu(self, tearoff=0, bg=theme.CARD, fg=theme.TEXT,
                       activebackground=theme.ACCENT, activeforeground=theme.ON_ACCENT,
                       relief="flat", bd=0)
        active = self.settings.place_key(self.settings.place)
        places = self.settings.watch_places()
        for place in places:
            key = self.settings.place_key(place)
            mark = "  ✓" if key == active else ""
            menu.add_command(label=f"{short_place(place)}{mark}",
                             command=lambda k=key: self.switch_place(k))
        menu.add_separator()
        menu.add_command(label=i18n.t("place.add"),
                         command=lambda: (self.show_main(), self.go_to("settings")))
        menu.add_command(label=i18n.t("app.mini"), command=self.toggle_mini)
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def switch_place(self, key: str):
        if self.settings.place_key(self.settings.place) == key:
            return
        travel = self.settings.get("travel", {}) or {}
        if travel.get("place_key") and travel.get("place_key") != key:
            self.settings.set("travel", {"place_key": "", "name": "", "until": "",
                                         "previous": ""})
        if not self.settings.select_place(key):
            return
        self.settings.save()
        self._clear_pending_toasts()
        self.weather = None
        self.alerts = []
        self.place_data = {}
        self._previous_alerts = []
        self._alert_records = {}
        self._ack_reminders.clear()
        self.official_coverage = None
        self.confidence = None
        self.climate = None
        self.climate_key = ""
        self.space = None
        self.station_data = None
        self.status = "idle"
        self.last_update = 0
        self.next_refresh_at = time.time() + 0.5
        self._update_clock()
        self._broadcast()
        self.request_refresh()

    # ------------------------------------------------------------------ pages
    def go_to(self, key, animate=True):
        if key not in NAV_KEYS:
            return
        if key == self.current_page:
            return
        self.sidebar.set_active(key)
        old = self.pages.get(self.current_page)
        if old:
            try:
                old.on_hide()
            except Exception:
                pass
            old.place_forget()
        page = self.pages.get(key)
        if page is None:
            page = self._make_page(key)
            if page is None:
                return
            self.pages[key] = page
        page.place(x=28 if animate else 0, y=0, relwidth=1, relheight=1)
        self.current_page = key
        try:
            page.on_show()
        except Exception:
            pass
        if animate and not theme.reduce_motion():
            anim = Anim(page)
            anim.tween(240, lambda t: page.place_configure(x=int(28 * (1 - t))))

    def _make_page(self, key):
        from .ui.alerts_view import AlertsPage
        from .ui.changelog_view import ChangelogPage
        from .ui.dashboard import DashboardPage
        from .ui.forecast_view import ForecastPage
        from .ui.health_view import HealthPage
        from .ui.outdoors_view import OutdoorsPage
        from .ui.places_view import PlacesPage
        from .ui.plans_view import PlansPage
        from .ui.radar_view import RadarPage
        from .ui.settings_view import SettingsPage

        maker = {
            "dashboard": DashboardPage,
            "radar": RadarPage,
            "forecast": ForecastPage,
            "outdoors": OutdoorsPage,
            "health": HealthPage,
            "alerts": AlertsPage,
            "places": PlacesPage,
            "plans": PlansPage,
            "settings": SettingsPage,
            "changelog": ChangelogPage,
        }[key]
        try:
            return maker(self.host, self)
        except Exception as exc:  # pragma: no cover - defensive
            self.error_text = f"Page error: {exc}"
            return None

    def show_welcome(self):
        from .ui.welcome import WelcomeView
        self.welcome = WelcomeView(self, self)
        self.welcome.place(x=0, y=0, relwidth=1, relheight=1)

    def finish_setup(self):
        self.settings.set("setup_complete", True)
        self.settings.save()
        if getattr(self, "welcome", None) is not None:
            try:
                self.welcome.destroy()
            except Exception:
                pass
            self.welcome = None
        self.rebuild_shell()
        self.request_refresh()

    def rebuild_shell(self, page: str | None = None):
        """Rebuild every widget, for example after a theme or language change."""
        target = page or self.current_page or "dashboard"
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
            self.tray = None
        for widget in (self.shell, getattr(self, "welcome", None)):
            if widget is not None:
                try:
                    widget.destroy()
                except Exception:
                    pass
        self.shell = None
        self.welcome = None
        self.overlay = None
        self.pages.clear()
        self.current_page = None
        self.configure(bg=theme.BG)
        self.build_shell()
        self.go_to(target, animate=False)
        self._update_status_ui()
        self._update_clock()
        self._broadcast()
        if self.mini is not None:
            try:
                self.mini.destroy()
            except Exception:
                pass
            self.mini = None
            self.toggle_mini()

    def apply_theme(self, name: str, custom: dict | None = None):
        self.settings.set("theme", name)
        if custom is not None:
            self.settings.set("theme_custom", custom)
        self.settings.save()
        theme.apply(name, self.settings.get("theme_custom", {}) or {})
        self.rebuild_shell(self.current_page or "settings")

    def set_language(self, code: str):
        self.settings.set("language", code)
        self.settings.save()
        i18n.set_language(code)
        self.rebuild_shell(self.current_page or "settings")

    def set_text_scale(self, value: float):
        self.settings.set("text_scale", float(value))
        self.settings.save()
        theme.set_font_scale(value)
        self.rebuild_shell(self.current_page or "settings")

    def set_reduce_motion(self, value: bool):
        theme.set_reduce_motion(bool(value))
        self.rebuild_shell(self.current_page or "settings")

    # ------------------------------------------------------------------ data
    @property
    def place(self) -> dict:
        return self.settings.place

    def request_refresh(self, manual=True):
        if self.busy or self.paused:
            return
        if not self.settings.has_place:
            self.go_to("settings")
            return
        self.busy = True
        self.status = "loading"
        self._update_status_ui()
        places = self.settings.watch_places()
        self.seq += 1
        seq = self.seq
        threading.Thread(target=self._fetch_job, args=(seq, places), daemon=True).start()

    def _fetch_job(self, seq, places):
        active_key = self.settings.place_key(self.settings.place)
        results = api.parallel_map(
            lambda place: self._fetch_place(place, active_key), places, workers=4)
        station_data = None
        cfg = self.settings.get("station", {}) or {}
        if cfg.get("enabled") and str(cfg.get("source") or "").strip():
            try:
                station_data = station.fetch_station(str(cfg.get("source")).strip(), timeout=6.0)
            except Exception as exc:
                station_data = {"ok": False, "error": str(exc)}
        payload = {"active": None, "others": {}, "error": "", "station": station_data}
        for place, result in zip(places, results):
            key = self.settings.place_key(place)
            if result is None:
                item, error = self._blank_item(), i18n.t("dash.err_place")
            else:
                _key, item, error = result
            if key == active_key:
                payload["active"] = item
                payload["error"] = error
            else:
                payload["others"][key] = item
        if payload["active"] is None:
            payload["active"] = self._blank_item()
        self.queue.put(("data", seq, payload))

    @staticmethod
    def _blank_item() -> dict:
        return {"weather": None, "nws": [], "gdacs": [], "spc": None,
                "eccc": [], "regional": [], "coverage": None,
                "air": None, "marine": None, "confidence": None,
                "lightning": None, "space": None, "river": None, "tides": None,
                "cyclones": None, "smoke": None, "solar": None,
                "failed_feeds": []}

    @staticmethod
    def _fetch_alert_feed(name: str, *args):
        """Call an official alert fetch and let it raise when the feed is down."""
        fn = getattr(api, name)
        try:
            return fn(*args, raise_errors=True)
        except TypeError as exc:
            if "raise_errors" not in str(exc):
                raise
            return fn(*args)

    def _read_alert_state(self) -> dict:
        try:
            data = json.loads(config.ALERT_STATE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_alert_state(self, alerts: list) -> None:
        rows = [alert_tracking.alert_row(alert) for alert in alerts]
        records = getattr(self, "_alert_records", None)
        if not isinstance(records, dict):
            records = {}
        if len(records) > 100:
            records = dict(list(records.items())[-100:])
        payload = {"last_check": int(time.time()),
                   "place_key": self.settings.place_key(self.settings.place),
                   "alerts": rows, "records": records}
        try:
            tmp = config.ALERT_STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, config.ALERT_STATE)
        except OSError:
            pass

    def _fetch_place(self, place, active_key):
        item = self._blank_item()
        error = ""
        try:
            item["weather"] = api.fetch_weather(place["lat"], place["lon"])
        except Exception as exc:
            error = str(exc)
            diagnostics.log("weather_error", error=error)
        failed_feeds = []
        try:
            item["nws"] = self._fetch_alert_feed("fetch_nws_alerts", place["lat"], place["lon"])
        except Exception:
            item["nws"] = []
            failed_feeds.append("National Weather Service")
        try:
            item["gdacs"] = self._fetch_alert_feed("fetch_gdacs_alerts", place["lat"],
                                                    place["lon"], 600)
        except Exception:
            item["gdacs"] = []
            failed_feeds.append("GDACS (worldwide)")
        try:
            item["spc"] = api.fetch_spc(place["lat"], place["lon"])
        except Exception:
            item["spc"] = None
        try:
            item["eccc"] = self._fetch_alert_feed("fetch_eccc_alerts", place["lat"], place["lon"])
        except Exception:
            item["eccc"] = []
            failed_feeds.append("Environment Canada")
        item["failed_feeds"] = failed_feeds
        try:
            item["regional"] = official.fetch_for_place(place)
            item["coverage"] = official.coverage(place)
        except Exception as exc:
            item["regional"] = []
            item["coverage"] = official.coverage(place)
            diagnostics.log("official_error", error=str(exc))
        if self.settings.place_key(place) == active_key:
            try:
                air = api.fetch_air(place["lat"], place["lon"])
            except Exception:
                air = None
            if isinstance(air, dict) and not air.get("unavailable"):
                try:
                    self.air_cache.write({"key": active_key, "air": air, "saved": time.time()})
                except Exception:
                    pass
            else:
                cached = self.air_cache.read() or {}
                try:
                    age = time.time() - float(cached.get("saved") or 0)
                except (TypeError, ValueError):
                    age = 999999
                if (isinstance(cached, dict) and cached.get("key") == active_key
                        and isinstance(cached.get("air"), dict) and age <= 24 * 3600):
                    air = dict(cached["air"])
                    air["stale"] = True
                    air["stale_seconds"] = int(max(0, age))
                    air["saved_at"] = cached.get("saved")
                elif isinstance(air, dict):
                    air = dict(air)
                    air["unavailable"] = True
                else:
                    air = None
            item["air"] = air
            try:
                item["marine"] = api.fetch_marine(place["lat"], place["lon"])
            except Exception:
                item["marine"] = None
            try:
                item["confidence"] = api.fetch_confidence(place["lat"], place["lon"])
            except Exception:
                item["confidence"] = None
            try:
                item["space"] = space.fetch_space(place["lat"], place["lon"])
            except Exception:
                item["space"] = None
        lat, lon = float(place["lat"]), float(place["lon"])
        river_cfg = self.settings.get("river", {}) or {}
        try:
            item["river"] = river.fetch_river(
                lat, lon, radius_km=float(river_cfg.get("radius_km", 80) or 80))
        except Exception:
            item["river"] = None
        coast_cfg = self.settings.get("coast", {}) or {}
        try:
            item["tides"] = tides.fetch_tides(
                lat, lon, threshold_m=float(coast_cfg.get("threshold_m", 0.3) or 0.3))
        except Exception:
            item["tides"] = None
        try:
            item["cyclones"] = cyclones.fetch_cyclones(lat, lon)
        except Exception:
            item["cyclones"] = None
        if self.settings.place_key(place) == active_key:
            try:
                item["smoke"] = smoke.fetch_smoke(lat, lon, air=item.get("air"),
                                                  weather=item.get("weather"))
            except Exception:
                item["smoke"] = None
            solar_cfg = self.settings.get("solar", {}) or {}
            if solar_cfg.get("enabled", True):
                try:
                    item["solar"] = solar.fetch_solar(
                        lat, lon, tilt=float(solar_cfg.get("tilt", 30) or 30),
                        azimuth=float(solar_cfg.get("azimuth", 180) or 180),
                        kwp=float(solar_cfg.get("kwp", 1.0) or 1.0),
                        performance=float(solar_cfg.get("performance", 0.85) or 0.85))
                except Exception:
                    item["solar"] = None
        try:
            item["lightning"] = lightning.fetch_lightning(place["lat"], place["lon"])
        except Exception:
            item["lightning"] = None
        return self.settings.place_key(place), item, error

    def _poll(self):
        try:
            while True:
                try:
                    kind, seq, payload = self.queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    if kind == "data" and seq == self.seq:
                        self._apply_data(payload)
                    elif kind == "radar":
                        page = self.pages.get("radar")
                        if page is not None and page.winfo_exists():
                            page.on_radar_index(payload)
                    elif kind == "radar_frame":
                        page = self.pages.get("radar")
                        if page is not None and page.winfo_exists():
                            page.on_radar_frame(*payload)
                    elif kind == "radar_base":
                        page = self.pages.get("radar")
                        if page is not None and page.winfo_exists():
                            page.on_radar_base(*payload)
                    elif kind == "update":
                        self._on_update_result(payload)
                    elif kind == "climate":
                        self._on_climate(payload)
                    elif kind == "delivery":
                        self._on_delivery_result(payload)
                    elif kind == "observed":
                        self._on_observed(payload)
                    elif kind == "call" and callable(payload):
                        payload()
                except Exception:
                    continue
        finally:
            try:
                if self.winfo_exists():
                    self.after(90, self._poll)
            except Exception:
                pass

    def _on_observed(self, payload):
        """Apply the station lookup result on the UI thread."""
        payload = payload or {}
        if payload.get("ok") and payload.get("key") and payload.get("today"):
            done_map = dict(self.settings.get("diary_observed", {}) or {})
            done_map[payload["key"]] = {"day": payload["today"], "saved": int(time.time())}
            self.settings.set("diary_observed", done_map)
            self.settings.save()
        if payload.get("changed"):
            page = self.pages.get("alerts")
            if page is not None and page.winfo_exists() and hasattr(page, "refresh_data"):
                page.refresh_data()

    def _apply_data(self, payload):
        self.busy = False
        active = payload.get("active") or {}
        weather = active.get("weather")
        offline = False
        if weather is None:
            cached = self.cache.read()
            if self._cache_ok(cached):
                weather = cached["weather"]
                offline = True
                self.error_text = payload.get("error") or i18n.t("dash.err_connection")
            else:
                self.status = "error"
                self.error_text = payload.get("error") or i18n.t("dash.err_weather")
                diagnostics.log("refresh_failed", error=self.error_text)
                if not self._away_since and self.last_check_at:
                    self._away_since = self.last_check_at
                self.next_refresh_at = time.time() + 60
                self._update_status_ui()
                self._broadcast()
                self._update_clock()
                return
        else:
            self.cache.write({"weather": weather, "saved": time.time(),
                              "place": self.settings.place_key(self.settings.place)})
            self.last_update = time.time()
            self.error_text = ""
        self.weather = weather
        self.confidence = active.get("confidence")
        if not offline or active.get("space") is not None:
            self.space = active.get("space")
        self.station_data = payload.get("station")
        if not offline:
            self.last_update = time.time()
        self.status = "offline" if offline else "live"
        feed_data = any(active.get(k) for k in (
            "nws", "gdacs", "spc", "eccc", "regional", "air", "marine", "confidence"))
        if offline and not feed_data:
            # Cached weather only: keep the previous alert snapshot and the
            # away marker so a later online check can still report missed and
            # delayed alerts.
            self.next_refresh_at = time.time() + 60
            self._update_status_ui()
            self._broadcast()
            return

        now = time.time()
        active_key = self.settings.place_key(self.settings.place)
        away = self._away_since if self._away_since and now - self._away_since > 120 else 0.0
        gap_seconds = int(now - away) if away else 0
        items = {active_key: active}
        items.update(payload.get("others") or {})
        places = self.settings.watch_places()
        alerts = []
        self.place_data = {}
        self.official_coverage = active.get("coverage") or official.coverage(self.settings.place)
        offsets = dict(self.settings.get("place_utc_offsets", {}) or {})
        snapshots = dict(self.settings.get("forecast_snapshots", {}) or {})
        stored_changes = dict(self.settings.get("forecast_changes", {}) or {})
        places_by_key = {}
        today_cache = {}
        failed_sources: set[str] = set()
        for place in places:
            key = self.settings.place_key(place)
            places_by_key[key] = place
            item = items.get(key) or {}
            failed_sources.update(str(src) for src in (item.get("failed_feeds") or []) if src)
            place_weather = weather if key == active_key else item.get("weather")
            if isinstance(place_weather, dict) and place_weather.get("utc_offset") is not None:
                try:
                    offsets[key] = {"offset": int(place_weather["utc_offset"]), "saved": int(now)}
                except (TypeError, ValueError):
                    pass
            is_active = key == active_key
            self.place_data[key] = {
                "weather": place_weather,
                "air": item.get("air"),
                "marine": item.get("marine"),
                "nws": item.get("nws") or [],
                "gdacs": item.get("gdacs") or [],
                "regional": item.get("regional") or [],
                "coverage": item.get("coverage") or official.coverage(place),
                "lightning": item.get("lightning"),
                "space": item.get("space"),
                "river": item.get("river"),
                "tides": item.get("tides"),
                "cyclones": item.get("cyclones"),
                "smoke": item.get("smoke"),
                "solar": item.get("solar"),
                "station": self.station_data if is_active else None,
            }
            extra_alerts = []
            if isinstance(place_weather, dict):
                try:
                    today = today_cache.get(key) or self._place_today(key)
                    today_cache[key] = today
                    current_snap = forecast_snapshot(place_weather)
                    if current_snap:
                        previous_snap = snapshots.get(key)
                        if not isinstance(previous_snap, dict):
                            previous_snap = {}
                        # Keep the first forecast seen for each day as the baseline.
                        baseline = {str(day_key): dict(values)
                                    for day_key, values in previous_snap.items()
                                    if str(day_key) >= today and isinstance(values, dict)}
                        for day_key, values in current_snap.items():
                            day_text = str(day_key)
                            if day_text >= today and day_text not in baseline:
                                baseline[day_text] = dict(values)
                        fresh_changes = diff_forecast(baseline, current_snap)
                        merged = merge_forecast_changes(stored_changes.get(key),
                                                        fresh_changes, today)
                        if merged:
                            stored_changes[key] = merged
                        else:
                            stored_changes.pop(key, None)
                        snapshots[key] = baseline
                        extra_alerts.extend(forecast_change_alerts(place, stored_changes.get(key)))
                except Exception:
                    pass
            try:
                found = build_alerts(
                    place_weather, place, item.get("nws"), item.get("gdacs"),
                    item.get("spc"), item.get("eccc"), item.get("air"),
                    settings=self.settings, regional=item.get("regional"),
                    lightning=item.get("lightning"), space=item.get("space"),
                    station=self.station_data if is_active else None,
                    extra_alerts=extra_alerts, river=item.get("river"),
                    tides=item.get("tides"), cyclones=item.get("cyclones"),
                    smoke=item.get("smoke"), solar=item.get("solar"))
            except Exception:
                found = []
            for alert in found:
                alert.place = place.get("name") or ""
                alert.id = f"{alert.id}|{key}"
                alert.extra["place_key"] = key
                if away and not self.settings.was_seen(alert.signature()):
                    alert.extra["delayed"] = True
                    alert.extra["delay_seconds"] = gap_seconds
            alerts.extend(found)
        self.settings.set("forecast_snapshots", snapshots)
        self.settings.set("forecast_changes", stored_changes)
        # Event weather watch: events in the next 48 hours with a watch or poor forecast.
        try:
            risky = events.upcoming_risky_events(events.load_events(), self.place_data,
                                                 settings=self.settings, within_hours=48)
            for row, alert in zip(risky, event_alerts(risky, places_by_key)):
                place_key = str(row.get("place_key") or "")
                place = places_by_key.get(place_key) or {}
                alert.place = row.get("place_name") or place.get("name") or ""
                alert.extra["place_key"] = place_key
                alerts.append(alert)
        except Exception:
            pass
        alerts.sort(key=lambda a: (-a.rank, (a.place or ""), a.title.lower()))
        previous_rows = [dict(row) for row in (self._previous_alerts or [])
                         if isinstance(row, dict)]
        update_events = []
        ended_records = []
        try:
            update_events = alert_tracking.diff_previous(
                previous_rows, alerts, last_check=self.last_check_at, now=now,
                ignore_sources=failed_sources)
            renames = {
                str(event.get("sig")): str(event.get("renamed_from"))
                for event in update_events
                if event.get("kind") == "updated" and event.get("renamed_from")
            }
            previous_sigs = {str(row.get("id")) for row in previous_rows if row.get("id")}
            weather_by_place = {k: (data or {}).get("weather")
                                for k, data in self.place_data.items()}
            station_by_place = {active_key: self.station_data}
            self._alert_records, ended_records = alert_tracking.update_records(
                getattr(self, "_alert_records", None), alerts, weather=self.weather,
                station=self.station_data, now=now, previous_sigs=previous_sigs,
                skip_ended=bool(away), ignore_sources=failed_sources, renames=renames,
                weather_by_place=weather_by_place, station_by_place=station_by_place)
        except Exception:
            if not isinstance(getattr(self, "_alert_records", None), dict):
                self._alert_records = {}
        new_sigs = {alert.signature() for alert in alerts}
        if away and gap_seconds <= 7 * 86400:
            missed_rows = []
            for prev in previous_rows:
                pid = str(prev.get("id") or "")
                if not pid or pid in new_sigs:
                    continue
                if str(prev.get("source") or "") in failed_sources:
                    continue
                missed_rows.append({
                    "t": int(now), "id": pid, "title": prev.get("title") or "Alert",
                    "severity": prev.get("severity") or "moderate",
                    "source": prev.get("source") or "", "place": prev.get("place") or "",
                    "category": prev.get("category") or "other",
                    "missed": True, "away_seconds": gap_seconds,
                })
            if missed_rows:
                append_history(missed_rows)
        self.alerts = alerts
        self.settings.set("place_utc_offsets", offsets)
        self.settings.save()
        self._previous_alerts = [alert_tracking.alert_row(alert) for alert in alerts]
        self.last_check_at = now
        self._write_alert_state(alerts)
        try:
            here = self.settings.place.get("name") or ""
            mine = [a for a in alerts if not a.place or a.place == here]
            diary.record_day(weather, self.settings.place, mine)
        except Exception:
            pass
        try:
            self._start_observed_lookup()
        except Exception:
            pass
        diagnostics.log("refresh_ok", status=self.status, places=len(places), alerts=len(alerts),
                        feeds=",".join((self.official_coverage or {}).get("feed_ids") or []))
        self.next_refresh_at = now + self.settings.refresh_seconds()
        self._update_status_ui()
        self._broadcast()
        self._handle_notifications()
        self._handle_tracking_notices(update_events, ended_records, away=bool(away))
        self._trigger_automation(alerts)
        if self._force_refresh:
            # The PC woke while an old request was still in flight. Check once
            # more with fresh data before clearing the away marker.
            self._force_refresh = False
            self.next_refresh_at = time.time() + 0.1
        else:
            self._away_since = 0.0

    # ------------------------------------------------------------------ phone view / automation
    def _phone_snapshot(self) -> dict:
        """Read-only snapshot for the local phone view."""
        place = self.settings.place
        cur = (self.weather or {}).get("current") or {}
        unit = self.settings.temp_unit()
        wind_unit = self.settings.wind_unit()
        updated = time.strftime("%H:%M", time.localtime(self.last_update)) if self.last_update else ""
        current = {
            "temp": fmt_temp(cur.get("temp"), unit, with_unit=True),
            "feels": fmt_temp(cur.get("feels"), unit, with_unit=True),
            "condition": theme.condition_label(cur.get("code") or 0) if cur else "",
            "humidity": cur.get("humidity"),
            "wind": (fmt_speed(cur.get("wind"), wind_unit) + " " + speed_unit_label(wind_unit)
                     if cur.get("wind") is not None else ""),
            "gust": (fmt_speed(cur.get("gust"), wind_unit) + " " + speed_unit_label(wind_unit)
                     if cur.get("gust") is not None else ""),
            "updated": updated,
            "snow": snow.brief_text(self.weather),
        }
        rows = []
        for a in self.alerts:
            view = alert_text.localized(a)
            rows.append({"title": view.title, "severity": a.severity, "source": view.source,
                         "headline": view.headline, "place": a.place or "",
                         "category": a.category})
        places = []
        active_key = self.settings.place_key(place)
        for item_place in self.settings.watch_places():
            key = self.settings.place_key(item_place)
            data = (self.place_data or {}).get(key) or {}
            pweather = data.get("weather") or (self.weather if key == active_key else None) or {}
            pcur = pweather.get("current") or {}
            count = sum(1 for a in self.alerts if a.extra.get("place_key") == key)
            places.append({
                "name": item_place.get("name") or "Place",
                "temp": fmt_temp(pcur.get("temp"), unit, with_unit=True),
                "condition": theme.condition_label(pcur.get("code") or 0) if pcur else "",
                "alerts": count, "active": key == active_key,
            })
        space_data = self.space or {}
        return {"title": config.APP_NAME, "place": place.get("name") or "",
                "current": current, "alerts": rows, "places": places,
                "updated": int(self.last_update or 0),
                "kp": space_data.get("kp"), "aurora_pct": space_data.get("aurora_pct")}

    def _sync_phone_view(self):
        """Start, stop or restart the read-only phone server from current settings."""
        cfg = self.settings.get("phone_view", {}) or {}
        enabled = bool(cfg.get("enabled"))
        try:
            port = int(cfg.get("port") or 8765)
        except (TypeError, ValueError):
            port = 8765
        sig = (enabled, port)
        server = getattr(self, "phone_server", None)
        running = False
        try:
            running = bool(server is not None and server.is_running())
        except Exception:
            running = False
        if getattr(self, "_phone_sig", None) == sig and (not enabled or running):
            return
        if server is not None:
            try:
                server.stop()
            except Exception:
                pass
        self.phone_server = None
        self._phone_sig = sig
        if not enabled:
            return
        try:
            srv = phoneview.PhoneViewServer(self._phone_snapshot, port=port)
            srv.start()
            self.phone_server = srv
        except Exception as exc:
            diagnostics.log("phone_view_error", error=str(exc))

    def _trigger_automation(self, alerts):
        """Send new alerts to a local webhook once per alert signature."""
        cfg = self.settings.get("automation", {}) or {}
        url = str(cfg.get("url") or "").strip()
        if not cfg.get("enabled") or not url:
            return
        active_key = self.settings.place_key(self.settings.place)
        rows = [(alert, dict(self.settings.place if alert.extra.get("place_key") == active_key
                             else next((p for p in self.settings.places
                                        if self.settings.place_key(p) == alert.extra.get("place_key")), {})))
                for alert in (alerts or [])]
        if not rows:
            return
        history = set(str(item) for item in (getattr(self, "_automation_sent", set()) or set()))
        for item in (self.settings.get("automation_sent", []) or []):
            if isinstance(item, str):
                history.add(item)
        prefix = url + "|"
        active_keys = {prefix + alert.signature() for alert, _place in rows
                       if alert.signature()}
        history = {key for key in history if not key.startswith(prefix) or key in active_keys}
        self._automation_sent = history
        pending = []
        for alert, place in rows:
            signature = alert.signature()
            dedupe_key = prefix + signature if signature else ""
            if dedupe_key and dedupe_key in history:
                continue
            pending.append((alert, place, dedupe_key))
        try:
            self.settings.set("automation_sent", sorted(history))
        except Exception:
            pass
        if not pending:
            return

        def work():
            for alert, place, dedupe_key in pending:
                try:
                    ok, detail = automation.trigger_for_alert(
                        self.settings, alert, place or None)
                    if ok and dedupe_key:
                        self._automation_sent.add(dedupe_key)
                        try:
                            self.settings.set("automation_sent",
                                              sorted(self._automation_sent))
                            self.settings.save()
                        except Exception:
                            pass
                    elif not ok and detail not in ("off", "below minimum severity"):
                        diagnostics.log("automation_skipped", detail=detail)
                except Exception as exc:
                    diagnostics.log("automation_error", error=str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _start_observed_lookup(self):
        """Ask Meteostat for station values once a day per place, off the UI thread."""
        if not self.settings.has_place or getattr(self, "demo", False):
            return
        place = dict(self.settings.place)
        key = self.settings.place_key(place)
        today = self._place_today(key)
        done = self.settings.get("diary_observed", {}) or {}
        if (done.get(key) or {}).get("day") == today:
            return
        if getattr(self, "_observed_busy", None) == key:
            return
        self._observed_busy = key

        def work():
            try:
                base = date.fromisoformat(today)
                rows = []
                any_ok = False
                for back in (1, 2, 3):
                    day = (base - timedelta(days=back)).isoformat()
                    status: dict = {}
                    try:
                        row = stations.fetch_observed_day(float(place["lat"]), float(place["lon"]),
                                                          day, status=status)
                    except Exception:
                        row = None
                    if status.get("ok"):
                        any_ok = True
                    if row:
                        rows.append(row)
                changed = diary.apply_observed(place, rows) if rows else 0
                diagnostics.log("diary_station", changed=changed, fetched=len(rows),
                                reachable=any_ok)
                # Mark the day done on the UI thread, and only when a station
                # file could be read. A network error must retry, not skip.
                if any_ok:
                    self.queue.put(("observed", 0, {"key": key, "today": today,
                                                    "changed": changed, "ok": True}))
            except Exception as exc:
                diagnostics.log("diary_station_error", error=str(exc))
            finally:
                if getattr(self, "_observed_busy", None) == key:
                    self._observed_busy = None

        threading.Thread(target=work, daemon=True).start()

    def _cache_ok(self, cached) -> bool:
        """Only reuse a cache that belongs to the same place."""
        if not isinstance(cached, dict) or not cached.get("weather"):
            return False
        if not self.settings.has_place:
            return False
        return cached.get("place") == self.settings.place_key(self.settings.place)

    def post_ui(self, callback):
        """Queue a callback for the Tk main thread. Safe to call from a worker."""
        if getattr(self, "_closing", False):
            return
        try:
            self.queue.put(("call", 0, callback))
        except Exception:
            pass

    def _broadcast(self):
        if self.shell is None:
            return
        for page in self.pages.values():
            try:
                if hasattr(page, "refresh_data") and page.winfo_exists():
                    page.refresh_data()
            except Exception:
                pass
        try:
            self.sidebar.set_badge("alerts", len(self.alerts))
        except Exception:
            pass
        try:
            if self.mini is not None and self.mini.winfo_exists():
                self.mini.refresh()
            if self.tray is not None:
                self.tray.set_tooltip(self._tray_tip())
        except Exception:
            pass

    def load_climate(self, force: bool = False):
        """Fetch the ten-year comparison once, without blocking the weather."""
        if not self.settings.has_place or self.climate_busy:
            return
        key = self.settings.place_key(self.settings.place)
        if not force and self.climate_key == key:
            return
        self.climate_busy = True
        lat, lon = self.settings.place["lat"], self.settings.place["lon"]

        def work():
            result = None
            try:
                result = api.fetch_climate(float(lat), float(lon))
            except Exception:
                result = None
            self.queue.put(("climate", 0, (key, result)))

        threading.Thread(target=work, daemon=True).start()

    def _on_climate(self, payload):
        self.climate_busy = False
        key, result = payload
        if key != self.settings.place_key(self.settings.place):
            return
        self.climate = result
        self.climate_key = key
        page = self.pages.get("forecast")
        if page is not None:
            try:
                page.refresh_data()
            except Exception:
                pass

    def _place_today(self, key: str = "") -> str:
        """Today at the place, from its time zone or a cached UTC offset."""
        key = key or self.settings.place_key(self.settings.place)
        place = next((p for p in self.settings.places
                      if self.settings.place_key(p) == key), None)
        tz_name = str((place or {}).get("timezone") or "").strip()
        if tz_name and tz_name.lower() != "auto":
            try:
                from zoneinfo import ZoneInfo
                return datetime.now(ZoneInfo(tz_name)).date().isoformat()
            except Exception:
                pass
        data = (self.place_data or {}).get(key) or {}
        weather = data.get("weather")
        if not weather and key == self.settings.place_key(self.settings.place):
            weather = self.weather
        offset = None
        if isinstance(weather, dict) and weather.get("utc_offset") is not None:
            try:
                offset = int(weather.get("utc_offset") or 0)
            except (TypeError, ValueError):
                offset = None
        if offset is None:
            cached = (self.settings.get("place_utc_offsets", {}) or {}).get(key) or {}
            try:
                if cached.get("offset") is not None and time.time() - float(cached.get("saved") or 0) < 180 * 86400:
                    offset = int(cached["offset"])
            except (TypeError, ValueError):
                offset = None
        if offset is None:
            return datetime.now().date().isoformat()
        return (datetime.now(timezone.utc) + timedelta(seconds=offset)).date().isoformat()

    def start_travel(self, key: str, days: int = 7):
        place = next((p for p in self.settings.places
                      if self.settings.place_key(p) == key), None)
        if place is None:
            return
        current = self.settings.get("travel", {}) or {}
        previous = current.get("previous") or self.settings.place_key(self.settings.place)
        start = date.fromisoformat(self._place_today(key))
        until = (start + timedelta(days=max(1, int(days)) - 1)).isoformat()
        self.settings.set("travel", {
            "place_key": key, "name": place.get("name") or "",
            "until": until, "previous": previous,
        })
        self.settings.save()
        self.switch_place(key)

    def end_travel(self, auto: bool = False):
        travel = self.settings.get("travel", {}) or {}
        previous = travel.get("previous") or ""
        name = travel.get("name") or ""
        self.settings.set("travel", {"place_key": "", "name": "", "until": "",
                                     "previous": ""})
        self.settings.save()
        if previous and previous != self.settings.place_key(self.settings.place):
            self.switch_place(previous)
        else:
            self._broadcast()
        if auto:
            try:
                place_name = str(self.settings.place.get("name") or "").strip()
                parts = []
                if place_name:
                    parts.append(i18n.t("travel.ended_back", place=place_name))
                if name:
                    parts.append(i18n.t("travel.ended_trip", name=name))
                if parts:
                    toasts.show_toast(i18n.t("travel.ended_title"), " ".join(parts))
            except Exception:
                pass

    def _check_travel(self):
        travel = self.settings.get("travel", {}) or {}
        until = str(travel.get("until") or "")
        if until and self._place_today() > until:
            self.end_travel(auto=True)

    # ------------------------------------------------------------------ notifications
    @staticmethod
    def _advice_line(alert) -> str:
        text = (getattr(alert, "instruction", "") or "").strip()
        if not text:
            return ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines:
            low = line.lower().rstrip(":")
            if low in ("handlungsempfehlungen", "what to do", "instructions", "instruction"):
                continue
            if line.endswith(":"):
                continue
            return truncate(line, 140)
        return truncate(lines[-1], 140) if lines else ""

    def _toast_payload(self, alerts, delayed=False):
        alerts = [alert_text.localized(alert) for alert in alerts]
        top = alerts[0]
        if len(alerts) == 1:
            title = (f"{top.title} — {theme.SEVERITY_LABEL.get(top.severity, '')}"
                     + (f" · {top.place}" if top.place else ""))
            body = top.headline or top.description or "Open the app for details."
            advice = self._advice_line(top)
            if advice:
                body = f"{body} · {i18n.t('alerts.what_to_do')}: {advice}"
        else:
            places = {a.place for a in alerts if a.place}
            suffix = f" · {next(iter(places))}" if len(places) == 1 else ""
            title = i18n.t("alerts.grouped_title", count=len(alerts)) + suffix
            lines = []
            for alert in alerts[:3]:
                line = f"• {alert.title} · {theme.SEVERITY_LABEL.get(alert.severity, '')}"
                if alert.place and len(places) > 1:
                    line += f" · {alert.place}"
                lines.append(line)
            body = "\n".join(lines)
            advice = self._advice_line(top)
            if advice:
                body += f"\n{i18n.t('alerts.what_to_do')}: {advice}"
        if delayed:
            title = i18n.t("alerts.delayed_prefix", title=title)
        return title[:190], body[:360], top.severity

    # ------------------------------------------------------------------ acknowledgements
    def is_acknowledged(self, alert) -> bool:
        try:
            return bool(alert is not None and self.settings.was_acknowledged(alert.signature()))
        except Exception:
            return False

    def acknowledge_alert(self, alert_or_sig) -> bool:
        """Acknowledge one alert or an ``ack:`` command from a toast button."""
        import urllib.parse as _urlparse
        if isinstance(alert_or_sig, str):
            raw = alert_or_sig[4:] if alert_or_sig.startswith("ack:") else alert_or_sig
            sigs = [_urlparse.unquote(part).strip() for part in raw.split(",")]
            sigs = [sig for sig in sigs if sig]
        elif alert_or_sig is not None:
            sigs = [alert_or_sig.signature()]
        else:
            sigs = []
        if not sigs:
            return False
        reminders = getattr(self, "_ack_reminders", None)
        if not isinstance(reminders, dict):
            reminders = self._ack_reminders = {}
        for sig in sigs:
            try:
                self.settings.mark_acknowledged(sig)
            except Exception:
                pass
            self._pending_toasts.pop(sig, None)
            reminders.pop(sig, None)
            self._failed_until.pop(sig, None)
            self._failed_errors.pop(sig, None)
        self.settings.save()
        active = list(getattr(self, "alerts", None) or [])
        still_waiting = any(not self.settings.was_acknowledged(alert.signature())
                            for alert in active if should_ack(alert, self.settings))
        if not still_waiting:
            self.sound_player_stop()
        self._schedule_retry()
        self._log_notification_decisions(set(), pending=set(self._pending_toasts))
        self._broadcast()
        return True

    def _tracking_notice_allowed(self, severity, category, source="", derived=False,
                                 now: float | None = None) -> bool:
        """Apply the normal notification limits to update, cancel and recap notices."""
        now = time.time() if now is None else float(now)
        if self.shell is None:
            return False
        if not self.settings.get("notifications", True):
            return False
        if float(self.settings.get("snooze_until", 0) or 0) > now:
            return False
        rank = theme.SEVERITY_RANK.get(str(severity or "moderate").lower(), 1)
        floor = theme.SEVERITY_RANK.get(
            str(self.settings.get("notify_min_severity", "minor") or "minor").lower(), 0)
        if rank < floor:
            return False
        types = self.settings.get("notify_types", {}) or {}
        if not types.get(category, True):
            return False
        mutes = self.settings.get("mutes", {}) or {}
        if str(mutes.get(category) or "") >= date.today().isoformat():
            return False
        if derived and not self.settings.get("notify_derived", True):
            return False
        if not derived and not self.settings.get("notify_official", True):
            return False
        if in_quiet_hours(self.settings):
            allow = bool((self.settings.get("quiet_hours", {}) or {}).get("allow_extreme", True))
            if not (allow and rank >= 3):
                return False
        return True

    def _handle_tracking_notices(self, update_events, ended_records,
                                 away: bool = False) -> None:
        """Send update, cancellation and all-clear notices after a check."""
        now = time.time()
        if away or self.shell is None or not self.settings.get("notifications", True):
            return
        if float(self.settings.get("snooze_until", 0) or 0) > now:
            return
        notices = []
        history_rows = []
        if self.settings.get("alert_updates", True):
            for event in update_events or []:
                if not isinstance(event, dict):
                    continue
                sig = str(event.get("sig") or "")
                before = event.get("before") or {}
                after = event.get("after") or {}
                if event.get("kind") == "updated":
                    title, body, severity = alert_tracking.update_message(event)
                    tag = "update"
                elif event.get("kind") == "canceled":
                    title, body, severity = alert_tracking.cancel_message(event)
                    tag = "cancel"
                else:
                    continue
                src = after if after else before
                category = src.get("category") or "other"
                if not self._tracking_notice_allowed(severity, category,
                                                     src.get("source") or "", False, now):
                    continue
                notices.append((title, body, severity))
                history_rows.append({
                    "t": int(now), "id": f"{tag}:{sig}", "title": title,
                    "severity": severity, "source": src.get("source") or "",
                    "place": src.get("place") or "", "category": category,
                    tag: True,
                })
        if self.settings.get("all_clear", True):
            for record in ended_records or []:
                if not isinstance(record, dict) or not alert_tracking.should_recap(record):
                    continue
                category = record.get("category") or "other"
                if not self._tracking_notice_allowed(
                        record.get("severity") or "severe", category,
                        record.get("source") or "", bool(record.get("derived")), now):
                    continue
                title, body, severity = alert_tracking.recap_message(record, self.settings)
                notices.append((title, body, "minor" if str(severity) != "extreme" else "moderate"))
                history_rows.append({
                    "t": int(now),
                    "id": f"recap:{record.get('title') or ''}:{record.get('last_seen') or ''}",
                    "title": title, "severity": str(record.get("severity") or "severe"),
                    "source": record.get("source") or "", "place": record.get("place") or "",
                    "category": category, "recap": True,
                })
        if not notices:
            return
        if history_rows:
            try:
                append_history(history_rows)
            except Exception:
                pass

        def work():
            for title, body, severity in notices[:4]:
                try:
                    toasts.show_toast(title, body, severity=severity, link="wam://alerts")
                except TypeError:
                    try:
                        toasts.show_toast(title, body)
                    except Exception:
                        pass
                except Exception:
                    pass

        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception:
            pass

    def _maybe_ack_reminders(self, now: float | None = None) -> None:
        """Repeat unacknowledged severe or extreme alerts."""
        now = time.time() if now is None else float(now)
        if self.shell is None or self.paused:
            return
        if not self.settings.get("notifications", True):
            return
        if float(self.settings.get("snooze_until", 0) or 0) > now:
            return
        quiet = in_quiet_hours(self.settings)
        quiet_allow = bool((self.settings.get("quiet_hours", {}) or {}).get("allow_extreme", True))
        if quiet and not quiet_allow:
            return
        if not getattr(self, "alerts", None):
            reminders = getattr(self, "_ack_reminders", None)
            if isinstance(reminders, dict):
                reminders.clear()
            return
        reminders = getattr(self, "_ack_reminders", None)
        if not isinstance(reminders, dict):
            reminders = self._ack_reminders = {}
        active = {alert.signature(): alert for alert in self.alerts}
        for sig in list(reminders):
            alert = active.get(sig)
            if alert is None or not should_ack(alert, self.settings) \
                    or self.settings.was_acknowledged(sig):
                reminders.pop(sig, None)
        due = []
        for sig, alert in active.items():
            if not should_ack(alert, self.settings) or self.settings.was_acknowledged(sig):
                continue
            if sig in self._pending_toasts:
                continue
            if float(self._failed_until.get(sig, 0) or 0) > now:
                continue
            if quiet and alert.rank < 3:
                continue
            rem = reminders.get(sig)
            if not rem:
                # Resume repeats after a restart when the alert was delivered before.
                if self.settings.was_seen(sig):
                    rem = reminders[sig] = {"last": now, "count": 0}
                else:
                    continue
            if ack_repeat_due(self.settings, now, rem.get("last", 0),
                              rem.get("count", 0), alert.rank):
                due.append(sig)
        room = max(0, 3 - len(self._pending_toasts))
        due = due[:room]
        if not due:
            return
        top = active.get(due[0])
        try:
            if self.overlay is not None and self.overlay.winfo_exists() and top is not None:
                self.overlay.show(top, on_click=lambda a=top: self.go_to("alerts"))
            toasts.flash_window(self.winfo_id())
        except Exception:
            pass
        quiet = in_quiet_hours(self.settings)
        if top is not None and self._sound_allowed(top) and (not quiet or top.rank >= 3):
            self.play_alert_sound(top.sound)
        for sig in due:
            self._pending_toasts[sig] = {"alert": active[sig], "tries": 0,
                                         "next_at": 0.0, "sending": False,
                                         "reminder": True}
        self._send_group(due)

    def _handle_notifications(self):
        if self.shell is None:
            self._pending_toasts.clear()
            self._log_notification_decisions(set(), forced="off")
            return
        if not self.settings.get("notifications", True):
            self._pending_toasts.clear()
            self._log_notification_decisions(set(), forced="off")
            return
        now = time.time()
        if float(self.settings.get("snooze_until", 0) or 0) > now:
            self._pending_toasts.clear()
        # Alerts that ended while a retry was waiting must not pop up later.
        active = {alert.signature() for alert in self.alerts}
        for sig in list(self._pending_toasts):
            if sig not in active:
                self._pending_toasts.pop(sig, None)
        reminders = getattr(self, "_ack_reminders", None)
        if isinstance(reminders, dict):
            for sig in list(reminders):
                if sig not in active or self.settings.was_acknowledged(sig):
                    reminders.pop(sig, None)
        candidates = filter_for_notifications(self.alerts, self.settings)
        fresh = []
        for alert in candidates:
            sig = alert.signature()
            if sig in self._pending_toasts:
                continue
            if float(self._failed_until.get(sig, 0) or 0) > now:
                continue
            fresh.append(alert)
        room = max(0, 3 - len(self._pending_toasts))
        to_send = fresh[:room]
        if not to_send:
            self._log_notification_decisions(set(), pending=set(self._pending_toasts))
            self._schedule_retry()
            return
        top = to_send[0]
        try:
            if self.overlay is not None and self.overlay.winfo_exists():
                self.overlay.show(top, on_click=lambda a=top: self.go_to("alerts"))
        except Exception:
            pass
        sigs = [alert.signature() for alert in to_send]
        for alert in to_send:
            sig = alert.signature()
            if sig not in self._pending_toasts:
                self._pending_toasts[sig] = {"alert": alert, "tries": 0,
                                             "next_at": 0.0, "sending": False}
        self._log_notification_decisions(set(), pending=set(self._pending_toasts))
        try:
            toasts.flash_window(self.winfo_id())
        except Exception:
            pass
        quiet = in_quiet_hours(self.settings)
        if self._sound_allowed(top) and (not quiet or top.rank >= 3):
            self.play_alert_sound(top.sound)
        self._speak_alerts(to_send)
        self._send_group(sigs)

    def _sound_allowed(self, alert) -> bool:
        level = str(self.settings.get("sound_min_severity", "severe") or "severe")
        floor = {"all": 0, "severe": 2, "extreme": 3}.get(level, 2)
        return alert.rank >= floor

    def _send_group(self, sigs):
        entries = []
        for sig in sigs:
            entry = self._pending_toasts.get(sig)
            if entry is not None and not entry.get("sending"):
                entries.append((sig, entry))
        if not entries:
            return
        alerts = [entry["alert"] for _sig, entry in entries]
        delayed = any(bool(a.extra.get("delayed")) for a in alerts)
        title, body, severity = self._toast_payload(alerts, delayed=delayed)
        reminder = any(bool(entry.get("reminder")) for _sig, entry in entries)
        if reminder:
            title = i18n.t("alerts.reminder_prefix", title=title)[:190]
        ack_ids = [alert.signature() for alert in alerts
                   if should_ack(alert, self.settings)
                   and not self.settings.was_acknowledged(alert.signature())]
        tries = {}
        for sig, entry in entries:
            entry["tries"] = int(entry.get("tries") or 0) + 1
            entry["sending"] = True
            entry["next_at"] = 0.0
            tries[sig] = entry["tries"]
        sent_sigs = [sig for sig, _entry in entries]

        def work():
            try:
                if ack_ids:
                    try:
                        ok, detail = toasts.show_alert_toast(title, body, severity,
                                                             ack_ids=ack_ids)
                    except TypeError:
                        # Older wrappers and test doubles take only 3 arguments.
                        ok, detail = toasts.show_alert_toast(title, body, severity)
                else:
                    ok, detail = toasts.show_alert_toast(title, body, severity)
            except Exception as exc:
                ok, detail = False, str(exc)
            self.queue.put(("delivery", 0, {
                "sigs": sent_sigs, "tries": tries, "ok": bool(ok),
                "error": "" if ok else (detail or "Windows did not accept the notification"),
                "delayed": delayed,
            }))

        threading.Thread(target=work, daemon=True).start()

    def _schedule_retry(self):
        try:
            if self._retry_job:
                self.after_cancel(self._retry_job)
        except Exception:
            pass
        self._retry_job = None
        times = [float(entry.get("next_at") or 0) for entry in self._pending_toasts.values()
                 if not entry.get("sending")]
        if not times:
            return
        delay = max(0.05, min(times) - time.time())
        try:
            self._retry_job = self.after(int(delay * 1000), self._retry_pending)
        except Exception:
            self._retry_job = None

    def _retry_pending(self):
        self._retry_job = None
        now = time.time()
        active = {alert.signature() for alert in self.alerts}
        for sig in list(self._pending_toasts):
            if sig not in active:
                self._pending_toasts.pop(sig, None)
        due = [sig for sig, entry in self._pending_toasts.items()
               if not entry.get("sending") and float(entry.get("next_at") or 0) <= now + 0.001]
        if due:
            self._send_group(due[:3])
        self._schedule_retry()

    def _delivery_failure_map(self, now: float) -> dict:
        failed = {}
        for sig, until in self._failed_until.items():
            if float(until or 0) > now:
                failed[sig] = (self._failed_errors.get(sig)
                               or "Windows did not accept the notification")
        for sig, entry in self._pending_toasts.items():
            if entry.get("error"):
                failed[sig] = str(entry.get("error"))
        return failed

    def _on_delivery_result(self, payload):
        sigs = list(payload.get("sigs") or [])
        ok = bool(payload.get("ok"))
        error = str(payload.get("error") or "")
        tries = payload.get("tries") or {}
        if ok:
            now = time.time()
            previous_cooldowns = dict(self.settings.get("alert_cooldowns", {}) or {})
            cooldowns = dict(previous_cooldowns)
            rows = []
            notified_changed = False
            for sig in sigs:
                entry = self._pending_toasts.pop(sig, None)
                if entry is None:
                    continue
                alert = entry["alert"]
                self._failed_until.pop(sig, None)
                self._failed_errors.pop(sig, None)
                if entry.get("reminder"):
                    rem = self._ack_reminders.setdefault(sig, {"last": now, "count": 0})
                    rem["last"] = now
                    rem["count"] = int(rem.get("count") or 0) + 1
                    continue
                self.settings.mark_seen(sig)
                records = getattr(self, "_alert_records", None)
                if isinstance(records, dict) and isinstance(records.get(sig), dict):
                    records[sig]["notified"] = True
                    notified_changed = True
                if should_ack(alert, self.settings):
                    rem = self._ack_reminders.get(sig) or {"last": now, "count": 0}
                    rem["last"] = now
                    rem["count"] = int(rem.get("count") or 0)
                    self._ack_reminders[sig] = rem
                key = f"{alert.extra.get('place_key', '')}|{alert.category}"
                cooldowns[key] = int(now)
                rows.append({
                    "t": int(now), "id": sig, "title": alert.title,
                    "severity": alert.severity, "source": alert.source,
                    "place": alert.place or "", "category": alert.category,
                    "delayed": bool(alert.extra.get("delayed")),
                    "delay_seconds": int(alert.extra.get("delay_seconds") or 0),
                })
            self.settings.set("alert_cooldowns", cooldowns)
            self.settings.save()
            writer = getattr(self, "_write_alert_state", None)
            if notified_changed and callable(writer):
                try:
                    writer(getattr(self, "alerts", []) or [])
                except Exception:
                    pass
            append_history(rows)
            self._log_notification_decisions(
                set(sigs), pending=set(self._pending_toasts),
                failed=self._delivery_failure_map(now), cooldowns=previous_cooldowns)
            return
        now = time.time()
        retry = []
        failed_alerts = []
        for sig in sigs:
            entry = self._pending_toasts.get(sig)
            if entry is None:
                continue
            entry["sending"] = False
            entry["error"] = error
            failed_alerts.append(entry["alert"])
            attempt = int(tries.get(sig) or entry.get("tries") or 1)
            if attempt >= 3:
                self._pending_toasts.pop(sig, None)
                self._failed_until[sig] = now + 900.0
                self._failed_errors[sig] = error
                diagnostics.log("toast_failed", error=error, tries=attempt)
            else:
                index = min(max(0, attempt - 1), len(self._toast_retry_delays) - 1)
                entry["next_at"] = now + float(self._toast_retry_delays[index])
                retry.append(sig)
        failed = self._delivery_failure_map(now)
        for sig in sigs:
            if sig in self._pending_toasts or sig in self._failed_until:
                failed.setdefault(sig, error)
        self._log_notification_decisions(set(), pending=set(self._pending_toasts), failed=failed)
        if retry:
            self._schedule_retry()
        elif failed_alerts:
            # Final failure: keep the alert unread and show it in the app again.
            top = failed_alerts[0]
            try:
                if self.overlay is not None and self.overlay.winfo_exists():
                    self.overlay.show(top, on_click=lambda a=top: self.go_to("alerts"))
                toasts.flash_window(self.winfo_id())
            except Exception:
                pass

    def _log_notification_decisions(self, sent: set[str], forced: str = "",
                                     pending: set[str] | None = None,
                                     failed: dict | None = None,
                                     cooldowns: dict | None = None) -> None:
        """Save one reason for each active alert, after the send limit is known."""
        try:
            pending = pending or set()
            failed = failed or {}
            rows = []
            for item in explain_notifications(self.alerts, self.settings, cooldowns=cooldowns):
                alert = item["alert"]
                sig = alert.signature()
                reason = forced or item["reason"]
                if not forced and sig in failed:
                    reason = "failed"
                elif not forced and sig in sent:
                    reason = "sent"
                elif not forced and sig in pending:
                    reason = "pending"
                elif not forced and reason == "sent":
                    reason = "limit"
                row = {
                    "id": sig, "title": alert.title,
                    "place": alert.place or "", "reason": reason,
                    "severity": alert.severity, "t": int(time.time()),
                    "delayed": bool(alert.extra.get("delayed")),
                }
                if sig in failed:
                    row["error"] = str(failed[sig] or "")[:160]
                rows.append(row)
            append_notification_log(rows)
        except Exception:
            pass

    def _speak_alerts(self, alerts):
        rule = self.settings.get("voice", {}) or {}
        if not rule.get("enabled") or not alerts:
            return
        top = alert_text.localized(alerts[0])
        if rule.get("extreme_only") and top.rank < 2:
            return
        text = f"{top.title}. {top.headline or top.description}".strip()
        threading.Thread(target=voice.speak,
                         args=(text, int(rule.get("rate") or 0), str(rule.get("name") or "")),
                         daemon=True).start()

    def play_alert_sound(self, key="generic"):
        if not self.settings.get("sound_enabled", True):
            return
        loop = key == "tornado"
        volume = int(self.settings.get("sound_volume", 85))
        path = resolve_sound(key, self.settings)
        if path:
            sound_player().play(key, self.settings, loop=loop, volume=volume)
            if loop:
                ms = probe_duration(path) or 12000
                passes = max(1, (12000 + ms - 1) // ms)
                self.after(int(passes * ms), sound_player().stop)

    def toggle_sound(self):
        enabled = not self.settings.get("sound_enabled", True)
        self.settings.set("sound_enabled", enabled)
        self.settings.save()
        self.sound_btn.set_icon("sound" if enabled else "mute")
        if not enabled:
            sound_player().stop()

    def toggle_pause(self):
        self.paused = not self.paused
        self.status = "paused" if self.paused else ("live" if self.weather else "idle")
        if self.paused:
            try:
                sound_player().stop()
            except Exception:
                pass
        else:
            self.next_refresh_at = time.time() + 1
        self._update_status_ui()
        self._update_clock()
        if self.tray is not None:
            self.tray.set_tooltip(self._tray_tip())
        if self.mini is not None:
            self.mini.refresh()

    def _clear_pending_toasts(self):
        self._pending_toasts.clear()
        self._failed_until.clear()
        self._failed_errors.clear()
        if self._retry_job:
            try:
                self.after_cancel(self._retry_job)
            except Exception:
                pass
            self._retry_job = None

    def snooze(self, seconds=3600):
        self.settings.set("snooze_until", time.time() + seconds)
        self.settings.save()
        self._clear_pending_toasts()
        self._log_notification_decisions(set())
        try:
            toasts.show_toast(i18n.t("snooze.title"),
                              i18n.t("snooze.body", minutes=seconds // 60))
        except Exception:
            pass

    # ------------------------------------------------------------------ briefing / update
    def _maybe_briefing(self):
        if not self.settings.has_place or not self.weather:
            return
        rule = self.settings.get("briefing", {}) or {}
        if not rule.get("enabled"):
            return
        if not self.settings.get("notifications", True):
            return
        if float(self.settings.get("snooze_until", 0) or 0) > time.time():
            return
        if in_quiet_hours(self.settings):
            return
        offset = (self.weather or {}).get("utc_offset", 0) or 0
        local = datetime.now(timezone.utc) + timedelta(seconds=offset)
        day = local.strftime("%Y-%m-%d")
        if rule.get("last") == day:
            return
        target = str(rule.get("time") or "07:30")
        if local.strftime("%H:%M") < target:
            return
        rule["last"] = day
        self.settings.set("briefing", rule)
        self.settings.save()
        daily = (self.weather or {}).get("daily") or {}
        hi = (daily.get("tmax") or [None])[0]
        lo = (daily.get("tmin") or [None])[0]
        rain = (daily.get("prob_max") or [0])[0]
        unit = self.settings.temp_unit()
        body = i18n.t("briefing.body", high=fmt_temp(hi, unit), low=fmt_temp(lo, unit),
                      rain=f"{rain:.0f}", count=len(self.alerts))
        snow_note = snow.brief_text(self.weather)
        if snow_note:
            body += f" · {snow_note}"
        try:
            toasts.show_toast(i18n.t("briefing.title"), body,
                              link=self.alerts[0].link if self.alerts else config.GITHUB_URL or
                              "https://open-meteo.com")
        except Exception:
            pass
        rule_voice = self.settings.get("voice", {}) or {}
        if rule_voice.get("enabled") and not rule_voice.get("extreme_only"):
            threading.Thread(
                target=voice.speak,
                args=(i18n.t("briefing.speak", body=body), int(rule_voice.get("rate") or 0),
                      str(rule_voice.get("name") or "")),
                daemon=True).start()

    def _pending_update_version(self) -> str:
        return str((self.settings.get("updates", {}) or {}).get("pending", "") or "")

    def _announce_update(self):
        pending = self._pending_update_version()
        if not pending:
            return
        updates = dict(self.settings.get("updates", {}) or {})
        updates["pending"] = ""
        self.settings.set("updates", updates)
        self.settings.save()
        if pending == config.VERSION:
            try:
                toasts.show_toast(i18n.t("update.done_title"),
                                  i18n.t("update.done_body", version=config.VERSION),
                                  link=config.GITHUB_URL)
            except Exception:
                pass

    def _auto_update_check(self):
        updates = self.settings.get("updates", {}) or {}
        if not updates.get("check", True):
            return
        if time.time() - float(updates.get("last", 0) or 0) < 86400:
            return
        if self._update_busy:
            return
        self._update_busy = True
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self):
        result = updater.check()
        self.queue.put(("update", 0, result))

    def _on_update_result(self, result):
        self._update_busy = False
        updates = self.settings.get("updates", {}) or {}
        updates["last"] = int(time.time())
        self.settings.set("updates", updates)
        self.settings.save()
        self.update_info = result
        if not result.get("ok") or not result.get("newer"):
            return
        release = result.get("release") or {}
        try:
            toasts.show_toast(i18n.t("update.toast_title"),
                              i18n.t("update.toast_body", version=result.get("version")),
                              link=release.get("url") or config.GITHUB_URL)
        except Exception:
            pass

    def check_updates(self):
        return updater.check()

    # ------------------------------------------------------------------ commands / mini
    def _poll_commands(self):
        try:
            kind = commands.take_command()
            if kind:
                self._handle_command(kind)
        finally:
            try:
                if self.winfo_exists():
                    self.after(1500, self._poll_commands)
            except Exception:
                pass

    def _handle_command(self, kind: str):
        if kind == "quit":
            self.on_close()
            return
        if kind.startswith("ack:"):
            self.show_main()
            self.acknowledge_alert(kind)
            return
        if kind in ("open", "settings", "radar", "health", "alerts"):
            self.show_main()
        if kind == "open":
            self._update_clock()
            return
        if kind == "settings":
            self.go_to("settings")
        elif kind == "radar":
            self.go_to("radar")
        elif kind == "health":
            self.go_to("health")
        elif kind == "alerts":
            self.go_to("alerts")
        elif kind == "refresh":
            if self.paused:
                self.toggle_pause()
            self.request_refresh()
        elif kind == "mini":
            self.toggle_mini()
        elif kind == "pause":
            self.toggle_pause()
        elif kind == "snooze":
            self.snooze(3600)

    def _poll_tray(self):
        if self.tray is None:
            return
        try:
            while True:
                try:
                    kind = self.tray.commands.get_nowait()
                except queue.Empty:
                    break
                self._handle_command(kind)
        except Exception:
            pass

    def show_main(self):
        try:
            self.deiconify()
            if self.state() != "normal":
                self.state("normal")
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass
        self._hidden_to_tray = False
        self._maybe_start_mini()

    def toggle_mini(self):
        if self.mini is not None:
            try:
                self.mini.close()
            except Exception:
                self.mini = None
            return
        self.mini = MiniWindow(self)
        self.settings.set("mini", {"on": True, "x": self.mini.winfo_x(),
                                   "y": self.mini.winfo_y()})
        self.settings.save()

    def _maybe_start_mini(self):
        mini = self.settings.get("mini", {}) or {}
        if not mini.get("on") or self.mini is not None:
            return
        try:
            if self.state() == "withdrawn":
                return
        except tk.TclError:
            return
        self.toggle_mini()

    # ------------------------------------------------------------------ shortcuts
    def _escape(self, _event=None):
        if self.overlay is not None and self.overlay.visible:
            self.overlay.hide()
        return "break"

    def _space(self, event=None):
        focus = self.focus_get()
        if focus is not None and focus.winfo_class() in ("Entry", "Text", "TEntry", "TCombobox"):
            return None
        page = self.pages.get("radar")
        if self.current_page == "radar" and page is not None:
            page.toggle_play()
            return "break"
        return None

    def _focus_search(self, _event=None):
        self.go_to("settings")
        page = self.pages.get("settings")
        if page is not None and hasattr(page, "entry"):
            self.after(120, page.entry.focus)
        return "break"

    # ------------------------------------------------------------------ ticking
    def _tick(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        # Schedule the next tick first. Then _tick_job is never empty while a
        # tick runs, and one slow tick or error cannot stop the loop.
        self._tick_job = self.after(1000, self._tick)
        try:
            self._poll_tray()
            self._check_travel()
            now = time.time()
            last_tick = getattr(self, "_last_tick_at", now)
            if now - last_tick > 90:
                # The PC slept, hibernated, or the UI thread was blocked. Refresh now
                # and keep the gap so new alerts and ended alerts can be labelled.
                if not self._away_since:
                    self._away_since = last_tick
                if self.busy:
                    self._force_refresh = True
                self.next_refresh_at = min(self.next_refresh_at, now)
            self._last_tick_at = now
            if self.shell is None or getattr(self, "ring", None) is None:
                return
            remaining = self.next_refresh_at - now
            total = max(1, self.settings.refresh_seconds())
            if self.paused:
                self.ring.set(0, "II")
            else:
                self.ring.set(clamp(remaining / total, 0, 1), self._ring_text(remaining))
            self._update_clock()
            self._maybe_briefing()
            self._maybe_ack_reminders(now)
            if remaining <= 0 and not self.busy and not self.paused and self.settings.has_place:
                self.request_refresh(manual=False)
        except Exception as exc:
            diagnostics.log("tick_error", error=str(exc))

    def _ring_text(self, remaining):
        remaining = max(0, int(remaining))
        if remaining >= 3600:
            return f"{remaining // 3600}h"
        if remaining >= 60:
            return f"{remaining // 60}m"
        return f"{remaining}s"

    def _update_clock(self):
        place = self.settings.place
        self.place_label.config(text=short_place(place) if place.get("name")
                                else i18n.t("app.choose_location"))
        count = len(self.settings.watch_places())
        self.place_count.config(text=f"{count} places" if count > 1 else "")
        if place.get("name"):
            detail = ", ".join([p for p in (place.get("admin1"), place.get("country")) if p])
            if self.paused:
                self.sub_label.config(text=i18n.t("app.paused"), fg=theme.WARN)
            elif self.status == "error":
                self.sub_label.config(text=i18n.t("app.no_connection"), fg=theme.WARN)
            elif self.status == "offline":
                self.sub_label.config(text=f"{detail} · {i18n.t('app.offline')}", fg=theme.WARN)
            else:
                self.sub_label.config(text=f"{detail} · {self._local_time(place)}", fg=theme.MUTED)
        if not self.settings.has_place:
            self.sub_label.config(text=i18n.t("app.setup_hint"), fg=theme.MUTED)

    def _local_time(self, place):
        offset = (self.weather or {}).get("utc_offset", 0) or 0
        t = datetime.now(timezone.utc) + timedelta(seconds=offset)
        return t.strftime("%H:%M") + " local"

    def _update_status_ui(self):
        if not self.shell:
            return
        if not self.settings.has_place:
            self.status_chip.set(i18n.t("app.no_location"), theme.MUTED)
            self._show_spinner(False)
        elif self.paused:
            self.status_chip.set(i18n.t("app.paused"), theme.WARN)
            self._show_spinner(False)
        elif self.busy or self.status == "loading":
            self.status_chip.set(i18n.t("app.updating"), theme.ACCENT)
            self._show_spinner(True)
        elif self.status == "live":
            backup = bool((self.weather or {}).get("backup"))
            self.status_chip.set(i18n.t("app.live") + (" · MET Norway" if backup else ""),
                                 theme.WARN if backup else theme.OK)
            self._show_spinner(False)
        elif self.status == "offline":
            self.status_chip.set(i18n.t("app.offline"), theme.WARN)
            self._show_spinner(False)
        elif self.status == "error":
            self.status_chip.set(i18n.t("app.no_data"), theme.EXTREME)
            self._show_spinner(False)
        else:
            self.status_chip.set(i18n.t("app.ready"), theme.MUTED)
            self._show_spinner(False)

    def _show_spinner(self, show):
        if show:
            self.refresh_btn.pack_forget()
            self.spinner.pack(side="left", padx=2, before=self.sound_btn)
            self.spinner.start()
        else:
            self.spinner.stop()
            self.spinner.pack_forget()
            if not self.refresh_btn.winfo_ismapped():
                self.refresh_btn.pack(side="left", padx=2, before=self.sound_btn)

    # ------------------------------------------------------------------ misc
    def set_place(self, place):
        self.settings.set_place(place)
        self.settings.save()
        self.sound_player_stop()
        self._clear_pending_toasts()
        self.weather = None
        self.alerts = []
        self.place_data = {}
        self._previous_alerts = []
        self._alert_records = {}
        self._ack_reminders.clear()
        self.official_coverage = None
        self.confidence = None
        self.climate = None
        self.climate_key = ""
        self.space = None
        self.station_data = None
        self.status = "idle"
        self.last_update = 0
        self.next_refresh_at = time.time() + 0.5
        self._update_clock()
        for page in self.pages.values():
            try:
                if hasattr(page, "on_place_changed"):
                    page.on_place_changed()
            except Exception:
                pass
        if self.tray is not None:
            self.tray.set_tooltip(self._tray_tip())
        self.request_refresh()

    def sound_player_stop(self):
        try:
            sound_player().stop()
        except Exception:
            pass

    def request_close(self):
        """The window close button: ask whether to use the tray or quit."""
        if self._closing:
            return
        dialog = self._close_dialog
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.lift()
                    dialog.focus_force()
                    return
            except tk.TclError:
                pass
            self._close_dialog = None
        if (self.tray is None or os.name != "nt"
                or getattr(self.tray, "hwnd", None) is None):
            self.on_close()
            return
        try:
            if self.state() == "iconic":
                self.state("normal")
        except tk.TclError:
            pass
        self._close_dialog = CloseDialog(self, self._on_close_choice)

    def _on_close_choice(self, choice):
        self._close_dialog = None
        if choice == "tray":
            self.hide_to_tray()
        elif choice == "close":
            self.on_close()

    def hide_to_tray(self):
        """Hide the window and keep checking for alerts in the system tray."""
        if self._closing:
            return
        try:
            self.settings.set("window", {"w": self.winfo_width(), "h": self.winfo_height()})
            self.settings.save()
        except Exception:
            pass
        if self.mini is not None:
            try:
                self.mini.hide()
            except Exception:
                self.mini = None
        self._hidden_to_tray = True
        try:
            self.withdraw()
        except tk.TclError:
            pass

    def on_close(self):
        if self._closing:
            return
        self._closing = True
        dialog = self._close_dialog
        self._close_dialog = None
        if dialog is not None:
            try:
                dialog.dismiss()
            except Exception:
                pass
        try:
            if not self._hidden_to_tray:
                self.settings.set("window", {"w": self.winfo_width(), "h": self.winfo_height()})
                self.settings.save()
        except Exception:
            pass
        if self.mini is not None:
            try:
                self.mini.hide()
            except Exception:
                pass
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        if getattr(self, "phone_server", None) is not None:
            try:
                self.phone_server.stop()
            except Exception:
                pass
            self.phone_server = None
            self._phone_sig = None
        self._cancel_pending_jobs()
        self.sound_player_stop()
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _cancel_pending_jobs(self):
        """Stop every pending Tk timer so no callback runs after the window is gone."""
        try:
            jobs = self.tk.call("after", "info")
        except Exception:
            return
        for job in jobs:
            try:
                # Cancel only the timer. Widget.after_cancel also deletes the
                # callback command, which leaves a stale entry in the owning
                # child widget and makes the later destroy fail.
                self.tk.call("after", "cancel", job)
            except Exception:
                pass


def run():
    app = WeatherApp()
    app.mainloop()
