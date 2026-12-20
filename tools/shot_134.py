"""Capture the documentation screenshots for the 1.3.4 interface.

Runs the real app with a temporary data folder and a sample set of places,
then writes the PNG files in docs/screenshots. It needs a live internet
connection for weather, radar and official alert feeds.

Run with: python tools/shot_134.py [--only name[,name...]]
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import queue
import shutil
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.gettempdir()) / "wam_shots_134"
OUT = ROOT / "docs" / "screenshots"
SETTINGS_FILE = TMP / "settings.json"

shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir(parents=True, exist_ok=True)
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
os.environ["WAM_DATA_DIR"] = str(TMP / "appdata")
sys.path.insert(0, str(ROOT))

import tkinter as tk  # noqa: E402

from PIL import Image, ImageStat  # noqa: E402

from weather_monitor import config, i18n  # noqa: E402
from weather_monitor import app as app_module  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.ui import screenshot, settings_view  # noqa: E402
from weather_monitor.ui.close_dialog import CloseDialog  # noqa: E402
from weather_monitor.ui.settings_view import Section, ToneDialog  # noqa: E402

OUT.mkdir(parents=True, exist_ok=True)

SETTINGS_NAMES = (
    "settings", "settings-places", "settings-notifications", "settings-rules",
    "settings-mute", "settings-sounds", "settings-app", "settings-about", "tone-picker",
)

MARSEILLE = {
    "name": "Marseille", "admin1": "Provence-Alpes-Côte d'Azur", "country": "France",
    "country_code": "FR", "lat": 43.2965, "lon": 5.3698, "timezone": "Europe/Paris",
}
BERLIN = {
    "name": "Berlin", "admin1": "Berlin", "country": "Germany",
    "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "Europe/Berlin",
}


class FakeTray:
    """Stand-in for the notification-area icon so the desktop is not changed."""

    def __init__(self, *args, **kwargs):
        self.commands = queue.Queue()
        self.tooltip = ""
        self.hwnd = 1

    def start(self):
        pass

    def set_tooltip(self, text):
        self.tooltip = text

    def stop(self):
        pass


def pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            app.update_idletasks()
            app.update()
        except tk.TclError:
            return
        time.sleep(0.03)


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def hide_overlay(app):
    if app.overlay is not None:
        try:
            if app.overlay.winfo_exists():
                app.overlay.hide()
        except Exception:
            pass


DEFAULT_SIZE = (1220, 780)


def pin_window(app, size=DEFAULT_SIZE):
    """Keep every main-window shot at the expected size."""
    if (app.winfo_width(), app.winfo_height()) != size:
        app.geometry(f"{size[0]}x{size[1]}+40+40")
        pump(app, 0.4)


def finish_capture(name, ok):
    """Fail on a missing or blank image instead of writing bad docs."""
    if not ok:
        raise RuntimeError(f"could not capture {name}")
    path = OUT / f"{name}.png"
    try:
        mean = sum(ImageStat.Stat(Image.open(path)).mean) / 3
    except Exception as exc:
        raise RuntimeError(f"could not read {name}.png: {exc}") from exc
    if mean <= 8:
        raise RuntimeError(f"{name}.png looks blank (mean {mean:.1f})")
    print(f"shot {name} ({mean:.0f})", flush=True)


def grab(app, name, retries=2, size=DEFAULT_SIZE):
    path = OUT / f"{name}.png"
    for attempt in range(retries + 1):
        pin_window(app, size)
        app.update_idletasks()
        app.update()
        hide_overlay(app)
        pump(app, 0.45)
        if not screenshot.capture_client(app, str(path)):
            raise RuntimeError(f"could not capture {name}")
        try:
            mean = sum(ImageStat.Stat(Image.open(path)).mean) / 3
        except Exception:
            mean = 0.0
        if mean > 8:
            print(f"shot {name} ({mean:.0f})", flush=True)
            return
        if attempt == retries:
            raise RuntimeError(f"{name}.png looks blank (mean {mean:.1f})")
        time.sleep(0.5)


def want(only, name, group=""):
    if not only:
        return True
    return "all" in only or name in only or (group and group in only)


def scroll_to(app, page, widget=None, bottom=False):
    page.update_idletasks()
    total = max(1, page.scroll.inner.winfo_reqheight())
    if bottom:
        page.scroll.canvas.yview_moveto(1.0)
    elif widget is not None:
        y = max(0, widget.winfo_y() - 6)
        page.scroll.canvas.yview_moveto(y / total)
    else:
        page.scroll.canvas.yview_moveto(0.0)
    pump(app, 0.55)


def sanitize_version_label(about):
    # The About line shows the local data folder. Use the normal default path in
    # the docs so no PC user name appears in the screenshot.
    shown = r"%LOCALAPPDATA%\WeatherAlertMonitor"
    for widget in walk(about):
        if not isinstance(widget, tk.Label):
            continue
        try:
            text = str(widget.cget("text"))
        except tk.TclError:
            continue
        if config.VERSION in text and config.BUILD_DATE in text:
            widget.configure(text=i18n.t("settings.version_line", version=config.VERSION,
                                         built=config.BUILD_DATE, folder=shown))


def wait_for_data(app):
    key = app.settings.place_key(app.settings.place)
    start = time.time()
    deadline = start + 150
    loaded = False
    while time.time() < deadline:
        pump(app, 0.3)
        weather = app.weather or {}
        item = app.place_data.get(key) or {}
        if (app.last_update > start and not app.busy and app.status == "live"
                and weather.get("daily", {}).get("time")
                and item.get("air") is not None
                and item.get("coverage") is not None):
            loaded = True
            break
    if not loaded:
        raise RuntimeError(
            f"weather data did not load: status={app.status} "
            f"error={app.error_text or '-'}")
    pump(app, 2.0)
    print("data loaded:", bool(app.weather), "status:", app.status,
          "error:", app.error_text or "-", flush=True)


def capture_radar(app):
    app.go_to("radar", animate=False)
    pump(app, 0.8)
    page = app.pages.get("radar")
    if page is None:
        raise RuntimeError("radar page did not open")
    deadline = time.time() + 50
    ready = False
    while time.time() < deadline:
        pump(app, 0.3)
        if (page.frames and page.shown and page.base is not None
                and page.photo is not None):
            ready = True
            break
    if not ready:
        raise RuntimeError(
            f"radar did not load: frames={len(page.frames)} shown={page.shown} "
            f"base={page.base is not None}")
    if getattr(page, "playing", False):
        try:
            page.toggle_play()
        except Exception:
            pass
    pump(app, 0.5)
    print("radar:", len(page.frames), "frames, shown:", page.shown,
          "base:", page.base is not None, flush=True)
    grab(app, "radar")


def capture_forecast(app):
    app.go_to("forecast", animate=False)
    pump(app, 0.8)
    deadline = time.time() + 25
    while time.time() < deadline and app.climate is None:
        pump(app, 0.3)
    if app.climate is None:
        raise RuntimeError("forecast climate data did not load")
    pump(app, 0.8)
    grab(app, "forecast")


def capture_settings(app, only):
    app.go_to("settings", animate=False)
    pump(app, 1.0)
    page = app.pages.get("settings")
    if page is None:
        raise RuntimeError("settings page did not open")
    sections = [w for w in page.scroll.inner.winfo_children() if isinstance(w, Section)]
    if len(sections) != 15:
        raise RuntimeError(f"expected 15 settings sections, found {len(sections)}")
    # SettingsView order: appearance, location, places, units, refresh,
    # notifications, rules, mute, voice, sounds, station, automation, phone,
    # windows, about.
    sanitize_version_label(sections[14])

    scroll_to(app, page)
    if want(only, "settings", "settings"):
        grab(app, "settings")
    targets = (
        ("settings-places", sections[2]),
        ("settings-notifications", sections[5]),
        ("settings-rules", sections[6]),
        ("settings-mute", sections[7]),
        ("settings-sounds", sections[9]),
        ("settings-app", sections[13]),
    )
    for name, widget in targets:
        if want(only, name, "settings"):
            scroll_to(app, page, widget)
            grab(app, name)
    if want(only, "settings-about", "settings"):
        scroll_to(app, page, bottom=True)
        with patch.object(settings_view.diagnostics, "copy_snapshot", lambda *a, **k: True):
            page._copy_diagnostics()
        pump(app, 0.45)
        scroll_to(app, page, bottom=True)
        grab(app, "settings-about")
        page.refresh_ui()
        scroll_to(app, page, bottom=True)
        pump(app, 0.2)

    if want(only, "tone-picker", "settings"):
        scroll_to(app, page)
        page._open_tone()
        pump(app, 1.0)
        dialogs = [w for w in app.winfo_children() if isinstance(w, ToneDialog)]
        if not dialogs:
            raise RuntimeError("tone dialog did not open")
        pump(app, 0.8)
        dialog = dialogs[0]
        finish_capture(
            "tone-picker",
            screenshot.capture_client(dialog, str(OUT / "tone-picker.png")))
        dialog._close()
        pump(app, 0.4)


def capture_mini(app):
    app.toggle_mini()
    pump(app, 0.8)
    if app.mini is None:
        raise RuntimeError("mini window did not open")
    finish_capture(
        "mini-window",
        screenshot.capture_client(app.mini, str(OUT / "mini-window.png")))
    try:
        app.mini.close()
    except Exception:
        pass
    app.mini = None
    pump(app, 0.3)


def capture_close(app):
    app.request_close()
    pump(app, 0.7)
    dialog = app._close_dialog
    if not isinstance(dialog, CloseDialog):
        raise RuntimeError("close dialog did not open")
    finish_capture(
        "close-dialog",
        screenshot.capture_window(dialog.winfo_id(), str(OUT / "close-dialog.png")))
    dialog._cancel()
    pump(app, 0.5)


def capture_language(app, code, page_key, name):
    app.set_language(code)
    pump(app, 0.4)
    app.geometry("1220x780+40+40")
    app.update_idletasks()
    pump(app, 0.4)
    app.go_to(page_key, animate=False)
    pump(app, 1.0)
    hide_overlay(app)
    pump(app, 0.45)
    grab(app, name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", default="",
                        help="comma-separated screenshot names or groups "
                             "(pages, settings, dialogs, languages)")
    args = parser.parse_args(argv)
    only = {item.strip().lower() for item in args.only.split(",") if item.strip()}

    SETTINGS_FILE.write_text(json.dumps({
        "setup_complete": True,
        "last_seen_version": config.VERSION,
        "place": MARSEILLE,
        "places": [MARSEILLE, BERLIN],
        "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
        "refresh_minutes": 5,
        "theme": "graphite",
        "language": "en",
        "text_scale": 1.0,
        "reduce_motion": False,
        "notifications": True,
        "sound_enabled": False,
        "sound_volume": 75,
        "updates": {"check": False, "last": 0},
        "briefing": {"enabled": False, "time": "07:30", "last": ""},
        "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00",
                        "allow_extreme": True},
        "custom_rules": {"enabled": True, "wind": 60.0, "rain": 8.0, "heat": 35.0,
                         "cold": -10.0, "pressure_drop": 8.0},
        "mutes": {"pollen": (date.today() + timedelta(days=115)).isoformat()},
        "travel": {"place_key": "", "name": "", "until": "", "previous": ""},
        "voice": {"enabled": False, "extreme_only": False, "rate": 0},
        "window": {"w": 1220, "h": 780},
        "radar": {"zoom": 7},
        "mini": {"on": False, "x": None, "y": None},
        "autostart": False,
    }, indent=2), encoding="utf-8")

    with patch.object(app_module.tray, "TrayIcon", FakeTray), \
         patch.object(app_module.toasts, "set_process_aumid", lambda: None), \
         patch.object(app_module.toasts, "set_dark_title_bar", lambda *a, **k: None), \
         patch.object(app_module.toasts, "register", lambda: None), \
         patch.object(app_module.toasts, "flash_window", lambda *a, **k: True), \
         patch.object(app_module.toasts, "show_toast", lambda *a, **k: (True, "ok")), \
         patch.object(settings_view.autostart, "enabled", return_value=False), \
         patch.object(settings_view.autostart, "admin_enabled", return_value=False):
        app = WeatherApp(settings_path=SETTINGS_FILE)
        try:
            app.geometry("1220x780+40+40")
            app.attributes("-topmost", True)
            app.lift()
            app.update()
            wait_for_data(app)

            if want(only, "dashboard", "pages"):
                app.go_to("dashboard", animate=False)
                pump(app, 1.0)
                # A little taller so the alert strip and the 7-day tiles both fit.
                grab(app, "dashboard", size=(1220, 850))
                pin_window(app, DEFAULT_SIZE)
            if want(only, "radar", "pages"):
                capture_radar(app)
            if want(only, "forecast", "pages"):
                capture_forecast(app)
            if want(only, "health", "pages"):
                app.go_to("health", animate=False)
                pump(app, 1.2)
                grab(app, "health")
            if want(only, "alerts", "pages"):
                app.go_to("alerts", animate=False)
                pump(app, 1.0)
                grab(app, "alerts")
            if want(only, "whats-new", "pages"):
                app.go_to("changelog", animate=False)
                pump(app, 1.0)
                grab(app, "whats-new")
            if any(want(only, name, "settings") for name in SETTINGS_NAMES):
                capture_settings(app, only)
            if want(only, "mini-window", "dialogs"):
                capture_mini(app)
            if want(only, "close-dialog", "dialogs"):
                capture_close(app)

            languages = (
                ("pt", "settings", "language-portuguese"),
                ("it", "settings", "language-italian"),
                ("nl", "settings", "language-dutch"),
                ("pl", "settings", "language-polish"),
            )
            for code, page_key, name in languages:
                if want(only, name, "languages"):
                    capture_language(app, code, page_key, name)
        finally:
            try:
                app.on_close()
            except Exception:
                try:
                    app.destroy()
                except Exception:
                    pass
    shutil.rmtree(TMP, ignore_errors=True)
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
