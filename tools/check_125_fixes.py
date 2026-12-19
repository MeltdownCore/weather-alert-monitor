"""Focused checks for the 1.2.5 audit fixes.

Run with: python tools/check_125_fixes.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

base = Path(tempfile.gettempdir()) / "wam_fix_appdata"
base.mkdir(parents=True, exist_ok=True)
os.environ["LOCALAPPDATA"] = str(base)

from weather_monitor import config, voice  # noqa: E402
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.store import load_notification_log  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not ok:
        failures.append(name)


settings_path = Path(tempfile.gettempdir()) / "wam_fix_settings.json"
settings_path.write_text(json.dumps({
    "setup_complete": True,
    "last_seen_version": config.VERSION,
    "place": {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
              "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "Europe/Berlin"},
    "places": [
        {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
         "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "Europe/Berlin"},
        {"name": "Paris", "admin1": "Ile-de-France", "country": "France",
         "country_code": "FR", "lat": 48.8566, "lon": 2.3522, "timezone": ""},
    ],
    "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
    "voice": {"enabled": True, "extreme_only": True, "rate": 0},
}, indent=2), encoding="utf-8")

app = WeatherApp(settings_path=settings_path, demo=True)
# Keep the demo refresh from replacing the test alerts during the checks.
app.paused = True
app.update_idletasks()
app.update()
time.sleep(0.5)
app.update()

# 1. GDACS circle without any NWS warning.
app.go_to("radar")
app.update()
radar_page = app.pages["radar"]
key = app.settings.place_key(app.settings.place)
app.place_data[key] = {
    "weather": app.weather, "nws": [],
    "gdacs": [{"lat": 52.5, "lon": 13.4, "alertlevel": "Red", "eventtype": "FL"}],
}
radar_page.center = (52.52, 13.405)
radar_page._draw_warnings(900, 600)
items = radar_page.map.find_withtag("warn")
check("GDACS circle draws without NWS", len(items) >= 1, f"{len(items)} items")

# 2. Severe alerts pass the severe-only voice filter.
calls = []
with patch.object(voice, "speak", side_effect=lambda *a, **k: calls.append(a)):
    app._speak_alerts([SimpleNamespace(rank=2, title="Severe", headline="", description="")])
    time.sleep(0.25)
    check("severe voice is spoken", len(calls) == 1, calls)
    calls.clear()
    app._speak_alerts([SimpleNamespace(rank=1, title="Moderate", headline="", description="")])
    time.sleep(0.25)
    check("moderate voice is skipped", len(calls) == 0, calls)

# 3. A custom mute date is not reused for the next alert type.
app.go_to("settings")
app.update()
page = app.pages["settings"]
future = (date.today() + timedelta(days=30)).isoformat()
page.mute_date.delete(0, "end")
page.mute_date.insert(0, future)
page.mute_var.set(next(name for cat, name in page.mute_choices if cat == "pollen"))
page._set_mute()
pollen_until = (app.settings.get("mutes", {}) or {}).get("pollen")
check("pollen mute uses the chosen date", pollen_until == future, pollen_until)
check("mute date entry clears", page.mute_date.get() == "", page.mute_date.get())
page.mute_var.set(next(name for cat, name in page.mute_choices if cat == "heat"))
page._set_mute()
heat_until = (app.settings.get("mutes", {}) or {}).get("heat")
expected_heat = (date.today() + timedelta(days=6)).isoformat()
check("heat mute uses 7 days, not the old date", heat_until == expected_heat,
      f"{heat_until} vs {expected_heat}")

# 4. Travel uses the target place date when its weather offset is known.
paris = next(p for p in app.settings.places if p["name"] == "Paris")
paris_key = app.settings.place_key(paris)
app.place_data[paris_key] = {"weather": {"utc_offset": -12 * 3600}}
expected_today = (datetime.now(timezone.utc) - timedelta(hours=12)).date()
app.start_travel(paris_key, 7)
travel = app.settings.get("travel", {}) or {}
expected_until = (expected_today + timedelta(days=6)).isoformat()
check("travel uses the place date", travel.get("until") == expected_until,
      f"{travel.get('until')} vs {expected_until}")
app.settings.set("travel.until", (expected_today - timedelta(days=1)).isoformat())
app._check_travel()
check("travel auto-end still works", not (app.settings.get("travel", {}) or {}).get("until"),
      app.settings.get("travel", {}))

# 5. The notification log marks the fourth alert as over the send limit.
app.settings.set("notifications", True)
app.settings.set("mutes", {})
app.settings.set("quiet_hours", {"enabled": False, "start": "22:00", "end": "07:00",
                                 "allow_extreme": True})
app.settings.set("snooze_until", 0)
app.settings.set("alert_cooldowns", {})
app.alerts = [
    Alert(id=f"fix{i}", title=f"Fix alert {i}", category="wind", severity="moderate",
          derived=True, place="Berlin")
    for i in range(4)
]
with patch("weather_monitor.app.toasts.show_alert_toast", return_value=(True, "WAM-TOAST-OK")), \
     patch("weather_monitor.app.toasts.flash_window", return_value=True), \
     patch.object(app, "play_alert_sound", return_value=None):
    app._handle_notifications()
    for _ in range(60):
        app.update()
        if not app._pending_toasts:
            break
        time.sleep(0.05)
    app.update()
rows = load_notification_log(10)
by_id = {row.get("id"): row.get("reason") for row in rows}
check("notification log has four alerts",
      len([r for r in rows if str(r.get("id", "")).startswith("fix")]) == 4, rows)
check("sent alerts are logged as sent", by_id.get("fix0") == "sent", by_id)
check("fourth alert is logged as limit", by_id.get("fix3") == "limit", by_id)

app.destroy()
print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
