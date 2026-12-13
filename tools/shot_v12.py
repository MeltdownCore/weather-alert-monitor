"""Developer screenshots for the 1.2 interface."""
import json
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, ".")

from PIL import Image, ImageStat

from weather_monitor import config
from weather_monitor.app import WeatherApp
from weather_monitor.ui.screenshot import capture_client
from weather_monitor.ui.settings_view import ToneDialog

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
TMP = pathlib.Path(tempfile.gettempdir()) / "wam_shots_v12"
TMP.mkdir(exist_ok=True)
SETTINGS = TMP / "settings.json"

DATA = {
    "setup_complete": True,
    "last_seen_version": config.VERSION,
    "place": {"name": "New York", "admin1": "New York", "country": "United States",
              "country_code": "US", "lat": 40.7128, "lon": -74.006, "timezone": "auto"},
    "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
    "refresh_minutes": 5,
}
SETTINGS.write_text(json.dumps(DATA, indent=2), encoding="utf-8")


def grab(widget, path):
    """Capture the window, bringing it to the front first."""
    for _ in range(3):
        try:
            widget.deiconify()
            widget.lift()
            widget.attributes("-topmost", True)
            widget.focus_force()
        except Exception:
            pass
        widget.update_idletasks()
        widget.update()
        time.sleep(0.8)
        widget.update()
        capture_client(widget, path)
        try:
            mean = sum(ImageStat.Stat(Image.open(path)).mean) / 3
        except Exception:
            mean = 255
        if mean > 8:
            return
        time.sleep(1.0)


def hide_overlay(app):
    if app.overlay is not None and app.overlay.winfo_exists():
        try:
            app.overlay.hide()
        except Exception:
            pass


def pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            app.update_idletasks()
            app.update()
        except Exception:
            return
        time.sleep(0.05)


app = WeatherApp(settings_path=SETTINGS, demo=True)
start = time.time()
try:
    app.update()
    app.attributes("-topmost", True)
    app.lift()
    deadline = time.time() + 100
    key = app.settings.place_key(app.settings.place)
    while time.time() < deadline:
        weather = app.weather or {}
        item = app.place_data.get(key) or {}
        if (app.last_update > start and not app.busy
                and weather.get("timezone") == "America/New_York"
                and item.get("air") and item.get("marine")):
            break
        pump(app, 0.3)
    pump(app, 2.5)

    app.go_to("dashboard", animate=False)
    pump(app, 1.0)
    hide_overlay(app)
    pump(app, 1.2)
    grab(app, OUT / "dashboard.png")

    app.go_to("health", animate=False)
    pump(app, 1.5)
    hide_overlay(app)
    pump(app, 0.8)
    grab(app, OUT / "health.png")

    app.go_to("alerts", animate=False)
    pump(app, 1.0)
    hide_overlay(app)
    pump(app, 0.8)
    grab(app, OUT / "alerts.png")

    app.go_to("radar", animate=False)
    pump(app, 3.0)
    hide_overlay(app)
    pump(app, 0.8)
    grab(app, OUT / "radar.png")

    app.go_to("forecast", animate=False)
    pump(app, 1.0)
    hide_overlay(app)
    pump(app, 0.8)
    grab(app, OUT / "forecast.png")

    app.go_to("settings", animate=False)
    pump(app, 2.0)
    hide_overlay(app)
    pump(app, 0.8)
    page = app.pages.get("settings")
    grab(app, OUT / "settings.png")
    if page is not None:
        sections = (("settings-places", page.places_section),
                    ("settings-notifications", page.notif_section),
                    ("settings-sounds", page.sound_section),
                    ("settings-app", page.win_section))
        for name, widget in sections:
            total = max(1, page.scroll.inner.winfo_reqheight())
            page.scroll.canvas.yview_moveto(max(0, widget.winfo_y() - 8) / total)
            pump(app, 3.0)
            grab(app, OUT / (name + ".png"))
            grab(app, OUT / (name + ".png"))

        page._open_tone()
        pump(app, 1.8)
        dialogs = [w for w in app.winfo_children() if isinstance(w, ToneDialog)]
        if dialogs:
            pump(app, 1.2)
            grab(dialogs[0], OUT / "tone-picker.png")
            dialogs[0]._close()

    app.toggle_mini()
    pump(app, 1.6)
    if app.mini is not None:
        grab(app.mini, OUT / "mini-window.png")
        app.mini.close()

    print("saved", sorted(p.name for p in OUT.glob("*.png")))
finally:
    try:
        app.on_close()
    except Exception:
        pass
