"""Tide and coastal flood watch from free NOAA CO-OPS tide predictions.

Predictions are compared with the local Mean Higher High Water (MHHW) datum.
This is an astronomical tide risk, not an official coastal flood warning; onshore
wind, waves and low pressure can raise water above the predicted tide.
"""
from __future__ import annotations

import math
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

from . import api
from .utils import haversine_km

SOURCE = "NOAA CO-OPS"
STATIONS_URL = ("https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json"
                "?type=tidepredictions&units=metric")
PREDICT_URL = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
DATUM_URL = "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations/{sid}/datums.json?units=metric"
_LOCK = threading.Lock()
_STATIONS: tuple[float, list[dict]] | None = None
_STATIONS_TTL = 7 * 86400
_CACHE: dict[tuple, tuple[float, dict]] = {}
_TTL = 1800


def in_coverage(lat: float, lon: float) -> bool:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return 15.0 <= lat <= 72.0 and -180.0 <= lon <= -60.0


def _stations() -> list[dict]:
    global _STATIONS
    with _LOCK:
        hit = _STATIONS
    if hit and time.time() - hit[0] < _STATIONS_TTL:
        return hit[1]
    payload = api.get_json(STATIONS_URL, timeout=25, retries=1)
    out = []
    for row in (payload or {}).get("stations") or []:
        if not isinstance(row, dict):
            continue
        try:
            slat, slon = float(row.get("lat")), float(row.get("lng"))
        except (TypeError, ValueError):
            continue
        sid = str(row.get("id") or "").strip()
        if not sid:
            continue
        out.append({"id": sid, "name": str(row.get("name") or sid),
                    "state": str(row.get("state") or ""), "lat": slat, "lon": slon})
    if not out:
        raise ValueError("No tide stations in response")
    with _LOCK:
        _STATIONS = (time.time(), out)
    return out


def choose_nearest(stations: list[dict], lat: float, lon: float,
                   max_km: float = 250.0) -> dict | None:
    best = None
    for row in stations or []:
        dist = haversine_km(lat, lon, float(row["lat"]), float(row["lon"]))
        if dist <= max_km and (best is None or dist < best["distance_km"]):
            best = dict(row)
            best["distance_km"] = round(dist, 1)
    return best


def parse_predictions(payload: dict) -> list[dict]:
    out = []
    for row in (payload or {}).get("predictions") or []:
        if not isinstance(row, dict):
            continue
        try:
            value = float(row.get("v"))
        except (TypeError, ValueError):
            continue
        out.append({"time": str(row.get("t") or ""), "height_m": round(value, 3),
                    "type": str(row.get("type") or "").upper()})
    out.sort(key=lambda item: item["time"])
    return out


def parse_datums(payload: dict) -> dict:
    result = {}
    for row in (payload or {}).get("datums") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").upper()
        value = row.get("value")
        if name in ("MHHW", "MHW", "MSL", "MLLW", "MTL") and isinstance(value, (int, float)):
            result[f"{name.lower()}_m"] = round(float(value), 3)
    return result


def _local_now(lon: float) -> str:
    offset = timedelta(hours=round(float(lon) / 15.0))
    return (datetime.now(timezone.utc) + offset).strftime("%Y-%m-%d %H:%M")


def analyze_tides(predictions: list[dict], datums: dict, threshold_m: float = 0.3,
                  now_local: str = "") -> dict:
    """Compute next high/low, 72-hour peak and MHHW flood risk."""
    events = [row for row in predictions or [] if row.get("time")]
    future = [row for row in events if not now_local or row["time"] >= now_local]
    if not future:
        future = events
    highs = [row for row in future if row.get("type") == "H"]
    lows = [row for row in future if row.get("type") == "L"]
    window_end = (datetime.fromisoformat(now_local) + timedelta(hours=72)
                  if now_local else None)
    peak_pool = highs
    if window_end is not None:
        peak_pool = [row for row in highs
                     if _parse_local(row["time"]) is None or _parse_local(row["time"]) <= window_end]
        if not peak_pool:
            peak_pool = highs
    peak = max(peak_pool, key=lambda row: row.get("height_m", -999)) if peak_pool else None
    mhhw = (datums or {}).get("mhhw_m")
    excess = None
    level = "none"
    if peak and isinstance(mhhw, (int, float)):
        excess = round(peak["height_m"] - mhhw, 2)
        limit = max(0.05, float(threshold_m or 0.3))
        if excess >= limit * 2.0:
            level = "severe"
        elif excess >= limit:
            level = "moderate"
    return {
        "next_high": highs[0] if highs else None,
        "next_low": lows[0] if lows else None,
        "peak": peak,
        "mhhw_m": mhhw,
        "mhw_m": (datums or {}).get("mhw_m"),
        "msl_m": (datums or {}).get("msl_m"),
        "excess_m": excess,
        "risk_level": level,
        "threshold_m": float(threshold_m or 0.3),
    }


def _parse_local(text: str):
    try:
        return datetime.strptime(str(text)[:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def fetch_tides(lat: float, lon: float, threshold_m: float = 0.3) -> dict:
    """Fetch nearest NOAA tide station predictions. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"available": False, "covered": False, "station": None, "error": "Bad coordinates",
                "source": SOURCE, "threshold_m": threshold_m}
    if not in_coverage(lat, lon):
        return {"available": True, "covered": False, "station": None, "predictions": [],
                "risk_level": "none", "next_high": None, "next_low": None, "peak": None,
                "excess_m": None, "mhhw_m": None, "threshold_m": threshold_m,
                "error": "", "source": SOURCE}
    key = (round(lat, 2), round(lon, 2), round(float(threshold_m), 2))
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _TTL:
            return dict(hit[1])
    try:
        station = choose_nearest(_stations(), lat, lon, max_km=250.0)
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "covered": True, "station": None, "predictions": [],
                "risk_level": "none", "next_high": None, "next_low": None, "peak": None,
                "excess_m": None, "mhhw_m": None, "threshold_m": threshold_m,
                "error": str(exc) or exc.__class__.__name__, "source": SOURCE}
    if station is None:
        result = {"available": True, "covered": True, "station": None, "predictions": [],
                  "risk_level": "none", "next_high": None, "next_low": None, "peak": None,
                  "excess_m": None, "mhhw_m": None, "threshold_m": threshold_m,
                  "error": "", "source": SOURCE}
        with _LOCK:
            _CACHE[key] = (time.time(), dict(result))
        return result
    today = datetime.now(timezone.utc).date()
    params = {
        "product": "predictions", "application": "WeatherAlertMonitor",
        "begin_date": today.strftime("%Y%m%d"),
        "end_date": (today + timedelta(days=4)).strftime("%Y%m%d"),
        "datum": "STND", "station": station["id"], "time_zone": "lst_ldt",
        "units": "metric", "interval": "hilo", "format": "json",
    }
    try:
        pred_payload = api.get_json(PREDICT_URL + "?" + urllib.parse.urlencode(params),
                                    timeout=18, retries=1)
        predictions = parse_predictions(pred_payload)
        if not predictions:
            raise ValueError("No tide predictions")
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "covered": True, "station": station, "predictions": [],
                "risk_level": "none", "next_high": None, "next_low": None, "peak": None,
                "excess_m": None, "mhhw_m": None, "threshold_m": threshold_m,
                "error": str(exc) or exc.__class__.__name__, "source": SOURCE}
    datums = {}
    try:
        datums = parse_datums(api.get_json(DATUM_URL.format(sid=urllib.parse.quote(station["id"])),
                                           timeout=15, retries=0))
    except Exception:  # noqa: BLE001
        datums = {}
    analysis = analyze_tides(predictions, datums, threshold_m=threshold_m,
                             now_local=_local_now(station["lon"]))
    result = {"available": True, "covered": True, "station": station,
              "predictions": predictions[:80], "datums": datums,
              "error": "", "source": SOURCE, **analysis}
    with _LOCK:
        _CACHE[key] = (time.time(), dict(result))
    return result


def clear_cache() -> None:
    global _STATIONS
    with _LOCK:
        _CACHE.clear()
        _STATIONS = None


def derive_alerts(data: dict | None, place: dict | None = None) -> list[dict]:
    """Plain alert dictionary for a high predicted tide above MHHW."""
    if not isinstance(data, dict) or not data.get("available") or not data.get("covered"):
        return []
    level = data.get("risk_level")
    if level not in ("moderate", "severe"):
        return []
    station = data.get("station") or {}
    peak = data.get("peak") or {}
    sid = str(station.get("id") or "tide")
    excess = data.get("excess_m")
    headline = (f"Predicted high tide {peak.get('height_m', 0):.2f} m at {peak.get('time', '')}"
                + (f" ({excess:+.2f} m vs MHHW)" if isinstance(excess, (int, float)) else ""))
    desc = (f"NOAA tide station {station.get('name', sid)} predicts a high tide above the "
            "local Mean Higher High Water level. Astronomical tide only: onshore wind, waves "
            "and low pressure can raise water further.")
    return [{
        "id": f"tide-{sid}", "category": "tide", "severity": level,
        "title": "High Tide Flood Risk", "headline": headline,
        "description": desc,
        "instruction": ("Move valuables away from low waterfront areas and avoid low coastal "
                        "roads near high tide. Check local coastal flood advice and wind/wave "
                        "forecasts."),
        "onset": str(peak.get("time") or ""), "ends": "", "key": f"tide-{sid}",
        "source": SOURCE, "derived": True, "icon": "wave",
        "link": "https://tidesandcurrents.noaa.gov", "station": sid,
    }]
