"""Focused checks for fail-safe delivery, missed alerts and delayed alerts.

Run with: python tools/check_130_delivery.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

base = Path(tempfile.gettempdir()) / "wam_delivery_appdata"
base.mkdir(parents=True, exist_ok=True)
os.environ["LOCALAPPDATA"] = str(base)

from weather_monitor import config  # noqa: E402
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.store import load_history, load_notification_log  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""))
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


for path in (config.ALERT_STATE, config.NOTIFY_LOG, config.ALERT_LOG, config.DIARY_FILE):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass

settings_path = Path(tempfile.gettempdir()) / "wam_delivery_settings.json"
place = {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
         "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "Europe/Berlin"}
settings_path.write_text(json.dumps({
    "setup_complete": True, "last_seen_version": config.VERSION,
    "place": place, "places": [place],
    "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
    "notifications": True, "notify_min_severity": "minor", "notify_cooldown_minutes": 30,
    "notify_official": True, "notify_derived": True, "notify_types": {},
    "mutes": {}, "snooze_until": 0, "alert_cooldowns": {}, "seen_alerts": {},
    "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00", "allow_extreme": True},
}, indent=2), encoding="utf-8")

app = WeatherApp(settings_path=settings_path, demo=True)
app.update_idletasks()
app.update()
time.sleep(0.3)
app.update()
app._toast_retry_delays = (0.12, 0.25)
key = app.settings.place_key(place)


def make_alert(alert_id, category, severity="moderate"):
    alert = Alert(id=f"{alert_id}|{key}", title=f"Alert {alert_id}", category=category,
                  severity=severity, derived=True, place="Berlin",
                  headline="Headline", instruction="Handlungsempfehlungen:\nStay inside.")
    alert.extra["place_key"] = key
    return alert


# 1. Three fresh alerts go out as one toast. Seen/history only change after Windows accepts.
app.alerts = [make_alert("g1", "wind"), make_alert("g2", "rain"), make_alert("g3", "snow")]
toast_calls = []


def ok_toast(title, body, severity="moderate"):
    toast_calls.append((title, body, severity))
    return True, "WAM-TOAST-OK"


with patch("weather_monitor.app.toasts.show_alert_toast", side_effect=ok_toast), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None), \
     patch.object(app, "_speak_alerts", return_value=None):
    app._handle_notifications()
    check("fresh alerts wait as pending", len(app._pending_toasts) == 3, len(app._pending_toasts))
    check("alerts are not marked seen before the result",
          not any(app.settings.was_seen(a.signature()) for a in app.alerts))
    delivered = pump(app, lambda: not app._pending_toasts)
check("delivery result is handled", delivered)
check("three alerts make one grouped toast", len(toast_calls) == 1, toast_calls)
check("grouped toast shows the count", toast_calls and toast_calls[0][0].startswith("3 weather alerts"),
      toast_calls[0][0] if toast_calls else "")
check("accepted alerts are marked seen",
      all(app.settings.was_seen(a.signature()) for a in app.alerts))
rows = [r for r in load_history(30) if str(r.get("id") or "").startswith("g")]
check("accepted alerts go to history", len(rows) == 3, len(rows))
log = {r.get("id"): r for r in load_notification_log(30)}
check("accepted alerts log as sent",
      all(log.get(f"g{i}|{key}", {}).get("reason") == "sent" for i in (1, 2, 3)), log)

# 2. Windows rejects the toast three times: alerts stay unseen, log says failed, retry waits 15 min.
app.alerts = [make_alert("f1", "flood", "severe"), make_alert("f2", "heat")]
app.settings.set("alert_cooldowns", {})
app.settings.set("seen_alerts", {})
toast_calls.clear()
tries = {"n": 0}


def bad_toast(title, body, severity="moderate"):
    tries["n"] += 1
    return False, "blocked by policy"


with patch("weather_monitor.app.toasts.show_alert_toast", side_effect=bad_toast), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None), \
     patch.object(app, "_speak_alerts", return_value=None):
    app._handle_notifications()
    finished = pump(app, lambda: not app._pending_toasts and not app._retry_job, seconds=8.0)
check("all retries finish", finished and tries["n"] == 3, tries)
check("failed alerts stay unseen",
      not app.settings.was_seen("f1|" + key) and not app.settings.was_seen("f2|" + key))
log = {r.get("id"): r for r in load_notification_log(30)}
failed = log.get("f1|" + key) or {}
check("failed delivery is logged as failed", failed.get("reason") == "failed", failed)
check("failed delivery keeps the Windows error", "blocked by policy" in str(failed.get("error") or ""), failed)
check("failed alerts are backed off for 15 min",
      app._failed_until.get("f1|" + key, 0) > time.time() + 600)
check("failed alerts are not in history",
      not any(str(r.get("id") or "").startswith("f") for r in load_history(30)))

# 2b. Another alert can send while the failed one waits; its log must stay failed.
app.alerts = [make_alert("f1", "flood", "severe"), make_alert("f2", "heat"),
              make_alert("h1", "wind", "severe")]
app.settings.set("alert_cooldowns", {})
toast_calls.clear()
with patch("weather_monitor.app.toasts.show_alert_toast", side_effect=ok_toast), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None), \
     patch.object(app, "_speak_alerts", return_value=None):
    app._handle_notifications()
    delivered = pump(app, lambda: not app._pending_toasts and not app._retry_job)
log = {r.get("id"): r for r in load_notification_log(30)}
check("other alert sends during backoff", delivered and len(toast_calls) == 1, toast_calls)
check("backed-off alert stays failed after another success",
      log.get("f1|" + key, {}).get("reason") == "failed"
      and "blocked by policy" in str(log.get("f1|" + key, {}).get("error") or ""),
      log.get("f1|" + key))
check("new alert in the same check logs sent", log.get("h1|" + key, {}).get("reason") == "sent",
      log.get("h1|" + key))

# 3. The next check after the backoff sends the alert and clears the failure.
app._failed_until.clear()
toast_calls.clear()
with patch("weather_monitor.app.toasts.show_alert_toast", side_effect=ok_toast), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None), \
     patch.object(app, "_speak_alerts", return_value=None):
    app._handle_notifications()
    delivered = pump(app, lambda: not app._pending_toasts)
check("retry after backoff succeeds", delivered and len(toast_calls) == 1, toast_calls)
check("succeeded alert is now seen", app.settings.was_seen("f1|" + key))
log = {r.get("id"): r for r in load_notification_log(30)}
check("log changes from failed to sent", log.get("f1|" + key, {}).get("reason") == "sent", log.get("f1|" + key))

# 4. An alert that ends while a retry waits is dropped and never pops up later.
app.settings.set("seen_alerts", {})
app.alerts = [make_alert("x1", "fog")]
with patch("weather_monitor.app.toasts.show_alert_toast", side_effect=bad_toast), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None), \
     patch.object(app, "_speak_alerts", return_value=None):
    app._handle_notifications()
    check("failing alert is pending", "x1|" + key in app._pending_toasts)
    app.alerts = []
    app._handle_notifications()
    check("ended alert is removed from pending", "x1|" + key not in app._pending_toasts)
    app.update()
app._clear_pending_toasts()

# 4b. An offline cached check must not erase catch-up state.
app._clear_pending_toasts()
app.settings.set("notifications", False)
weather = {"current": {"temp": 5, "time": "2026-12-15T10:00"}, "hourly": {"time": []},
           "daily": {"time": ["2026-12-15"], "tmax": [5], "tmin": [1], "precip_sum": [0],
                     "code": [2]}, "utc_offset": 3600}
old_row = {"id": "old1|" + key, "title": "Old storm", "severity": "severe",
           "source": "Forecast analysis", "place": "Berlin", "category": "wind"}
app._previous_alerts = [old_row]
app._away_since = time.time() - 3600
app._write_alert_state([])
before_state = config.ALERT_STATE.read_text(encoding="utf-8")
app.cache.write({"weather": weather, "saved": time.time(), "place": key})
offline_active = {"weather": None, "nws": [], "gdacs": [], "spc": None, "eccc": [],
                  "regional": [], "coverage": {"official": False, "feeds": [], "feed_ids": []},
                  "air": None, "marine": None, "confidence": None}
app.next_refresh_at = time.time() + 600
app._apply_data({"active": offline_active, "others": {}, "error": "no network"})
check("offline cached check keeps status offline", app.status == "offline", app.status)
check("offline cached check keeps the away marker", app._away_since > 0, app._away_since)
check("offline cached check keeps previous alerts",
      bool(app._previous_alerts) and app._previous_alerts[0].get("id") == "old1|" + key,
      app._previous_alerts)
check("offline cached check does not rewrite alert state",
      config.ALERT_STATE.read_text(encoding="utf-8") == before_state)

# 5. Wake/restart gap: an alert that ended is recorded as missed; a new alert is marked delayed.
app.settings.set("notifications", False)
app.settings.set("alert_cooldowns", {})
app.settings.set("seen_alerts", {})
app._previous_alerts = [old_row]
app._away_since = time.time() - 3600
app.settings.set("seen_alerts", {"old1|" + key: int(time.time())})
payload = {"active": {"weather": weather, "nws": [], "gdacs": [], "spc": None, "eccc": [],
                      "regional": [], "coverage": {"official": False, "feeds": []},
                      "air": None, "marine": None, "confidence": None},
           "others": {}, "error": ""}
app._apply_data(payload)
rows = load_history(40)
missed = [r for r in rows if r.get("id") == "old1|" + key and r.get("missed")]
check("ended alert is recorded as missed", len(missed) == 1, rows[:3])
check("missed record keeps the time away", missed and 3500 <= int(missed[0].get("away_seconds") or 0) <= 3700,
      missed[0] if missed else {})
check("gap is cleared after the check", app._away_since == 0.0)

# New alert after a gap is marked delayed.
app._previous_alerts = []
app._away_since = time.time() - 1800
nws_alert = {"id": "nws-gap", "event": "Flood Warning", "severity": "Severe",
             "headline": "Flooding", "description": "Water rises.", "url": "https://weather.gov"}
payload["active"]["nws"] = [nws_alert]
app._apply_data(payload)
gap_alerts = [a for a in app.alerts if a.id.startswith("nws-gap")]
check("new alert after a gap exists", len(gap_alerts) == 1, [a.id for a in app.alerts])
check("new alert after a gap is marked delayed",
      gap_alerts and gap_alerts[0].extra.get("delayed") is True
      and 1700 <= int(gap_alerts[0].extra.get("delay_seconds") or 0) <= 1900,
      gap_alerts[0].extra if gap_alerts else {})
check("last check time is saved", app.last_check_at > time.time() - 30 and app._checked_text() != "")

# 6. State file survives a restart.
state = json.loads(config.ALERT_STATE.read_text(encoding="utf-8"))
check("alert state file has the active alerts",
      state.get("place_key") == key and any(str(r.get("id", "")).startswith("nws-gap")
                                             for r in state.get("alerts") or []), state)

app.destroy()
print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
