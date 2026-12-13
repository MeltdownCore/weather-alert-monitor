"""Verify that the forecast week starts today, including just after midnight."""
import sys

sys.path.insert(0, ".")

from weather_monitor import api
from weather_monitor.utils import day_name

raw = {
    "timezone": "Europe/Berlin",
    "utc_offset_seconds": 3600,
    "current": {"time": "2026-12-14T00:30", "temperature_2m": 4.0, "weather_code": 3},
    "hourly": {
        "time": ["2026-12-13T00:00", "2026-12-13T23:00", "2026-12-14T00:00",
                 "2026-12-14T01:00"],
        "temperature_2m": [5.0, 10.0, 4.0, 3.0],
    },
    "daily": {
        "time": ["2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16"],
        "weather_code": [3, 2, 61, 0],
        "temperature_2m_max": [6.0, 7.0, 8.0, 9.0],
        "temperature_2m_min": [1.0, 2.0, 3.0, 4.0],
        "sunrise": ["2026-12-13T07:00", "2026-12-14T07:01",
                    "2026-12-15T07:02", "2026-12-16T07:03"],
        "sunset": ["2026-12-13T16:00", "2026-12-14T16:01",
                   "2026-12-15T16:02", "2026-12-16T16:03"],
    },
}
weather = api._normalise_weather(raw)
assert weather["daily"]["time"][0] == "2026-12-14", weather["daily"]["time"]
assert weather["daily"]["time"] == ["2026-12-14", "2026-12-15", "2026-12-16"]
assert weather["current"]["yesterday_temp"] == 5.0
assert day_name(weather["daily"]["time"][0], today=True) == "Today"
assert day_name(weather["daily"]["time"][1]) == "Tue"
print("synthetic: today=Today next=", day_name(weather["daily"]["time"][1]))

for name, lat, lon in (("New York", 40.71, -74.006), ("Berlin", 52.52, 13.405)):
    live = api.fetch_weather(lat, lon)
    today = str(live["current"]["time"])[:10]
    first = live["daily"]["time"][0]
    assert first == today, (name, today, live["daily"]["time"][:3])
    assert day_name(first, today=True) == "Today"
    assert len(live["daily"]["time"]) == 7, (name, live["daily"]["time"])
    labels = [day_name(d, today=(i == 0))
              for i, d in enumerate(live["daily"]["time"])]
    print(name, "today:", first, "labels:", labels)
