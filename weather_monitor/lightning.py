"""Recent lightning flash proximity from the public WxAlerts.org API.

Data source: NOAA GOES-19 Geostationary Lightning Mapper (GLM) flashes,
served without a key by https://api.wxalerts.org/lightning/flashes.

GOES-19 (GOES-East) sees the Americas, the Atlantic and the eastern Pacific.
``in_coverage`` is an approximate box for that view. Places outside the box
get a clear "no strike data here" state instead of an empty "all clear".
"""
from __future__ import annotations

import math
import threading
import time
import urllib.parse
from datetime import datetime, timezone

from . import api
from .utils import haversine_km

SOURCE = "NOAA GOES-19 GLM via WxAlerts.org"
BASE_URL = "https://api.wxalerts.org/lightning/flashes"
_CACHE_TTL = 60.0
_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, int], tuple[float, dict]] = {}

_DIRECTIONS = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)


def clear_cache() -> None:
    """Forget cached flash results (used by tests)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def in_coverage(lat: float, lon: float) -> bool:
    """Approximate GOES-19 GLM view: the Americas and the Atlantic."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return -140.0 <= lon <= -15.0 and -60.0 <= lat <= 60.0


def _direction(deg: float) -> str:
    return _DIRECTIONS[int((float(deg) % 360.0) / 22.5 + 0.5) % 16]


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial compass bearing from point 1 to point 2, in degrees."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _iso_utc(ms) -> str:
    try:
        stamp = datetime.fromtimestamp(float(ms) / 1000.0, tz=timezone.utc)
        return stamp.replace(microsecond=0).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _empty_result(*, coverage: bool, available: bool = False, error: str = "",
                  minutes: int = 60) -> dict:
    out = {
        "available": available,
        "coverage": coverage,
        "source": SOURCE,
        "strikes": [],
        "count": 0,
        "nearest_km": None,
        "nearest_bearing": None,
        "nearest_direction": "",
        "nearest_time_ms": None,
        "last_time_ms": None,
        "within_km": {"10": 0, "25": 0, "50": 0},
        "since": None,
        "until": None,
        "truncated": False,
        "window_minutes": int(minutes),
    }
    if error:
        out["error"] = error
    return out


def _bbox(lat: float, lon: float, half_deg: float) -> tuple[float, float, float, float]:
    """Round a bounding box to a quarter degree so nearby clients share cache."""
    half = max(0.25, float(half_deg))
    min_lat = max(-90.0, math.floor((lat - half) * 4.0) / 4.0)
    max_lat = min(90.0, math.ceil((lat + half) * 4.0) / 4.0)
    min_lon = max(-180.0, math.floor((lon - half) * 4.0) / 4.0)
    max_lon = min(180.0, math.ceil((lon + half) * 4.0) / 4.0)
    if min_lat >= max_lat:
        max_lat = min(90.0, min_lat + 0.25)
        min_lat = max(-90.0, max_lat - 0.25)
    if min_lon >= max_lon:
        max_lon = min(180.0, min_lon + 0.25)
        min_lon = max(-180.0, max_lon - 0.25)
    return min_lon, min_lat, max_lon, max_lat


def fetch_lightning(lat: float, lon: float, minutes: int = 60,
                    half_deg: float = 1.5, timeout: int = 12) -> dict:
    """Fetch recent flashes near a place and compute distance and direction.

    The function never raises. Network and data errors are returned as
    ``available: False`` with an ``error`` string, so the UI can show a plain
    and honest state.
    """
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return _empty_result(coverage=False, error="Bad coordinates", minutes=minutes)
    try:
        minutes = max(1, min(180, int(minutes)))
    except (TypeError, ValueError):
        minutes = 60
    if not in_coverage(lat, lon):
        return _empty_result(coverage=False, minutes=minutes)

    min_lon, min_lat, max_lon, max_lat = _bbox(lat, lon, half_deg)
    bbox_text = f"{min_lon:.2f},{min_lat:.2f},{max_lon:.2f},{max_lat:.2f}"
    key = (bbox_text, minutes)
    now = time.time()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
    if hit and now - hit[0] < _CACHE_TTL:
        return dict(hit[1])

    params = urllib.parse.urlencode({"bbox": bbox_text, "minutes": minutes})
    url = f"{BASE_URL}?{params}"
    try:
        payload = api.get_json(url, timeout=timeout, retries=1)
        if not isinstance(payload, dict):
            raise ValueError("Unexpected lightning response")
    except Exception as exc:  # noqa: BLE001 - network and JSON errors must not break refresh
        detail = str(exc) or exc.__class__.__name__
        return _empty_result(coverage=True, error=detail, minutes=minutes)

    rows = payload.get("flashes") or []
    strikes = []
    all_distances = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        try:
            t_ms = int(row[0])
            f_lat = float(row[1])
            f_lon = float(row[2])
            energy = float(row[3]) if len(row) > 3 and isinstance(row[3], (int, float)) else None
        except (TypeError, ValueError):
            continue
        distance = haversine_km(lat, lon, f_lat, f_lon)
        bearing = bearing_deg(lat, lon, f_lat, f_lon)
        all_distances.append(distance)
        strikes.append({
            "time_ms": t_ms,
            "lat": round(f_lat, 4),
            "lon": round(f_lon, 4),
            "energy_j": energy,
            "distance_km": round(distance, 1),
            "bearing": round(bearing, 1),
            "direction": _direction(bearing),
        })
    strikes.sort(key=lambda item: (item["distance_km"], item["time_ms"]))
    nearest = strikes[0] if strikes else None
    last_time_ms = max((s["time_ms"] for s in strikes), default=None)
    within = {
        "10": sum(1 for d in all_distances if d <= 10.0),
        "25": sum(1 for d in all_distances if d <= 25.0),
        "50": sum(1 for d in all_distances if d <= 50.0),
    }
    result = {
        "available": True,
        "coverage": True,
        "source": SOURCE,
        "strikes": strikes[:10],
        "count": len(strikes),
        "nearest_km": nearest["distance_km"] if nearest else None,
        "nearest_bearing": nearest["bearing"] if nearest else None,
        "nearest_direction": nearest["direction"] if nearest else "",
        "nearest_time_ms": nearest["time_ms"] if nearest else None,
        "last_time_ms": last_time_ms,
        "within_km": within,
        "since": payload.get("since"),
        "until": payload.get("until"),
        "truncated": bool(payload.get("truncated")),
        "window_minutes": minutes,
    }
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), dict(result))
    return result


def proximity_summary(data: dict | None, now_ms: int | float | None = None,
                      window_minutes: int = 30) -> dict:
    """Small summary for the Health page and alerts."""
    data = data or {}
    strikes = data.get("strikes") or []
    within = data.get("within_km")
    if isinstance(within, dict):
        within_10 = int(within.get("10") or 0)
        within_25 = int(within.get("25") or 0)
        within_50 = int(within.get("50") or 0)
    else:
        distances = [float(s.get("distance_km")) for s in strikes
                     if isinstance(s, dict) and isinstance(s.get("distance_km"), (int, float))]
        within_10 = sum(1 for d in distances if d <= 10.0)
        within_25 = sum(1 for d in distances if d <= 25.0)
        within_50 = sum(1 for d in distances if d <= 50.0)
    now_value = time.time() * 1000.0 if now_ms is None else float(now_ms)
    last_ms = data.get("last_time_ms")
    remaining = 0
    if isinstance(last_ms, (int, float)):
        elapsed_ms = max(0.0, now_value - float(last_ms))
        left_ms = max(0.0, float(window_minutes) * 60000.0 - elapsed_ms)
        remaining = int(math.ceil(left_ms / 60000.0)) if left_ms > 0 else 0
    return {
        "within_10": within_10,
        "within_25": within_25,
        "within_50": within_50,
        "nearest_km": data.get("nearest_km"),
        "nearest_direction": data.get("nearest_direction") or "",
        "nearest_time_ms": data.get("nearest_time_ms"),
        "last_time_ms": last_ms,
        "safe_minutes_remaining": remaining,
        "window_minutes": int(window_minutes),
        "count": int(data.get("count") or 0),
        "available": bool(data.get("available")),
        "coverage": bool(data.get("coverage")),
    }


def derive_alerts(data: dict | None, place: dict | None = None,
                  radius_km: float = 25.0, now_ms: int | float | None = None,
                  active_minutes: int = 30) -> list[dict]:
    """Return plain alert dictionaries for nearby strikes, or an empty list.

    Only strikes from the last ``active_minutes`` raise an alert. This matches
    the 30-minute lightning safety timer on the Health page.
    """
    if not isinstance(data, dict) or not data.get("available") or not data.get("coverage"):
        return []
    nearest = data.get("nearest_km")
    try:
        radius = float(radius_km)
    except (TypeError, ValueError):
        radius = 25.0
    if not isinstance(nearest, (int, float)) or nearest > radius:
        return []
    try:
        nearest_value = float(nearest)
    except (TypeError, ValueError):
        return []
    now_value = time.time() * 1000.0 if now_ms is None else float(now_ms)
    last_stamp = data.get("last_time_ms")
    if not isinstance(last_stamp, (int, float)):
        last_stamp = data.get("nearest_time_ms")
    age_minutes = None
    if isinstance(last_stamp, (int, float)):
        age_ms = max(0.0, now_value - float(last_stamp))
        if age_ms > float(active_minutes) * 60000.0:
            return []
        age_minutes = int(age_ms // 60000.0)
    danger = radius if radius > 0 else 25.0
    direction = data.get("nearest_direction") or ""
    when = _iso_utc(data.get("nearest_time_ms"))
    severity = "severe" if nearest_value <= min(10.0, danger) else "moderate"
    title = "Lightning very close" if severity == "severe" else "Lightning nearby"
    headline = f"Nearest strike {nearest_value:.1f} km {direction}".strip()
    count = int(data.get("count") or 0)
    window = int(data.get("window_minutes") or 60)
    desc = (f"{count} lightning flash{'es' if count != 1 else ''} detected near the place "
            f"in the last {window} minutes. The nearest is {nearest_value:.1f} km "
            f"{direction}." if direction else
            f"{count} lightning flash{'es' if count != 1 else ''} detected near the place "
            f"in the last {window} minutes. The nearest is {nearest_value:.1f} km away.")
    if age_minutes is not None:
        if age_minutes >= 1:
            desc += f" The last strike was about {age_minutes} minute{'s' if age_minutes != 1 else ''} ago."
        else:
            desc += " The last strike was less than one minute ago."
    return [{
        "category": "lightning",
        "severity": severity,
        "title": title,
        "headline": headline,
        "description": desc,
        "instruction": ("Move indoors and stay away from windows. Wait at least 30 minutes "
                        "after the last thunder or strike before going outside again."),
        "onset": when,
        "ends": "",
        "key": "lightning",
        "nearest_km": round(nearest_value, 1),
        "direction": direction,
        "radius_km": radius,
        "count": count,
        "age_minutes": age_minutes,
        "source": SOURCE,
    }]
