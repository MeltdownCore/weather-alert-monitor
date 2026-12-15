"""Checks for the 1.2.5 features: rules, mutes, explanations, diary and data."""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor import alerts, api, config, diary, voice  # noqa: E402
from weather_monitor.store import (Settings, append_notification_log,  # noqa: E402
                                   clear_notification_log, load_notification_log)

FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ((" - " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


def weather_fixture():
    day = datetime.now().date()
    dates = [(day + timedelta(days=i)).isoformat() for i in range(7)]
    hours = [(datetime.now().replace(minute=0, second=0, microsecond=0)
              + timedelta(hours=i)).isoformat(timespec="minutes") for i in range(24)]
    return {
        "current": {"temp": 41, "pressure": 1000, "pressure_drop_3h": 13.0,
                    "wind": 95, "gust": 110, "time": hours[0]},
        "timezone": "UTC", "utc_offset": 0, "fetched_at": 0,
        "hourly": {"time": hours, "temp": [41.0] * 6 + [10.0] * 6 + [-15.0] * 6 + [5.0] * 6,
                   "gust": [110.0] * 24, "wind": [70.0] * 24, "precip": [12.0] * 24,
                   "pressure": [1013, 1011, 1007, 1000] + [999] * 20,
                   "feels": [41.0] * 24, "code": [1] * 24, "visibility": [20000] * 24,
                   "cape": [0] * 24, "snow": [0] * 24, "uv": [8] * 24,
                   "prob": [70] * 24},
        "daily": {"time": dates, "code": [1] * 7, "tmax": [41.0] * 7,
                  "tmin": [-15.0] * 7, "precip_sum": [30.0] * 7,
                  "prob_max": [70] * 7, "wind_max": [80] * 7, "gust_max": [100] * 7,
                  "uv_max": [8] * 7, "sunrise": [f"{dates[0]}T07:00"] * 7,
                  "sunset": [f"{dates[0]}T17:00"] * 7},
        "minutely": {"time": [], "precip": [], "prob": []},
        "summary": {"short": "test"},
    }


def main():
    tmp = Path(tempfile.mkdtemp(prefix="wam_check_"))
    settings = Settings(tmp / "settings.json")
    settings.set("place", {"name": "Testville", "country": "Test", "lat": 1.0, "lon": 2.0,
                           "timezone": "auto"})
    settings.set("custom_rules", {"enabled": True, "wind": 60, "rain": 8,
                                  "heat": 35, "cold": -10, "pressure_drop": 8})
    settings.save()

    weather = weather_fixture()
    rules = settings.get("custom_rules")
    found = alerts.derive_custom_alerts(weather, settings.place, rules)
    cats = [a.category for a in found]
    check("custom rules fire", len(found) == 4, cats)
    check("custom rules cover wind/rain/heat/cold",
          {"wind", "rain", "heat", "cold"}.issubset(set(cats)), cats)
    check("custom alerts use the rule source", all(a.source == "Your rule" for a in found))
    check("custom alerts have stable ids", all(a.id.startswith("rule-") for a in found))

    only_pressure = {"enabled": True, "wind": 0, "rain": 0, "heat": 0,
                     "cold": 0, "pressure_drop": 8}
    pressure_alerts = alerts.derive_custom_alerts(weather, settings.place, only_pressure)
    check("pressure rule uses the past 3 hours",
          len(pressure_alerts) == 1 and "hPa" in pressure_alerts[0].headline,
          [a.headline for a in pressure_alerts])

    merged = alerts.build_alerts(weather, settings.place, settings=settings)
    wind_alerts = [a for a in merged if a.category == "wind"]
    check("one wind alert after merge", len(wind_alerts) == 1,
          [a.title for a in wind_alerts])
    check("rule replaces general forecast alert",
          any(a.source == "Your rule" for a in wind_alerts))

    settings.set("custom_rules", {"enabled": True, "wind": 100, "rain": 0,
                                  "heat": 0, "cold": 0, "pressure_drop": 0})
    safe = alerts.build_alerts(weather, settings.place, settings=settings)
    wind_safe = [a for a in safe if a.category == "wind"]
    check("a lower rule never hides a severe wind warning",
          len(wind_safe) == 1 and wind_safe[0].source != "Your rule"
          and wind_safe[0].rank >= 2,
          [(a.title, a.severity, a.source) for a in wind_safe])
    settings.set("custom_rules", {"enabled": True, "wind": 60, "rain": 8,
                                  "heat": 35, "cold": -10, "pressure_drop": 8})

    settings.set("mutes", {"heat": (datetime.now().date() + timedelta(days=3)).isoformat()})
    settings.set("notify_types", {key: True for key in config.NOTIFY_CATEGORIES})
    settings.set("notify_min_severity", "minor")
    settings.set("snooze_until", 0)
    fresh = alerts.filter_for_notifications(merged, settings)
    check("mute stops the heat popup", all(a.category != "heat" for a in fresh))
    reasons = {item["alert"].category: item["reason"]
               for item in alerts.explain_notifications(merged, settings)}
    check("explanation names the mute", reasons.get("heat") == "mute", reasons)
    settings.set("snooze_until", 9999999999)
    reasons = {item["alert"].category: item["reason"]
               for item in alerts.explain_notifications(merged, settings)}
    check("explanation names snooze", "snooze" in reasons.values(), reasons)
    settings.set("notifications", False)
    reasons = {item["alert"].category: item["reason"]
               for item in alerts.explain_notifications(merged, settings)}
    check("explanation names notifications off", "off" in reasons.values(), reasons)
    settings.set("notifications", True)
    settings.set("snooze_until", 0)
    settings.set("mutes", {})
    settings.save()

    old_file = config.DIARY_FILE
    config.DIARY_FILE = tmp / "diary.json"
    try:
        check("diary records today", diary.record_day(weather, settings.place, found))
        check("diary does not duplicate the day",
              diary.record_day(weather, settings.place, found + found))
        rows = diary.entries(settings.place, 7)
        check("diary has one row", len(rows) == 1, len(rows))
        check("diary keeps the alert count", rows and rows[0]["alerts"] == 8,
              rows[0].get("alerts") if rows else None)
        rec = diary.records(settings.place)
        check("diary records exist", bool(rec.get("hottest") and rec.get("coldest")), rec)
        out = tmp / "diary.csv"
        count = diary.export_csv(out)
        with out.open(encoding="utf-8-sig") as fh:
            lines = list(csv.reader(fh))
        check("diary CSV has a header and a row", count == 1 and len(lines) == 2, lines[:2])
    finally:
        config.DIARY_FILE = old_file

    old_log = config.NOTIFY_LOG
    config.NOTIFY_LOG = tmp / "notify.json"
    try:
        append_notification_log([{"id": "a1", "title": "Wind", "reason": "sent", "t": 10}])
        append_notification_log([{"id": "a1", "title": "Wind", "reason": "mute", "t": 20},
                                 {"id": "a2", "title": "Rain", "reason": "quiet", "t": 15}])
        rows = load_notification_log(10)
        check("notification log keeps the latest reason",
              len(rows) == 2 and rows[0]["id"] == "a1" and rows[0]["reason"] == "mute", rows)
        clear_notification_log()
        check("notification log clears", load_notification_log(10) == [])
    finally:
        config.NOTIFY_LOG = old_log

    check("voice ignores empty text", voice.speak("") is False)

    conf = api.fetch_confidence(52.52, 13.405)
    check("confidence data loads", bool(conf and conf.get("by_date")), conf and conf.get("level"))
    climate = api.fetch_climate(52.52, 13.405)
    check("climate data loads", bool(climate and climate.get("temp") is not None), climate)
    check("archive years are complete", bool(climate and climate.get("years", 0) >= 5),
          climate and climate.get("years"))

    print()
    if FAILS:
        print(f"{len(FAILS)} failure(s): {FAILS}")
        return 1
    print("0 failures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
