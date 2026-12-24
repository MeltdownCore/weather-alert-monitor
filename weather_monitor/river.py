"""River level watch from the free NOAA National Water Prediction Service.

The NWPS API covers United States rivers and forecasts. Each nearby gauge is
shown with its observed and forecast stage, flood category and 6/24-hour
rise. Gauge flood thresholds come from the gauge metadata endpoint.
"""
from __future__ import annotations

import math
import threading
import time
import urllib.parse

from . import api
from .utils import haversine_km

SOURCE = "NOAA NWPS"
BASE = "https://api.water.noaa.gov/nwps/v1/gauges"
_CACHE: dict[tuple, tuple[float, dict]] = {}
_LOCK = threading.Lock()
_TTL = 900
_FT_TO_M = 0.3048


def in_coverage(lat: float, lon: float) -> bool:
    """Approximate US, Alaska, Hawaii and territory coverage."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return 15.0 <= lat <= 72.0 and -180.0 <= lon <= -64.0


def _stage_from_status(status: dict | None) -> tuple[float | None, float | None, str, str]:
    """Return (stage_m, flow, category, valid_time)."""
    if not isinstance(status, dict):
        return None, None, "", ""
    primary = status.get("primary")
    unit = str(status.get("primaryUnit") or "").lower()
    stage_m = None
    flow = None
    if isinstance(primary, (int, float)) and primary > -900:
        if unit in ("ft", "feet"):
            stage_m = round(float(primary) * _FT_TO_M, 3)
        elif unit in ("m", "meter", "meters"):
            stage_m = round(float(primary), 3)
        else:
            flow = float(primary)
    secondary = status.get("secondary")
    if flow is None and isinstance(secondary, (int, float)) and secondary > -900 and unit in ("ft", "feet", "m"):
        flow = float(secondary)
    category = str(status.get("floodCategory") or "").lower()
    if category == "no_flooding":
        category = "none"
    elif category not in ("action", "minor", "moderate", "major"):
        # Hide internal status tokens such as "fcst_not_current".
        category = ""
    return stage_m, flow, category, str(status.get("validTime") or "")


def _is_tide_gauge(raw: dict) -> bool:
    pedts = raw.get("pedts") or {}
    for value in pedts.values():
        code = str(value or "").upper()
        if code.startswith("HM"):
            return True
    name = str(raw.get("name") or "").lower()
    return "tide" in name or "harbor at the battery" in name


def parse_gauges(payload: dict, lat: float, lon: float, radius_km: float = 80.0,
                 limit: int = 3) -> list[dict]:
    """Normalize nearby NWPS gauges, nearest first."""
    out = []
    for raw in (payload or {}).get("gauges") or []:
        if not isinstance(raw, dict) or _is_tide_gauge(raw):
            continue
        try:
            glat, glon = float(raw.get("latitude")), float(raw.get("longitude"))
        except (TypeError, ValueError):
            continue
        dist = haversine_km(lat, lon, glat, glon)
        if dist > radius_km:
            continue
        status = raw.get("status") or {}
        obs_m, obs_flow, obs_cat, obs_time = _stage_from_status(status.get("observed"))
        fc_m, fc_flow, fc_cat, fc_time = _stage_from_status(status.get("forecast"))
        out.append({
            "id": str(raw.get("lid") or ""),
            "name": str(raw.get("name") or "River gauge"),
            "state": str((raw.get("state") or {}).get("abbreviation") or ""),
            "lat": glat, "lon": glon, "distance_km": round(dist, 1),
            "stage_m": obs_m, "observed_category": obs_cat or "none",
            "observed_time": obs_time,
            "forecast_stage_m": fc_m, "forecast_category": fc_cat or "none",
            "forecast_time": fc_time,
            "flow": obs_flow, "forecast_flow": fc_flow,
            "flood": {}, "rise_6h_m": None, "rise_24h_m": None, "trend": "unknown",
        })
    out.sort(key=lambda item: item["distance_km"])
    return out[:max(1, int(limit))]


def parse_gauge_detail(payload: dict) -> dict:
    """Extract action/minor/moderate/major flood stages in metres."""
    flood = (payload or {}).get("flood") or {}
    units = str(flood.get("stageUnits") or "ft").lower()
    factor = _FT_TO_M if units in ("ft", "feet") else 1.0
    categories = flood.get("categories") or {}
    result = {}
    for name in ("action", "minor", "moderate", "major"):
        row = categories.get(name) or {}
        value = row.get("stage") if isinstance(row, dict) else None
        if isinstance(value, (int, float)) and value > -900:
            result[f"{name}_m"] = round(float(value) * factor, 3)
    return result


def parse_stageflow(payload: dict) -> dict:
    """Return latest stage and recent rise from an observed stageflow payload."""
    observed = (payload or {}).get("observed") or {}
    units = str(observed.get("primaryUnits") or "ft").lower()
    factor = _FT_TO_M if units in ("ft", "feet") else 1.0
    data = observed.get("data") or []
    points = []
    for row in data:
        if not isinstance(row, dict):
            continue
        value = row.get("primary")
        stamp = str(row.get("validTime") or "")
        if not isinstance(value, (int, float)) or value <= -900 or not stamp:
            continue
        try:
            ts = time.mktime(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            ts = 0.0
        points.append((ts, float(value) * factor, stamp))
    if not points:
        return {}
    points.sort(key=lambda item: item[0])
    latest_ts, latest_m, latest_stamp = points[-1]

    def value_near(hours: float):
        target = latest_ts - hours * 3600.0
        best = None
        for ts, value, _stamp in points:
            delta = abs(ts - target)
            if delta <= 3 * 3600 and (best is None or delta < best[0]):
                best = (delta, value)
        return best[1] if best else None

    old6 = value_near(6.0)
    old24 = value_near(24.0)
    rise6 = round(latest_m - old6, 3) if old6 is not None else None
    rise24 = round(latest_m - old24, 3) if old24 is not None else None
    trend = "steady"
    if isinstance(rise6, (int, float)) and abs(rise6) >= 0.1:
        trend = "rising" if rise6 > 0 else "falling"
    elif isinstance(rise24, (int, float)) and abs(rise24) >= 0.15:
        trend = "rising" if rise24 > 0 else "falling"
    return {"stage_m": round(latest_m, 3), "observed_time": latest_stamp,
            "rise_6h_m": rise6, "rise_24h_m": rise24, "trend": trend}


def _bbox(lat: float, lon: float, radius_km: float) -> dict:
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * max(0.2, math.cos(math.radians(lat))))
    return {
        "bbox.xmin": f"{lon - dlon:.4f}", "bbox.ymin": f"{lat - dlat:.4f}",
        "bbox.xmax": f"{lon + dlon:.4f}", "bbox.ymax": f"{lat + dlat:.4f}",
        "srid": "EPSG_4326",
    }


def _fetch_detail(lid: str) -> tuple[dict, dict]:
    try:
        meta = api.get_json(f"{BASE}/{urllib.parse.quote(lid)}", timeout=15, retries=0)
    except Exception:  # noqa: BLE001
        meta = {}
    try:
        flow = api.get_json(f"{BASE}/{urllib.parse.quote(lid)}/stageflow", timeout=15, retries=0)
    except Exception:  # noqa: BLE001
        flow = {}
    return parse_gauge_detail(meta), parse_stageflow(flow)


def fetch_river(lat: float, lon: float, radius_km: float = 80.0,
                limit: int = 3) -> dict:
    """Fetch nearby river gauges and their flood stages. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"available": False, "covered": False, "gauges": [], "error": "Bad coordinates",
                "radius_km": radius_km, "source": SOURCE}
    if not in_coverage(lat, lon):
        return {"available": True, "covered": False, "gauges": [], "error": "",
                "radius_km": radius_km, "source": SOURCE}
    key = (round(lat, 2), round(lon, 2), round(float(radius_km), 0), int(limit))
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _TTL:
            return dict(hit[1])
    params = _bbox(lat, lon, float(radius_km))
    params["filter"] = "observed"
    url = BASE + "?" + urllib.parse.urlencode(params)
    try:
        payload = api.get_json(url, timeout=18, retries=1)
        gauges = parse_gauges(payload, lat, lon, radius_km=float(radius_km), limit=limit)
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "covered": True, "gauges": [],
                "error": str(exc) or exc.__class__.__name__,
                "radius_km": radius_km, "source": SOURCE}
    if gauges:
        details = api.parallel_map(lambda g: _fetch_detail(g["id"]), gauges, workers=4)
        for gauge, (flood, flow) in zip(gauges, details):
            if isinstance(flood, dict):
                gauge["flood"] = flood
            if isinstance(flow, dict):
                if flow.get("rise_6h_m") is not None:
                    gauge["rise_6h_m"] = flow["rise_6h_m"]
                if flow.get("rise_24h_m") is not None:
                    gauge["rise_24h_m"] = flow["rise_24h_m"]
                if flow.get("trend"):
                    gauge["trend"] = flow["trend"]
                if flow.get("stage_m") is not None and gauge.get("stage_m") is None:
                    gauge["stage_m"] = flow["stage_m"]
                if flow.get("observed_time") and not gauge.get("observed_time"):
                    gauge["observed_time"] = flow["observed_time"]
    data = {"available": True, "covered": True, "gauges": gauges, "error": "",
            "radius_km": radius_km, "source": SOURCE,
            "station": {"lat": lat, "lon": lon}}
    with _LOCK:
        _CACHE[key] = (time.time(), dict(data))
    return data


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


_CATEGORY_ORDER = {"none": 0, "": 0, "action": 1, "minor": 2, "moderate": 3, "major": 4}


def _worst_category(gauge: dict) -> str:
    obs = str(gauge.get("observed_category") or "none").lower()
    fc = str(gauge.get("forecast_category") or "none").lower()
    return obs if _CATEGORY_ORDER.get(obs, 0) >= _CATEGORY_ORDER.get(fc, 0) else fc


def derive_alerts(data: dict | None, place: dict | None = None,
                  rise_m: float = 0.5) -> list[dict]:
    """Plain alert dictionaries for river flooding and fast rises."""
    if not isinstance(data, dict) or not data.get("available") or not data.get("covered"):
        return []
    out: list[dict] = []
    rise_limit = max(0.05, float(rise_m or 0.5))
    for gauge in (data.get("gauges") or [])[:3]:
        if not isinstance(gauge, dict) or not gauge.get("id"):
            continue
        name = str(gauge.get("name") or gauge.get("id"))
        lid = str(gauge.get("id"))
        worst = _worst_category(gauge)
        stage = gauge.get("forecast_stage_m")
        if stage is None:
            stage = gauge.get("stage_m")
        threshold = (gauge.get("flood") or {}).get("minor_m")
        distance = gauge.get("distance_km")
        detail = f"{name}"
        if distance is not None:
            detail += f" ({distance:.0f} km)"
        if worst in ("action", "minor", "moderate", "major"):
            if worst == "major":
                severity, title = "extreme", "River Flood Warning"
            elif worst == "moderate":
                severity, title = "severe", "River Flood Warning"
            elif worst == "minor":
                severity, title = "moderate", "River Flood Advisory"
            else:
                severity, title = "minor", "River Flood Watch"
            if str(gauge.get("forecast_category") or "").lower() == worst and gauge.get("forecast_time"):
                headline = (f"Forecast {worst} flooding at {name}: "
                            f"{stage:.2f} m" if isinstance(stage, (int, float)) else f"Forecast {worst} flooding at {name}")
                onset = str(gauge.get("forecast_time") or "")
            else:
                headline = (f"{name} at {stage:.2f} m ({worst} flooding)"
                            if isinstance(stage, (int, float)) else f"{name}: {worst} flooding")
                onset = str(gauge.get("observed_time") or "")
            desc = (f"NOAA river gauge {lid} near {detail} reports or forecasts {worst} flooding. ")
            if isinstance(threshold, (int, float)):
                desc += f"The minor flood stage is {threshold:.2f} m. "
            if gauge.get("forecast_stage_m") is not None:
                desc += f"Forecast stage: {gauge['forecast_stage_m']:.2f} m. "
            desc += "River levels can change quickly."
            out.append({
                "id": f"river-{lid}", "category": "river", "severity": severity,
                "title": title, "headline": headline, "description": desc,
                "instruction": ("Move people and valuables away from low river banks and "
                                "underpasses. Do not drive through flooded roads. Follow local "
                                "emergency advice."),
                "onset": onset, "ends": "", "key": f"river-{lid}",
                "source": SOURCE, "derived": True, "icon": "flood",
                "link": "https://water.noaa.gov", "gauge": lid,
            })
            continue
        rises = [value for value in (gauge.get("rise_6h_m"), gauge.get("rise_24h_m"))
                 if isinstance(value, (int, float))]
        rise = max(rises) if rises else None
        if rise is not None and rise >= rise_limit:
            out.append({
                "id": f"river-rise-{lid}", "category": "river", "severity": "moderate",
                "title": "River Level Rising",
                "headline": (f"{name} rose {rise:.2f} m"
                             + (f" to {stage:.2f} m" if isinstance(stage, (int, float)) else "")),
                "description": (f"Gauge {lid} near {detail} is rising faster than your "
                                f"{rise_limit:.2f} m alert limit. Flooding can follow."),
                "instruction": ("Watch river levels and local warnings. Keep away from fast "
                                "water and move items away from low banks."),
                "onset": str(gauge.get("observed_time") or ""), "ends": "",
                "key": f"river-rise-{lid}", "source": SOURCE, "derived": True,
                "icon": "flood", "link": "https://water.noaa.gov", "gauge": lid,
            })
    return out
