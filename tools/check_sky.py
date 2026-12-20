"""Offline checks for the lightning and space-weather modules.

Run with: python tools/check_sky.py
"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from weather_monitor import api, lightning, space  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""),
          flush=True)
    if not ok:
        failures.append(name)


# ------------------------------------------------------------------ lightning
check("lightning coverage includes New York",
      lightning.in_coverage(40.71, -74.0) is True)
check("lightning coverage excludes Marseille",
      lightning.in_coverage(43.3, 5.37) is False)

calls = []


def no_call(url, timeout=18, retries=1):
    calls.append(url)
    raise AssertionError("network should not be called outside coverage")


with patch.object(api, "get_json", no_call):
    outside = lightning.fetch_lightning(43.3, 5.37)
check("outside coverage returns a clear no-data state",
      outside["available"] is False and outside["coverage"] is False
      and outside["strikes"] == [] and not calls, outside)

now_ms = int(time.time() * 1000)
FLASHES = [
    [now_ms - 5 * 60000, 40.8, -74.0, 1.0e-13],    # ~10 km north
    [now_ms - 12 * 60000, 40.71, -73.8, 2.0e-13],  # ~17 km east
    [now_ms - 20 * 60000, 41.0, -74.3, 3.0e-13],   # ~43 km north-west
]
lightning.clear_cache()
calls = []


def fake_flash_json(url, timeout=18, retries=1):
    calls.append(url)
    return {"since": "2026-12-20T00:00:00Z", "until": "2026-12-20T01:00:00Z",
            "truncated": False, "flashes": FLASHES}


with patch.object(api, "get_json", fake_flash_json):
    data = lightning.fetch_lightning(40.71, -74.0, minutes=60)
    cached = lightning.fetch_lightning(40.71, -74.0, minutes=60)
    other = lightning.fetch_lightning(41.0, -74.0, minutes=60)

check("flash fetch parses rows and counts all strikes",
      data["available"] is True and data["coverage"] is True
      and data["count"] == 3 and len(data["strikes"]) == 3, data.get("count"))
check("nearest strike distance and direction are right",
      10.0 <= data["nearest_km"] <= 12.5 and data["nearest_direction"] == "N"
      and data["nearest_bearing"] < 5, (data["nearest_km"], data["nearest_direction"]))
check("strikes are sorted nearest first and capped at 10",
      len(data["strikes"]) == 3
      and data["strikes"][0]["distance_km"] <= data["strikes"][1]["distance_km"])
check("distance counts use 10/25/50 km rings",
      data["within_km"] == {"10": 0, "25": 2, "50": 3}, data["within_km"])
check("last strike time is the newest flash",
      data["last_time_ms"] == now_ms - 5 * 60000, data["last_time_ms"])
check("same box uses the 60 second cache",
      len(calls) == 2 and cached == data and other["count"] == 3, len(calls))
check("request URL carries the rounded bbox and minutes",
      "bbox=" in calls[0] and "minutes=60" in calls[0], calls[0])
check("flash rows keep the source", data["source"] == lightning.SOURCE, data["source"])

summary = lightning.proximity_summary(data, now_ms=now_ms, window_minutes=30)
check("proximity summary has ring counts and safe timer",
      summary["within_10"] == 0 and summary["within_25"] == 2
      and summary["within_50"] == 3
      and summary["safe_minutes_remaining"] == 25, summary)
late = lightning.proximity_summary(data, now_ms=now_ms + 40 * 60000)
check("safe timer reaches zero after 30 minutes",
      late["safe_minutes_remaining"] == 0, late)
empty_summary = lightning.proximity_summary({"strikes": [], "available": True})
check("no strikes means a zero safe timer",
      empty_summary["safe_minutes_remaining"] == 0
      and empty_summary["within_25"] == 0, empty_summary)

alerts = lightning.derive_alerts(data, {"name": "New York"}, radius_km=25)
check("close lightning produces a severe alert",
      len(alerts) == 1 and alerts[0]["category"] == "lightning"
      and alerts[0]["severity"] == "severe" and alerts[0]["key"] == "lightning", alerts)
far = dict(data, nearest_km=40.0, nearest_direction="E")
check("strike beyond the chosen radius gives no alert",
      lightning.derive_alerts(far, radius_km=25) == [])
mid = dict(data, nearest_km=20.0)
check("strike between 10 and 25 km is a moderate alert",
      lightning.derive_alerts(mid, radius_km=25)[0]["severity"] == "moderate")
check("no lightning data gives no alert",
      lightning.derive_alerts({"available": False, "coverage": True}) == [])

lightning.clear_cache()


def fail_json(url, timeout=18, retries=1):
    raise api.NetworkError("offline test")


with patch.object(api, "get_json", fail_json):
    broken = lightning.fetch_lightning(40.71, -74.0)
check("network error returns available false without raising",
      broken["available"] is False and broken["coverage"] is True
      and "offline test" in broken.get("error", "") and broken["strikes"] == [], broken)

# ------------------------------------------------------------------ space
space.clear_cache()
now = datetime.now(timezone.utc)
kp_payload = [
    {"time_tag": (now - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S"),
     "Kp": 2.0, "a_running": 8, "station_count": 8},
    {"time_tag": (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S"),
     "Kp": 5.67, "a_running": 48, "station_count": 8},
]
recent = ("Space Weather Message Code: WATA20\nSerial Number: 1145\n"
          "Issue Time: 2026 Dec 20 0000 UTC\n\n"
          "WATCH: Geomagnetic Storm Category G2 Predicted\n"
          "Highest Storm Level Predicted by Day:\nDec 20: G2")
old_message = recent
alerts_payload = [
    {"product_id": "A20F", "issue_datetime": now.strftime("%Y-%m-%d %H:%M:%S.000"),
     "message": recent},
    {"product_id": "OLD1", "issue_datetime": (now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S.000"),
     "message": old_message},
    {"product_id": "TEXT", "issue_datetime": now.strftime("%Y-%m-%d %H:%M:%S.000"),
     "message": "Space Weather Message Code: SUM10\nSUMMARY: Solar activity is low."},
]
ovation_payload = {
    "Observation Time": "2026-12-20T00:00:00Z",
    "Forecast Time": "2026-12-20T01:00:00Z",
    "coordinates": [[13, 52, 18], [13, 53, 25], [14, 52, 30], [13, 60, 80]],
}
space_calls = []


def fake_space_json(url, timeout=18, retries=1):
    space_calls.append(url)
    if url == space.KP_URL:
        return kp_payload
    if url == space.ALERTS_URL:
        return alerts_payload
    if url == space.AURORA_URL:
        return ovation_payload
    raise AssertionError(url)


with patch.object(api, "get_json", fake_space_json):
    info = space.fetch_space(52.52, 13.405)
    again = space.fetch_space(52.52, 13.405)
check("space fetch parses Kp and level",
      info["available"] is True and info["kp"] == 5.67
      and info["kp_level"] == "storm" and info["g_scale"] == "G1", info)
check("recent SWPC alert is parsed, old and non-alert rows dropped",
      len(info["alerts"]) == 1 and info["alerts"][0]["code"] == "A20F"
      and "WATCH" in info["alerts"][0]["headline"], info["alerts"])
check("aurora chance uses nearby grid cells",
      info["aurora_pct"] == 30.0 and info["aurora_time"] == "2026-12-20T00:00:00Z",
      (info["aurora_pct"], info["aurora_time"]))
check("space feeds are cached for the second call",
      sum(1 for u in space_calls if u == space.KP_URL) == 1
      and sum(1 for u in space_calls if u == space.ALERTS_URL) == 1
      and sum(1 for u in space_calls if u == space.AURORA_URL) == 1
      and again["kp"] == info["kp"], space_calls)
space.clear_cache()
space_calls = []
quiet_kp = [{"time_tag": now.strftime("%Y-%m-%dT%H:%M:%S"),
             "Kp": 2.0, "a_running": 5, "station_count": 8}]


def fake_quiet_space(url, timeout=18, retries=1):
    space_calls.append(url)
    if url == space.KP_URL:
        return quiet_kp
    if url == space.ALERTS_URL:
        return []
    if url == space.AURORA_URL:
        raise AssertionError("aurora grid must not be fetched at low latitude in quiet weather")
    raise AssertionError(url)


with patch.object(api, "get_json", fake_quiet_space):
    low = space.fetch_space(30.0, 13.405)
check("quiet low-latitude places skip the aurora grid",
      low["available"] is True and low["kp"] == 2.0 and low["aurora_pct"] == 0.0
      and space.AURORA_URL not in space_calls, space_calls)
space.clear_cache()
with patch.object(api, "get_json", fake_space_json):
    info = space.fetch_space(52.52, 13.405)

space_alerts = space.derive_alerts(info)
titles = [a["title"] for a in space_alerts]
check("storm and aurora alerts are derived",
      "Geomagnetic storm" in titles and "Aurora possible" in titles
      and all(a["category"] == "space" for a in space_alerts), titles)
quake = space.derive_alerts({"available": True, "kp": 2.0, "kp_level": "quiet",
                             "g_scale": "G0", "kp_time": "t", "aurora_pct": 0.0})
check("quiet space weather gives no alert", quake == [])
strong = space.derive_alerts({"available": True, "kp": 7.3, "g_scale": "G3",
                             "kp_time": "t", "aurora_pct": 45.0})
check("strong Kp gives extreme storm alert and severe aurora",
      any(a["title"] == "Severe geomagnetic storm" and a["severity"] == "extreme"
          for a in strong)
      and any(a["title"] == "Aurora possible" and a["severity"] == "severe"
              for a in strong), strong)
active = space.derive_alerts({"available": True, "kp": 4.3, "g_scale": "G0",
                              "kp_time": "t", "aurora_pct": 0.0})
check("Kp 4-5 gives a moderate active space weather alert",
      len(active) == 1 and active[0]["severity"] == "moderate"
      and active[0]["title"] == "Active space weather", active)

# SWPC header + row array format
kp_rows = space._parse_kp([["time_tag", "Kp", "a_running", "station_count"],
                           ["2026-12-20T00:00:00", 3.33, 12, 8]])
check("Kp parser accepts header and row arrays",
      kp_rows is not None and kp_rows["kp"] == 3.33, kp_rows)

space.clear_cache()


def fail_space(url, timeout=18, retries=1):
    raise api.NetworkError("swpc offline")


with patch.object(api, "get_json", fail_space):
    down = space.fetch_space(52.52, 13.405)
check("space fetch error returns available false without raising",
      down["available"] is False and "swpc offline" in down["error"]
      and down["kp"] is None and down["alerts"] == [], down)
check("no space data gives no alert", space.derive_alerts(down) == [])

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
