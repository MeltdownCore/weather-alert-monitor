"""Check that a fresh start opens the first-run setup wizard."""
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor.app import WeatherApp
from weather_monitor.ui.screenshot import capture_client

OUT = pathlib.Path(tempfile.gettempdir()) / "wam_first_run_check"
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
SETTINGS = OUT / "settings.json"

app = WeatherApp(settings_path=SETTINGS)
app.geometry("1220x780+40+40")
state = {"welcome": False, "shell": True, "complete": True, "shot": ""}


def inspect():
    app.update_idletasks()
    app.update()
    welcome = getattr(app, "welcome", None)
    state["welcome"] = welcome is not None and bool(welcome.winfo_exists())
    state["shell"] = app.shell is not None
    state["complete"] = bool(app.settings.get("setup_complete"))
    shot = OUT / "first_run.png"
    if capture_client(app, shot):
        state["shot"] = str(shot)
    app.after(200, app.destroy)


app.after(2600, inspect)
app.mainloop()
print("welcome shown:", state["welcome"])
print("main window built:", state["shell"])
print("setup_complete:", state["complete"])
print("screenshot:", state["shot"])
ok = state["welcome"] and not state["shell"] and not state["complete"]
raise SystemExit(0 if ok else 1)
