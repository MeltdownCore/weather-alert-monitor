"""Offline checks for event weather watch. No network and no Tk.

Run with: python tools/check_events.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor import config, events  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""),
          flush=True)
    if not ok:
        failures.append(name)


TMP = Path(tempfile.mkdtemp(prefix="wam_events_"))
old_data_dir = config.DATA_DIR
config.DATA_DIR = TMP
try:
    today = date.today()
    past = (today - timedelta(days=2)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    day_after = (today + timedelta(days=2)).isoformat()

    def raises(func) -> bool:
        try:
            func()
        except ValueError:
            return True
        return False

    check("empty event list", events.load_events() == [])
    check("name is required", raises(lambda: events.add_event("  ", "k", "Berlin", tomorrow, "10:00", "12:00")))
    check("long name rejected", raises(lambda: events.add_event("x" * 81, "k", "Berlin", tomorrow, "10:00", "12:00")))
    check("bad date rejected", raises(lambda: events.add_event("Match", "k", "Berlin", "20-12-2026", "10:00", "12:00")))
    check("past date rejected", raises(lambda: events.add_event("Match", "k", "Berlin", past, "10:00", "12:00")))
    check("bad time rejected", raises(lambda: events.add_event("Match", "k", "Berlin", tomorrow, "25:00", "12:00")))
    check("end must be after start", raises(lambda: events.add_event("Match", "k", "Berlin", tomorrow, "12:00", "12:00")))

    first = events.add_event("  Football match  ", "52.520,13.405", "Berlin", day_after, "14:00", "16:00")
    second = events.add_event("Wedding", "43.296,5.370", "Marseille", tomorrow, "11:00", "13:00")
    check("add_event trims the name", first["name"] == "Football match", first)
    check("add_event returns an id", bool(first.get("id")) and first["id"] != second["id"])
    loaded = events.load_events()
    check("events are sorted by date and start", [e["id"] for e in loaded] == [second["id"], first["id"]],
          [e["name"] for e in loaded])
    check("events file is local JSON", (TMP / "events.json").exists())

    # Add an old event by writing directly; load_events drops it.
    raw = events.load_events() + [{"id": "old", "name": "Old", "date": yesterday,
                                    "start": "09:00", "end": "10:00"}]
    events.save_events(raw)
    check("yesterday is kept", any(e.get("id") == "old" for e in events.load_events()))
    raw = events.load_events() + [{"id": "older", "name": "Older", "date": past,
                                    "start": "09:00", "end": "10:00"}]
    events.save_events(raw)
    check("older events are removed", all(e.get("id") != "older" for e in events.load_events()))

    check("remove_event removes one", events.remove_event(second["id"]) is True
          and all(e["id"] != second["id"] for e in events.load_events()))
    check("remove_event missing id returns False", events.remove_event("nope") is False)

    # Window extraction: 12:00 to 14:00 inclusive on the event day.
    event = {"id": "e1", "name": "Picnic", "place_key": "k", "place_name": "Berlin",
             "date": "2026-12-21", "start": "12:00", "end": "14:00"}
    weather = {
        "current": {"time": "2026-12-21T10:00"},
        "hourly": {
            "time": ["2026-12-21T11:00", "2026-12-21T12:00", "2026-12-21T13:00",
                     "2026-12-21T14:00", "2026-12-21T15:00"],
            "prob": [10, 40, 85, 20, 5],
            "precip": [0.0, 0.5, 3.5, 0.2, 0.0],
            "snow": [0, 0, 0, 2.0, 4.0],
            "gust": [20, 35, 55, 40, 10],
            "wind": [10, 15, 22, 18, 8],
            "temp": [5, 7, 9, 8, 4],
            "uv": [1, 2, 3, 2, 0.5],
            "code": [1, 2, 95, 3, 1],
        },
        "daily": {},
    }
    win = events.event_window_weather(event, weather)
    check("window found with inclusive hours", win["found"] and win["hours"] == 3, win)
    check("window metrics are computed", win["max_prob"] == 85 and win["total_precip"] == 4.2
          and win["max_gust"] == 55 and win["max_temp"] == 9 and win["min_temp"] == 7
          and win["max_code"] == 95 and win["total_snow"] == 2.0, win)
    check("missing weather is unknown", events.event_window_weather(event, None)["found"] is False)
    check("missing hourly data is safe", events.event_window_weather(event, {"hourly": {}})["found"] is False)

    assessed = events.assess_event(event, weather)
    check("window with storm, rain, wind and snow is poor", assessed["level"] == "poor"
          and assessed["reasons"] == ["rain", "storm", "wind", "snow"], assessed)

    def make_hourly(**overrides):
        base = {
            "time": weather["hourly"]["time"],
            "prob": [5, 5, 5, 5, 5], "precip": [0, 0, 0, 0, 0], "snow": [0, 0, 0, 0, 0],
            "gust": [5, 5, 5, 5, 5], "wind": [5, 5, 5, 5, 5],
            "temp": [18, 19, 20, 19, 18], "uv": [1, 2, 2, 2, 1],
            "code": [1, 1, 2, 2, 1],
        }
        base.update(overrides)
        return base

    calm = {"current": weather["current"], "hourly": make_hourly()}
    calm_res = events.assess_event(event, calm)
    check("calm window is good", calm_res["level"] == "good" and calm_res["reasons"] == [], calm_res)

    hot = {"current": weather["current"], "hourly": make_hourly(
        temp=[30, 33, 39, 36, 30], uv=[1, 2, 12, 3, 1], gust=[5, 5, 10, 5, 5])}
    hot_res = events.assess_event(event, hot)
    check("heat and UV are poor", hot_res["level"] == "poor"
          and hot_res["reasons"] == ["heat", "uv"], hot_res)

    cold = {"current": weather["current"], "hourly": make_hourly(
        temp=[1, 0, -9, -2, 1], snow=[0, 0, 1.5, 0, 0], uv=[0, 0, 0, 0, 0])}
    cold_res = events.assess_event(event, cold)
    check("cold and snow are watch/poor", cold_res["level"] == "poor"
          and cold_res["reasons"] == ["cold", "snow"], cold_res)

    # AQI and pollen watch from air data; custom rule adds a watch reason.
    air = {"current": {"us_aqi": 120, "grass_pollen": 60}}
    windy = {"current": weather["current"], "hourly": make_hourly(gust=[30, 35, 40, 35, 30])}
    rule_res = events.assess_event(event, windy, air=air,
                                   rules={"enabled": True, "wind": 30, "rain": 0,
                                          "heat": 0, "cold": 0})
    check("air, pollen and custom wind rule make watch", rule_res["level"] == "watch"
          and "air" in rule_res["reasons"] and "pollen" in rule_res["reasons"]
          and "wind" in rule_res["reasons"], rule_res)

    # Upcoming risky events: use local current time from weather.
    now_event = {"id": "soon", "name": "Parade", "place_key": "k", "place_name": "Berlin",
                 "date": "2026-12-21", "start": "13:00", "end": "14:00"}
    far_event = {**now_event, "id": "far", "date": "2026-12-30"}
    bad_weather = {"current": {"time": "2026-12-21T10:00"}, "hourly": dict(weather["hourly"])}
    risky = events.upcoming_risky_events([now_event, far_event], {"k": {"weather": bad_weather}},
                                         within_hours=48)
    check("upcoming risky event within horizon is found", len(risky) == 1
          and risky[0]["id"] == "soon" and risky[0]["level"] == "poor", risky)

    text = events.format_window(win, {"temp": "c", "wind": "kmh"})
    check("format_window makes a short line", "rain" in text and "gusts" in text, text)
    check("format_window handles empty data", events.format_window(None) == "")
finally:
    config.DATA_DIR = old_data_dir
    shutil.rmtree(TMP, ignore_errors=True)

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
