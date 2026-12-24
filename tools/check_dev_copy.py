"""Offline checks for the Director-enabled developer copy.

No network call, real Windows toast, sound, tray icon or registry write is used.
Run with: python tools/check_dev_copy.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BASE = Path(tempfile.gettempdir()) / "wam_dev_check"
shutil.rmtree(BASE, ignore_errors=True)
DATA = BASE / "data"
DATA.mkdir(parents=True, exist_ok=True)
os.environ["WAM_DATA_DIR"] = str(DATA)

from weather_monitor import api, config, devtools, official, store as store_module, toasts, updater  # noqa: E402
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.store import Settings, load_history  # noqa: E402
from weather_monitor.ui import screenshot  # noqa: E402
from weather_monitor.ui.director import DirectorHost  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def pump(app, predicate, seconds=6.0):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        if predicate():
            return True
        time.sleep(0.04)
    app.update()
    return bool(predicate())


def widget_texts(widget):
    out = []
    try:
        text = widget.cget("text")
    except Exception:
        text = ""
    if isinstance(text, str) and text.strip():
        out.append(text)
    try:
        if widget.winfo_class() in ("Menubutton", "OptionMenu"):
            menu = widget["menu"]
            end = menu.index("end")
            if end is not None:
                for index in range(int(end) + 1):
                    try:
                        label = menu.entrycget(index, "label")
                    except Exception:
                        label = ""
                    if label:
                        out.append(str(label))
    except Exception:
        pass
    for child in widget.winfo_children():
        out.extend(widget_texts(child))
    return out


# ---------------------------------------------------------------- data folder / entry names
check("WAM_DATA_DIR selects the data folder", config.DATA_DIR == DATA, config.DATA_DIR)
env = os.environ.copy()
env.pop("WAM_DATA_DIR", None)
env["LOCALAPPDATA"] = str(BASE / "fake_local")
probe = (
    "import main_dev; from weather_monitor import config, autostart; "
    "print(config.DATA_DIR); print(autostart.TASK_NAME); print(autostart.VALUE_NAME)"
)
proc = subprocess.run([sys.executable, "-c", probe], cwd=str(ROOT), env=env,
                      capture_output=True, text=True, timeout=60)
lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
check("main_dev imports cleanly", proc.returncode == 0, proc.stderr[-300:])
check("dev copy uses its own data folder",
      len(lines) >= 1 and Path(lines[0]).resolve()
      == (BASE / "fake_local" / "WeatherAlertMonitorDev").resolve(),
      (lines[:1], str((BASE / "fake_local" / "WeatherAlertMonitorDev").resolve())))
check("dev copy uses its own autostart task and value",
      len(lines) >= 3 and lines[1] == "WeatherAlertMonitorDev"
      and lines[2] == "WeatherAlertMonitorDev", lines[1:3])
check("production autostart names are unchanged",
      __import__("weather_monitor.autostart", fromlist=["TASK_NAME"]).TASK_NAME
      != "WeatherAlertMonitorDev")
check("visible app name and version stay normal",
      config.APP_NAME == "Weather Alert Monitor" and config.VERSION == "1.5.0")
check("development spec and entry exist",
      (ROOT / "WeatherAlertMonitorDev.spec").is_file() and (ROOT / "main_dev.py").is_file())

# ---------------------------------------------------------------- generators
berlin = dict(devtools.QUICK_PLACES[0])
store = devtools.ScenarioStore(BASE / "pure_scene.json")
check("14 weather presets", len(devtools.WEATHER_PRESETS) == 14, len(devtools.WEATHER_PRESETS))
check("9 health presets", len(devtools.HEALTH_PRESETS) == 9, len(devtools.HEALTH_PRESETS))
check("12 alert templates", len(devtools.ALERT_TEMPLATES) == 12, len(devtools.ALERT_TEMPLATES))
check("template list starts with Custom", store.template_names()[0] == "Custom")

weather_ok = True
detail = ""
for name in devtools.WEATHER_PRESETS:
    store.apply_weather_preset(name)
    w = store.build_weather(berlin)
    if not (len(w["hourly"]["time"]) == 48 and len(w["minutely"]["time"]) == 8
            and len(w["daily"]["time"]) == 7 and w["utc_offset"] == 3600
            and w["current"]["temp"] == devtools.WEATHER_PRESETS[name]["temp"]):
        weather_ok = False
        detail = name
        break
check("every weather preset builds full weather data", weather_ok, detail)
check("wrong UTC offset gives a different local time zone",
      store.build_weather(dict(berlin, timezone="UTC-05:00"))["utc_offset"] == -18000)

health_ok = True
detail = ""
for name in devtools.HEALTH_PRESETS:
    store.apply_health_preset(name)
    preset = devtools.HEALTH_PRESETS[name]
    air = store.build_air(berlin)
    marine = store.build_marine(berlin)
    if preset["air_unavailable"]:
        ok = air.get("unavailable") is True and not air.get("current")
    else:
        ok = (air.get("unavailable") is False
              and air["current"]["european_aqi"] == preset["eu"]
              and len(air["hourly"]["time"]) == 72)
    if preset["wave_height"] is None:
        ok = ok and marine is None
    else:
        ok = ok and marine is not None and marine["current"]["wave_height"] == preset["wave_height"]
    if not ok:
        health_ok = False
        detail = name
        break
check("every health preset builds air, pollen and sea data", health_ok, detail)
check("confidence follows the weather scene",
      store.build_confidence(berlin)["level"] == "high"
      and store.build_climate(berlin)["temp"] == store.state["weather"]["normal_high"])

# ---------------------------------------------------------------- CRUD and persistence
store.apply_weather_preset("Thunderstorm")
store.apply_health_preset("High pollen")
for name, data in devtools.ALERT_TEMPLATES:
    store.upsert_alert(data)
check("all alert templates can be added", len(store.state["alerts"]) == 12,
      len(store.state["alerts"]))
objects = store.alert_objects()
check("alert objects keep kind and derived flag",
      len(objects) == 12
      and all(obj.derived == (raw.get("kind") == devtools.KIND_FORECAST)
              for obj, raw in zip(objects, store.state["alerts"])))
tornado = store.alert_objects()[0]
check("alert objects look like normal alerts",
      tornado.title == "Tornado Warning" and tornado.category == "tornado"
      and tornado.severity == "extreme" and tornado.source == "National Weather Service"
      and not tornado.derived)
first_id = store.state["alerts"][0]["id"]
check("scene alert ids use the scene prefix", first_id.startswith("scene-"), first_id)
updated = store.upsert_alert(dict(store.template("Tornado Warning"), title="Tornado Warning 2"),
                             editing_id=first_id)
check("update keeps the alert id and changes the title",
      updated["id"] == first_id and store.get_alert(first_id)["title"] == "Tornado Warning 2")
check("remove deletes one alert", store.remove_alert(first_id) and len(store.state["alerts"]) == 11)
reloaded = devtools.ScenarioStore(BASE / "pure_scene.json")
check("scene and alerts are saved to disk",
      reloaded.state["weather_preset"] == "Thunderstorm"
      and reloaded.state["health_preset"] == "High pollen"
      and len(reloaded.state["alerts"]) == 11)
reloaded.clear_alerts()
check("clear alerts empties the scene", reloaded.state["alerts"] == [])

# ---------------------------------------------------------------- combined alerts
cstore = devtools.ScenarioStore(BASE / "combined_scene.json")
cstore.apply_weather_preset("Thunderstorm")
cstore.apply_health_preset("Clean air")
key = Settings.place_key(berlin)
weather = cstore.build_weather(berlin)
other_key = "48.857,2.352"
check("forecast alerts are off by default",
      devtools.build_combined_alerts(weather, berlin, store=cstore, active_key=key) == [])
scene_raw = cstore.upsert_alert(cstore.template("Flash Flood Warning"))
scene_id = scene_raw["id"]
got = devtools.build_combined_alerts(weather, berlin, store=cstore, active_key=key)
check("scene alert appears at the active place",
      len(got) == 1 and got[0].title == "Flash Flood Warning" and got[0].source
      == "National Weather Service" and not got[0].derived, [a.title for a in got])
check("scene alert is hidden at another place",
      devtools.build_combined_alerts(weather, berlin, store=cstore, active_key=other_key) == [])
cstore.state["forecast_alerts"] = True
with_forecast = devtools.build_combined_alerts(weather, berlin, store=cstore, active_key=key)
check("forecast toggle adds alerts from the weather scene",
      any(a.derived for a in with_forecast) and any(a.title == "Flash Flood Warning" for a in with_forecast),
      [a.title for a in with_forecast])
check("forecast alerts are hidden for another place",
      devtools.build_combined_alerts(weather, berlin, store=cstore, active_key=other_key) == [])
cstore.state["forecast_alerts"] = False
check("scene alerts are returned for every place when no active key is given",
      len(devtools.build_combined_alerts(weather, dict(berlin, lat=1, lon=1), store=cstore)) == 1)

# ---------------------------------------------------------------- install patches
saved_register = toasts.register
devtools.install(cstore)
check("weather source is replaced",
      api.fetch_weather(berlin["lat"], berlin["lon"])["current"]["temp"] == 24)
check("official feed fetches are empty", official.fetch_for_place(berlin) == [])
res = updater.check()
check("update check always reports the current version",
      res.get("ok") is True and res.get("newer") is False and res.get("version") == config.VERSION, res)
check("toast registration is replaced", toasts.register is devtools._register_toast_only)
check("dev toast links use the wamdev scheme",
      devtools.dev_link("wam://alerts") == "wamdev://alerts"
      and devtools.dev_link("wam://radar") == "wamdev://radar"
      and devtools.dev_link("https://example.com") == "https://example.com")
check("dev toast actions use the wamdev scheme",
      "wamdev://alerts" in toasts._ACTIONS and "wamdev://radar" in toasts._ACTIONS
      and "wamdev://snooze" in toasts._ACTIONS and "wam://" not in toasts._ACTIONS)
recorded_toast = {}
original_show = devtools._ORIGINAL_SHOW
try:
    devtools._ORIGINAL_SHOW = lambda app_id, title, body, link, duration, actions=False: (
        recorded_toast.update(app_id=app_id, link=link, actions=actions) or (True, "ok"))
    toast_ok, _toast_detail = toasts.show_toast_result("Title", "Body", link="wam://alerts", actions=True)
finally:
    devtools._ORIGINAL_SHOW = original_show
check("dev toast click link is rewritten before Windows sees it",
      toast_ok and recorded_toast.get("link") == "wamdev://alerts"
      and recorded_toast.get("actions") is True, recorded_toast)
cov = official.coverage(berlin)
check("official coverage names feeds for custom official alerts",
      "nws" in cov.get("feed_ids", []) and "National Weather Service" in cov.get("feeds", []), cov)
check("production updater check function is untouched", updater.check is devtools._dev_check)
devtools_install = True
# Do not write to the real HKCU registry or start tray/sound/network side effects in this check.
toasts.register = lambda: False

# ---------------------------------------------------------------- delivery reset
settings = Settings(BASE / "reset_settings.json")
settings.set("seen_alerts", {"a|k": 1})
settings.set("alert_cooldowns", {"k|wind": 1})
settings.set("dismissed_alerts", {"a|k": 1})
settings.set("snooze_until", time.time() + 3600)
config.ALERT_LOG.write_text('[{"id": "x", "t": 1}]', encoding="utf-8")
config.NOTIFY_LOG.write_text('[{"id": "x", "t": 1}]', encoding="utf-8")
config.DIARY_FILE.write_text("{}", encoding="utf-8")
devtools.reset_delivery(settings, clear_files=True)
check("delivery reset clears seen, cooldown, dismissed and snooze",
      settings.get("seen_alerts") == {} and settings.get("alert_cooldowns") == {}
      and settings.get("dismissed_alerts") == {} and settings.get("snooze_until") == 0)
check("delivery reset clears history, notification log and diary",
      not config.ALERT_LOG.exists() and not config.NOTIFY_LOG.exists()
      and not config.DIARY_FILE.exists())

# ---------------------------------------------------------------- UI and Director
SHOTS = BASE / "shots"
SHOTS.mkdir(parents=True, exist_ok=True)
ui_store = devtools.ScenarioStore(DATA / "director_scene.json")
devtools.install(ui_store)
toasts.register = lambda: False
ui_settings = BASE / "ui_settings.json"
ui_settings.write_text(json.dumps({
    "setup_complete": False, "last_seen_version": config.VERSION,
    "sound_enabled": False, "notifications": True,
    "voice": {"enabled": False, "extreme_only": False, "rate": 0},
    "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00", "allow_extreme": True},
    "theme": "graphite",
}, indent=2), encoding="utf-8")

toast_calls = []


def fake_show_alert_toast(title, body, severity="moderate"):
    toast_calls.append((title, body, severity))
    return True, "WAM-TOAST-OK"


with patch.object(WeatherApp, "_start_tray", lambda self: None), \
     patch.object(toasts, "set_process_aumid", lambda: None), \
     patch.object(toasts, "set_dark_title_bar", lambda *a, **k: None), \
     patch.object(toasts, "flash_window", lambda *a, **k: True), \
     patch.object(toasts, "show_toast", lambda *a, **k: (True, "ok")), \
     patch.object(toasts, "show_alert_toast", side_effect=fake_show_alert_toast), \
     patch.object(WeatherApp, "play_alert_sound", lambda self, *a, **k: None), \
     patch.object(WeatherApp, "_speak_alerts", lambda self, *a, **k: None):
    app = WeatherApp(settings_path=ui_settings)
    ui_store.bind_app(app)
    app.update()
    check("main window keeps its normal title", app.title() == "Weather Alert Monitor 1.5.0", app.title())
    check("first run starts on the normal welcome screen",
          getattr(app, "welcome", None) is not None and app.shell is None)
    host = DirectorHost(app, ui_store)
    app._director_host = host
    win = host.open()
    app.update()
    check("Director opens as a separate window with a plain title",
          isinstance(win, object) and win.winfo_toplevel() is win and win.title() == "Director",
          win.title())
    check("Director has the four tabs", [k for k, _t in win.TABS] == ["weather", "health", "alerts", "place"])
    text_blob = "\n".join(widget_texts(win) + [win.title()])
    bad = sorted(set(m.group(0).lower() for m in re.finditer(
        r"\b(tests?|testing|demos?|demonstration|developer|dev|simulat\w*|sandbox|mock|fake|dummy)\b",
        text_blob, re.IGNORECASE)))
    check("Director visible text has no test, demo or developer wording", not bad, bad)
    check("hotkey hint is shown", "Ctrl+Shift+D" in text_blob)

    win._set_place(dict(devtools.QUICK_PLACES[0]))
    pump(app, lambda: app.weather is not None and app.shell is not None, 5)
    check("Place tab finishes first-run setup and applies the scene",
          getattr(app, "welcome", None) is None and app.shell is not None
          and app.settings.place.get("name") == "Berlin"
          and len(app.settings.watch_places()) == 1
          and (app.weather or {}).get("current", {}).get("temp") == 21,
          (app.settings.place.get("name"), (app.weather or {}).get("current", {}).get("temp")))
    check("main window title remains normal after setup",
          app.title() == "Weather Alert Monitor 1.5.0", app.title())

    # Weather tab
    win._show_tab("weather")
    win._on_weather_preset("Thunderstorm")
    app.update()
    check("weather preset changes the live app weather",
          ui_store.state["weather_preset"] == "Thunderstorm"
          and (app.weather or {}).get("current", {}).get("code") == 96
          and app.place_data.get(key, {}).get("weather", {}).get("current", {}).get("temp") == 24)
    check("a scene change does not pop a scene alert", not toast_calls, toast_calls)
    win.w_vars["temp"].set("31")
    win.w_vars["high"].set("36")
    win.w_vars["low"].set("24")
    win.cond_var.set("Thunderstorm")
    win.day_var.set(True)
    win.forecast_var.set(False)
    win._apply_weather()
    app.update()
    check("weather fields are applied to the scene",
          ui_store.state["weather"]["temp"] == 31 and app.weather["current"]["temp"] == 31
          and app.weather["daily"]["tmax"][0] == 36 and app.weather["daily"]["tmin"][0] == 24)
    check("manual weather apply confirms success",
          win.status_label.cget("text") == "Scene applied.", win.status_label.cget("text"))
    before_bad = ui_store.state["weather"]["temp"]
    win.w_vars["temp"].set("abc")
    bad_weather = win._apply_weather()
    check("bad weather number is rejected with a message",
          bad_weather is False and ui_store.state["weather"]["temp"] == before_bad
          and "Check the number: Temperature °C." in win.status_label.cget("text"),
          (bad_weather, ui_store.state["weather"]["temp"], win.status_label.cget("text")))
    win.w_vars["temp"].set("31")
    win._apply_weather()

    # Keep a clean Thunderstorm preset for screenshots and alert tests.
    win._on_weather_preset("Thunderstorm")
    app.update()
    win.update_idletasks()
    win.update()
    time.sleep(0.15)
    win.update()
    ok = screenshot.capture_client(win, SHOTS / "director_weather.png")
    check("Director weather screenshot is captured", ok and (SHOTS / "director_weather.png").stat().st_size > 1000)

    # Health tab
    win._show_tab("health")
    win._on_health_preset("Rough sea")
    app.update()
    active_data = app.place_data.get(key, {})
    check("health preset changes air and sea data in the app",
          ui_store.state["health_preset"] == "Rough sea"
          and active_data.get("marine", {}).get("current", {}).get("wave_height") == 3.4
          and active_data.get("air", {}).get("current", {}).get("european_aqi") == 30,
          (active_data.get("marine"), (active_data.get("air") or {}).get("current")))
    win._on_health_preset("No air data")
    app.update()
    active_data = app.place_data.get(key, {})
    check("air data can be hidden",
          ui_store.state["health"]["air_unavailable"] is True
          and (active_data.get("air") or {}).get("unavailable") is True)
    win._on_health_preset("Rough sea")
    app.update()
    win.update_idletasks()
    win.update()
    time.sleep(0.15)
    win.update()
    ok = screenshot.capture_client(win, SHOTS / "director_health.png")
    check("Director health screenshot is captured", ok and (SHOTS / "director_health.png").stat().st_size > 1000)
    before_eu = ui_store.state["health"]["eu"]
    win.h_vars["eu"].set("xyz")
    bad_health = win._apply_health()
    check("bad health number is rejected with a message",
          bad_health is False and ui_store.state["health"]["eu"] == before_eu
          and "Check the number: EU AQI." in win.status_label.cget("text"),
          (bad_health, ui_store.state["health"]["eu"], win.status_label.cget("text")))
    win.h_vars["eu"].set("30")
    win.h_vars["grass"].set("")
    ok_health = win._apply_health()
    check("blank pollen hides that reading and Apply confirms success",
          ok_health is True and ui_store.state["health"]["grass"] is None
          and win.status_label.cget("text") == "Health data applied.",
          (ok_health, ui_store.state["health"].get("grass"), win.status_label.cget("text")))
    win._on_health_preset("Rough sea")
    app.update()

    # Alerts tab: template, save and notify, notify again, silent add, remove, clear
    win._show_tab("alerts")
    win.template_var.set("Tornado Warning")
    app.update()
    check("template fills the alert builder",
          win.title_var.get() == "Tornado Warning" and win.severity_var.get() == "Extreme"
          and win.category_var.get() == "Tornado"
          and win.source_var.get() == "National Weather Service"
          and "tornado" in win._get_text(win.desc_text).lower(),
          (win.title_var.get(), win.severity_var.get(), win.category_var.get()))
    win.notify_var.set(True)
    win._save_alert()
    toast_id = ui_store.state["alerts"][0]["id"]
    sig = f"{toast_id}|{key}"
    pump(app, lambda: len(app._pending_toasts) == 0 and len(toast_calls) >= 1, 5)
    app_alert = next((a for a in app.alerts if a.title == "Tornado Warning"), None)
    check("Save with notification adds the alert to the app",
          app_alert is not None and app_alert.id == sig and app_alert.category == "tornado"
          and app_alert.severity == "extreme", app_alert)
    onset_text = ui_store.state["alerts"][0]["onset"]
    place_local = devtools.place_offset(app.settings.place)[1]
    onset_dt = datetime.fromisoformat(onset_text)
    check("new alert times use the selected place's local time",
          abs((onset_dt - place_local.replace(second=0, microsecond=0)).total_seconds()) <= 90,
          (onset_text, place_local.isoformat(timespec="seconds")))
    check("Save with notification shows the overlay", app.overlay is not None and app.overlay.visible)
    check("Save with notification sends one popup", len(toast_calls) == 1 and "Tornado Warning" in toast_calls[0][0],
          toast_calls)
    check("Save with notification records the alert as seen", app.settings.was_seen(sig))
    check("Save with notification adds history", len(load_history()) >= 1)
    win.update_idletasks()
    win.update()
    time.sleep(0.15)
    win.update()
    ok = screenshot.capture_client(win, SHOTS / "director_alerts.png")
    check("Director alerts screenshot is captured", ok and (SHOTS / "director_alerts.png").stat().st_size > 1000)
    win._trigger_alert(toast_id)
    pump(app, lambda: len(app._pending_toasts) == 0 and len(toast_calls) >= 2, 5)
    check("Notify sends the alert again", len(toast_calls) == 2 and app.overlay.visible,
          (len(toast_calls), app.overlay.visible))
    win.template_var.set("Flash Flood Warning")
    win.template_var.set("Air Quality Alert")
    win.notify_var.set(False)
    before_calls = len(toast_calls)
    win._save_alert()
    pump(app, lambda: len(app._pending_toasts) == 0, 2)
    check("Save without notification adds the alert silently",
          len(ui_store.state["alerts"]) == 2 and len(toast_calls) == before_calls
          and any(a.title == "Air quality: unhealthy" for a in app.alerts),
          (len(ui_store.state["alerts"]), len(toast_calls), [a.title for a in app.alerts]))
    air_id = next(a["id"] for a in ui_store.state["alerts"] if a["title"] == "Air quality: unhealthy")
    win._remove_alert(air_id)
    app.update()
    check("Remove deletes the alert from the scene and app",
          len(ui_store.state["alerts"]) == 1
          and not any(a.title == "Air quality: unhealthy" for a in app.alerts))
    win._reset_delivery()
    app.update()
    check("Reset delivery clears saved delivery files and seen marks",
          app.settings.get("seen_alerts") == {} and not config.ALERT_LOG.exists()
          and not config.NOTIFY_LOG.exists())
    win._clear_alerts()
    app.update()
    check("Clear scene alerts removes every scene alert",
          ui_store.state["alerts"] == [] and app.alerts == [])

    # Forecast alerts from weather toggle
    win._show_tab("weather")
    win.forecast_var.set(True)
    win._apply_weather()
    app.update()
    derived = [a for a in app.alerts if a.derived]
    check("forecast toggle shows alerts from the weather scene",
          any(a.title == "Severe Thunderstorm Warning" for a in derived)
          or any("Thunderstorm" in a.title for a in derived), [a.title for a in app.alerts])
    toast_calls.clear()
    win.forecast_var.set(False)
    win._apply_weather()
    app.update()
    check("forecast toggle off hides forecast alerts again",
          app.alerts == [] and app.overlay is not None and not app.overlay.visible,
          ([a.title for a in app.alerts], getattr(app.overlay, "visible", None)))

    # Place tab: quick place and custom place
    win._show_tab("place")
    win._set_place(dict(devtools.QUICK_PLACES[3]))
    pump(app, lambda: app.settings.place.get("name") == "Miami" and app.weather is not None, 4)
    check("quick place switches the place and its time zone",
          app.settings.place.get("name") == "Miami"
          and app.settings.place.get("timezone") == "UTC-05:00"
          and (app.weather or {}).get("utc_offset") == -18000
          and len(app.settings.watch_places()) == 1,
          (app.settings.place, (app.weather or {}).get("utc_offset")))
    win._set_place(dict(devtools.QUICK_PLACES[2]))
    pump(app, lambda: app.settings.place.get("name") == "New York" and app.weather is not None, 4)
    check("a second quick place replaces the earlier one",
          len(app.settings.watch_places()) == 1
          and app.settings.place.get("name") == "New York"
          and (app.weather or {}).get("utc_offset") == -18000,
          (app.settings.watch_places(), (app.weather or {}).get("utc_offset")))
    win.p_name_var.set("Lisbon")
    win.p_region_var.set("Lisbon")
    win.p_country_var.set("Portugal")
    win.p_code_var.set("pt")
    win.p_lat_var.set("38.7223")
    win.p_lon_var.set("-9.1393")
    win.p_offset_var.set("0")
    win._set_custom_place()
    pump(app, lambda: app.settings.place.get("name") == "Lisbon" and app.weather is not None, 4)
    check("custom place saves coordinates and UTC offset",
          app.settings.place.get("name") == "Lisbon"
          and app.settings.place.get("timezone") == "UTC+00:00"
          and app.settings.place.get("country_code") == "PT"
          and (app.weather or {}).get("utc_offset") == 0, app.settings.place)
    before = dict(app.settings.place)
    win.p_lat_var.set("200")
    win._set_custom_place()
    check("custom place rejects an invalid latitude", app.settings.place == before)
    win.update_idletasks()
    win.update()
    time.sleep(0.15)
    win.update()
    ok = screenshot.capture_client(win, SHOTS / "director_place.png")
    check("Director place screenshot is captured", ok and (SHOTS / "director_place.png").stat().st_size > 1000)

    # Main app page with the scene applied
    win.p_lat_var.set("52.52")
    win.p_lon_var.set("13.405")
    win.p_name_var.set("Berlin")
    win.p_region_var.set("Berlin")
    win.p_country_var.set("Germany")
    win.p_code_var.set("DE")
    win.p_offset_var.set("1")
    win._set_custom_place()
    win._on_weather_preset("Thunderstorm")
    win._on_health_preset("Rough sea")
    check("Director keeps one watched place after several place changes",
          len(app.settings.watch_places()) == 1 and app.settings.place.get("name") == "Berlin",
          app.settings.watch_places())
    check("header shows the single scene place",
          app.place_count.cget("text") == "" and "Berlin" in app.place_label.cget("text"),
          (app.place_count.cget("text"), app.place_label.cget("text")))
    win._show_tab("weather")
    win.forecast_var.set(True)
    win._apply_weather()
    app.update()
    after_titles = [a.title for a in app.alerts if a.derived]
    check("forecast alerts do not duplicate across earlier places",
          bool(after_titles) and len(after_titles) == len(set(after_titles)), after_titles)
    win.forecast_var.set(False)
    win._apply_weather()
    app.update()
    app.go_to("dashboard", animate=False)
    pump(app, lambda: app.current_page == "dashboard" and app.weather is not None, 4)
    app.update_idletasks()
    app.update()
    time.sleep(0.2)
    app.update()
    ok = screenshot.capture_client(app, SHOTS / "main_dashboard.png")
    check("main dashboard screenshot is captured", ok and (SHOTS / "main_dashboard.png").stat().st_size > 1000)
    main_blob = "\n".join(widget_texts(app) + [app.title()])
    bad_main = sorted(set(m.group(0).lower() for m in re.finditer(
        r"\b(developer|sandbox|simulated|simulation)\b", main_blob, re.IGNORECASE)))
    check("main window has no developer wording", not bad_main, bad_main)
    host.toggle()
    app.update()
    check("hotkey toggle closes the Director window", host.window is None)
    host.toggle()
    app.update()
    check("hotkey toggle opens the Director window again", host.window is not None)
    hotkey_ok = True
    try:
        app.bind_all("<Control-Shift-D>", lambda e: None)
        app.bind_all("<Control-Shift-d>", lambda e: None)
    except Exception as exc:
        hotkey_ok = False
        detail = str(exc)
    else:
        detail = ""
    check("Director hotkey sequences are valid Tk bindings", hotkey_ok, detail)
    app.destroy()

# ---------------------------------------------------------------- developer entry point
import main_dev  # noqa: E402
from types import SimpleNamespace  # noqa: E402

check("wamdev links are parsed by the developer copy",
      main_dev._uri_kind("wamdev://radar") == "radar"
      and main_dev._uri_kind("wamdev:alerts") == "alerts"
      and main_dev._uri_kind("wam://health") == "health"
      and main_dev._uri_kind("https://example.com") == "")

seen = {}


class FakeApp:
    def __init__(self, settings_path=None, demo=False):
        seen["created"] = True
        seen["settings_path"] = settings_path
        seen.setdefault("binds", [])
        seen.setdefault("afters", [])

    def bind_all(self, sequence, callback):
        seen["binds"].append(sequence)

    def after(self, ms, callback):
        seen["afters"].append(ms)

    def go_to(self, page):
        seen["page"] = page

    def mainloop(self):
        seen["loop"] = True


def fake_store():
    return SimpleNamespace(bind_app=lambda app: seen.setdefault("bound", app))


with patch.object(main_dev.commands, "claim_single_instance", return_value=True), \
     patch.object(main_dev.commands, "queue_command") as queued, \
     patch.object(main_dev.toasts, "dpi_aware", lambda: None), \
     patch.object(main_dev.toasts, "set_process_aumid", lambda: None), \
     patch.object(main_dev.devtools, "ScenarioStore", fake_store), \
     patch.object(main_dev.devtools, "install", lambda s: None), \
     patch.object(main_dev.entry, "_apply_icon", lambda app: None), \
     patch("weather_monitor.app.WeatherApp", FakeApp), \
     patch.object(sys, "argv", ["main_dev.py"]):
    code = main_dev.main()
check("main_dev starts the app with the appended Director window",
      code == 0 and seen.get("created") and seen.get("loop") and "bound" in seen
      and seen.get("afters") == [350]
      and {"<Control-Shift-D>", "<Control-Shift-d>"} <= set(seen.get("binds", [])), seen)
check("main_dev does not queue a command on a first start", not queued.called)

seen.clear()
with patch.object(main_dev.commands, "claim_single_instance", return_value=False), \
     patch.object(main_dev.commands, "queue_command") as queued, \
     patch.object(main_dev.toasts, "dpi_aware", lambda: None), \
     patch.object(main_dev.devtools, "ScenarioStore", fake_store), \
     patch.object(main_dev.devtools, "install", lambda s: None), \
     patch("weather_monitor.app.WeatherApp", FakeApp), \
     patch.object(sys, "argv", ["main_dev.py"]):
    code = main_dev.main()
check("a second developer-copy start asks the running copy to open",
      code == 0 and queued.call_args is not None and queued.call_args.args == ("open",)
      and not seen.get("created"), (code, queued.call_args))

seen.clear()
with patch.object(main_dev.commands, "claim_single_instance", return_value=True), \
     patch.object(main_dev.commands, "parse_uri", return_value="alerts") as parse_uri, \
     patch.object(main_dev.commands, "queue_command") as queued, \
     patch.object(main_dev.toasts, "dpi_aware", lambda: None), \
     patch.object(main_dev.toasts, "set_process_aumid", lambda: None), \
     patch.object(main_dev.devtools, "ScenarioStore", fake_store), \
     patch.object(main_dev.devtools, "install", lambda s: None), \
     patch.object(main_dev.entry, "_apply_icon", lambda app: None), \
     patch("weather_monitor.app.WeatherApp", FakeApp), \
     patch.object(sys, "argv", ["main_dev.py", "--no-director", "wam://alerts"]):
    code = main_dev.main()
check("wam:// links reach the running developer copy",
      code == 0 and parse_uri.called and queued.call_args is not None
      and queued.call_args.args == ("alerts",), queued.call_args)
check("a cold wam:// start opens the app without auto-opening Director",
      code == 0 and seen.get("created") and seen.get("loop") and 350 not in seen.get("afters", []),
      seen.get("afters"))

seen.clear()
with patch.object(main_dev.commands, "claim_single_instance", return_value=True), \
     patch.object(main_dev.commands, "queue_command") as queued, \
     patch.object(main_dev.toasts, "dpi_aware", lambda: None), \
     patch.object(main_dev.toasts, "set_process_aumid", lambda: None), \
     patch.object(main_dev.devtools, "ScenarioStore", fake_store), \
     patch.object(main_dev.devtools, "install", lambda s: None), \
     patch.object(main_dev.entry, "_apply_icon", lambda app: None), \
     patch("weather_monitor.app.WeatherApp", FakeApp), \
     patch.object(sys, "argv", ["main_dev.py", "wamdev://radar"]):
    code = main_dev.main()
check("wamdev:// links from dev toasts open the right page",
      code == 0 and queued.call_args is not None and queued.call_args.args == ("radar",)
      and seen.get("loop"), queued.call_args)

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
