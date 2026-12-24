"""Wildfire smoke watch: NASA EONET active fires + Open-Meteo PM2.5 + wind.

A nearby active fire is "upwind" when the wind blows from its direction toward
the place. That does not prove smoke reaches the place, so the module combines
it with measured/forecast PM2.5 and labels the result as a watch.
"""
from __future__ import annotations

import threading
import time

from . import api
from .utils import compass_long, haversine_km

SOURCE = "NASA EONET + Open-Meteo air"
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?category=wildfires&status=open&limit=200"
_LOCK = threading.Lock()
_FIRES: tuple[float, list[dict]] | None = None
_TTL = 1200


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _angle_diff(a: float, b: float) -> float:
    return abs(((float(a) - float(b) + 180.0) % 360.0) - 180.0)


def parse_events(payload: dict) -> list[dict]:
    """Normalize EONET wildfire events to their latest mapped point."""
    out = []
    for event in (payload or {}).get("events") or []:
        if not isinstance(event, dict):
            continue
        geometries = event.get("geometry") or []
        latest = None
        for geom in geometries:
            if not isinstance(geom, dict):
                continue
            coords = geom.get("coordinates")
            if not (isinstance(coords, (list, tuple)) and len(coords) >= 2):
                continue
            date = str(geom.get("date") or "")
            if latest is None or date >= latest[0]:
                latest = (date, geom, coords)
        if latest is None:
            continue
        date, geom, coords = latest
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError):
            continue
        sources = event.get("sources") or []
        link = ""
        if sources and isinstance(sources[0], dict):
            link = str(sources[0].get("url") or "")
        link = link or str(event.get("link") or "https://eonet.gsfc.nasa.gov")
        out.append({
            "id": str(event.get("id") or event.get("title") or "fire"),
            "title": str(event.get("title") or "Wildfire").strip(),
            "lat": lat, "lon": lon, "date": date,
            "magnitude": geom.get("magnitudeValue"),
            "magnitude_unit": str(geom.get("magnitudeUnit") or ""),
            "link": link,
        })
    return out


def _raw_fires() -> list[dict]:
    global _FIRES
    with _LOCK:
        hit = _FIRES
    if hit and time.time() - hit[0] < _TTL:
        return [dict(row) for row in hit[1]]
    payload = api.get_json(EONET_URL, timeout=20, retries=1)
    fires = parse_events(payload)
    with _LOCK:
        _FIRES = (time.time(), [dict(row) for row in fires])
    return fires


def _series(values, limit=24):
    out = []
    for value in (values or [])[:limit]:
        out.append(float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None)
    return out


def analyze_smoke(fires: list[dict], lat: float, lon: float, air: dict | None = None,
                  wind_dir=None, wind_speed=None, radius_km: float = 600.0) -> dict:
    """Combine nearby fires, PM2.5 and wind into one smoke risk."""
    nearby = []
    for fire in fires or []:
        try:
            flat, flon = float(fire.get("lat")), float(fire.get("lon"))
        except (TypeError, ValueError):
            continue
        dist = haversine_km(lat, lon, flat, flon)
        if dist > radius_km:
            continue
        row = dict(fire)
        row["distance_km"] = round(dist, 1)
        row["bearing_deg"] = round(_bearing(lat, lon, flat, flon), 0)
        row["direction"] = compass_long(row["bearing_deg"])
        nearby.append(row)
    nearby.sort(key=lambda item: item["distance_km"])
    nearby = nearby[:5]

    cur = (air or {}).get("current") or {}
    hourly = (air or {}).get("hourly") or {}
    stale_air = bool((air or {}).get("stale"))
    pm_now = cur.get("pm2_5") if isinstance(cur.get("pm2_5"), (int, float)) else None
    pm_series = _series(hourly.get("pm2_5"), 24)
    pm_vals = [v for v in pm_series if isinstance(v, (int, float))]
    pm_max = max(pm_vals) if pm_vals else None
    if pm_max is None:
        pm_max = pm_now
    if stale_air:
        # Cached air quality must not raise a smoke alert.
        pm_now = None
        pm_max = None

    wd = wind_dir if isinstance(wind_dir, (int, float)) else None
    ws = wind_speed if isinstance(wind_speed, (int, float)) else None
    upwind = None
    if wd is not None and (ws is None or ws >= 5.0):
        for fire in nearby:
            if fire["distance_km"] <= 350.0 and _angle_diff(fire["bearing_deg"], wd) <= 55.0:
                upwind = fire
                break

    risk = "none"
    if (pm_now is not None and pm_now >= 55.5) or (pm_max is not None and pm_max >= 55.5):
        risk = "high"
    elif (pm_now is not None and pm_now >= 35.0) or (pm_max is not None and pm_max >= 35.0):
        risk = "high" if (upwind and upwind["distance_km"] <= 250.0) else "moderate"
    elif upwind and upwind["distance_km"] <= 250.0:
        risk = "moderate"
    elif nearby and nearby[0]["distance_km"] <= 100.0:
        risk = "moderate"
    elif nearby or (pm_now is not None and pm_now >= 12.0):
        risk = "low"
    return {
        "available": True,
        "fires": nearby[:3],
        "nearest_fire": nearby[0] if nearby else None,
        "upwind_fire": upwind,
        "pm25_now": round(float(pm_now), 1) if pm_now is not None else None,
        "pm25_max_24h": round(float(pm_max), 1) if pm_max is not None else None,
        "pm_stale": stale_air,
        "risk": risk,
        "wind_dir": wd,
        "wind_compass": compass_long(wd) if wd is not None else "",
        "wind_speed": ws,
        "radius_km": radius_km,
        "error": "", "source": SOURCE,
    }


def fetch_smoke(lat: float, lon: float, air: dict | None = None,
                weather: dict | None = None, radius_km: float = 600.0) -> dict:
    """Fetch active fires and analyze smoke risk. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"available": False, "fires": [], "nearest_fire": None, "upwind_fire": None,
                "pm25_now": None, "pm25_max_24h": None, "risk": "none", "error": "Bad coordinates",
                "source": SOURCE, "radius_km": radius_km}
    try:
        fires = _raw_fires()
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "fires": [], "nearest_fire": None, "upwind_fire": None,
                "pm25_now": None, "pm25_max_24h": None, "risk": "none",
                "error": str(exc) or exc.__class__.__name__, "source": SOURCE,
                "radius_km": radius_km}
    cur = (weather or {}).get("current") or {}
    wind_dir = cur.get("wind_dir")
    wind_speed = cur.get("wind")
    if not isinstance(wind_dir, (int, float)):
        hdir = ((weather or {}).get("hourly") or {}).get("wind_dir") or []
        wind_dir = hdir[0] if hdir and isinstance(hdir[0], (int, float)) else None
    if not isinstance(wind_speed, (int, float)):
        hwind = ((weather or {}).get("hourly") or {}).get("wind") or []
        wind_speed = hwind[0] if hwind and isinstance(hwind[0], (int, float)) else None
    return analyze_smoke(fires, lat, lon, air=air, wind_dir=wind_dir, wind_speed=wind_speed,
                         radius_km=radius_km)


def clear_cache() -> None:
    global _FIRES
    with _LOCK:
        _FIRES = None


def derive_alerts(data: dict | None, place: dict | None = None,
                  pm25_limit: float = 35.0) -> list[dict]:
    """Plain alert dictionaries for wildfire smoke."""
    if not isinstance(data, dict) or not data.get("available"):
        return []
    limit = max(5.0, float(pm25_limit or 35.0))
    pm_now = data.get("pm25_now")
    pm_max = data.get("pm25_max_24h")
    pm_best = max([v for v in (pm_now, pm_max) if isinstance(v, (int, float))], default=None)
    upwind = data.get("upwind_fire") if isinstance(data.get("upwind_fire"), dict) else None
    nearest = data.get("nearest_fire") if isinstance(data.get("nearest_fire"), dict) else None
    risk = data.get("risk") or "none"
    if pm_best is None and not upwind and not (nearest and nearest.get("distance_km", 999) <= 100):
        return []
    if risk == "high" or (pm_best is not None and pm_best >= limit * 1.6):
        severity = "severe" if (pm_best is None or pm_best >= max(55.5, limit + 20)
                                or (upwind and upwind.get("distance_km", 999) <= 100)) else "moderate"
        title = "Wildfire Smoke Warning" if severity == "severe" else "Wildfire Smoke Advisory"
        key = "smoke-high"
    elif (pm_best is not None and pm_best >= limit) or risk == "moderate":
        severity = "moderate"
        title = "Wildfire Smoke Advisory"
        key = "smoke-main"
    else:
        return []
    fire = upwind or nearest
    if pm_best is not None:
        headline = f"PM2.5 {pm_best:.0f} µg/m³ · limit {limit:.0f} µg/m³"
    else:
        headline = "Smoke from a nearby wildfire may reach this place"
    if fire:
        headline += f" · {str(fire.get('title') or 'Wildfire')[:60]} ({fire.get('distance_km', 0):.0f} km)"
    desc = ("Fine smoke particles from wildfires can reach the place and lower air quality. "
            "PM2.5 is the main smoke pollutant.")
    if upwind:
        desc += (f" The nearest fire upwind is about {upwind.get('distance_km', 0):.0f} km away "
                 f"to the {upwind.get('direction', '')}.")
    instruction = ("Close windows and doors. Use an air filter or clean filter if you have one. "
                   "Reduce hard outdoor activity, especially for children, older people and "
                   "people with breathing or heart problems. Follow local air quality advice.")
    link = str(fire.get("link") or "https://eonet.gsfc.nasa.gov") if fire else "https://open-meteo.com"
    onset = ""
    if isinstance((data.get("fires") or [{}])[0], dict):
        onset = str((data.get("fires") or [{}])[0].get("date") or "")[:16]
    return [{
        "id": f"smoke-{key}", "category": "smoke", "severity": severity,
        "title": title, "headline": headline, "description": desc,
        "instruction": instruction, "onset": onset, "ends": "", "key": key,
        "source": SOURCE, "derived": True, "icon": "fire", "link": link,
    }]
