"""Capture the Settings update section with the install button (dev only)."""
import json
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor.app import WeatherApp
from weather_monitor.ui.screenshot import capture_client

OUT = pathlib.Path(tempfile.gettempdir()) / "wam_update_shot"
OUT.mkdir(exist_ok=True)
SETTINGS = OUT / "settings.json"
SETTINGS.write_text(json.dumps({
    "setup_complete": True,
    "place": {"name": "Berlin", "country": "Germany", "country_code": "DE",
              "lat": 52.52, "lon": 13.405, "timezone": "auto"},
    "updates": {"check": False},
}), encoding="utf-8")

app = WeatherApp(settings_path=SETTINGS, demo=True)
app.geometry("1220x820+40+40")
for _ in range(40):
    app.update()
    if app.shell is not None:
        break
    time.sleep(0.05)
app.go_to("settings")


def shoot():
    page = app.pages.get("settings")
    result = {
        "ok": True, "newer": True, "version": "9.9.9",
        "url": "https://github.com/MeltdownCore/weather-alert-monitor/releases",
        "release": {"assets": [
            {"name": "WeatherAlertMonitor.exe", "size": 13030051,
             "url": "https://github.com/MeltdownCore/weather-alert-monitor/releases/download/v9.9.9/WeatherAlertMonitor.exe"},
            {"name": "WeatherAlertMonitor-9.9.9-screenshots.zip", "size": 100,
             "url": "https://github.com/MeltdownCore/weather-alert-monitor/releases/download/v9.9.9/shots.zip"},
        ]},
    }
    page._show_update(result)
    page.scroll.canvas.yview_moveto(1.0)
    app.update_idletasks()
    app.update()
    time.sleep(0.3)
    ok = capture_client(app, OUT / "update_install.png")
    print("button packed:", page.install_btn.winfo_manager())
    print("note:", page.update_note.cget("text"))
    print("screenshot:", OUT / "update_install.png", ok)
    app.after(200, app.destroy)


app.after(4000, shoot)
app.mainloop()
raise SystemExit(0)
