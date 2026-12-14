"""Click the Settings update check in a real main loop and read the result."""
import json
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, ".")

from weather_monitor import config

# Pretend this is the previous release so the result also proves detection.
config.VERSION = "1.2.1"

from weather_monitor.app import WeatherApp

TMP = pathlib.Path(tempfile.gettempdir()) / "wam_update_ui"
TMP.mkdir(exist_ok=True)
SETTINGS = TMP / "settings.json"
SETTINGS.write_text(json.dumps({
    "setup_complete": True,
    "place": {"name": "Berlin", "country": "Germany", "country_code": "DE",
              "lat": 52.52, "lon": 13.405, "timezone": "auto"},
    "updates": {"check": False},
}), encoding="utf-8")

app = WeatherApp(settings_path=SETTINGS, demo=True)
for _ in range(40):
    app.update()
    if app.shell is not None:
        break
    time.sleep(0.05)
app.go_to("settings")
page = app.pages["settings"]
result = {"done": False, "note": "", "link": False, "url": None,
          "install": False, "asset": None, "after_note": False}
deadline = time.time() + 30


def poll():
    note = page.update_note.cget("text")
    if note and note != "Checking...":
        packed = page.update_link.winfo_manager() == "pack"
        page.update_idletasks()
        gap = 999
        if packed:
            gap = page.update_link.winfo_y() - (page.update_note.winfo_y()
                                                + page.update_note.winfo_height())
        result.update(done=True, note=note, link=packed,
                      url=getattr(page, "_release_url", None),
                      install=page.install_btn.winfo_manager() == "pack",
                      asset=(page._update_asset or {}).get("name"),
                      after_note=(0 <= gap <= 10))
        app.after(100, app.on_close)
        app.after(300, app.destroy)
        return
    if time.time() > deadline:
        result.update(done=False, note=note)
        app.after(100, app.on_close)
        app.after(300, app.destroy)
        return
    app.after(200, poll)


app.after(200, page._check_updates)
app.after(300, poll)
app.mainloop()
print("note:", result["note"])
print("link packed:", result["link"], "url:", result["url"])
print("install packed:", result["install"], "asset:", result["asset"])
print("link after note:", result["after_note"])
ok = (result["done"] and result["link"] and bool(result["url"])
      and result["install"] and result["asset"] and result["after_note"])
raise SystemExit(0 if ok else 1)
