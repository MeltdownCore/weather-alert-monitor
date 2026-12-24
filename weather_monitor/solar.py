"""Solar output forecast from free Open-Meteo tilted irradiance.

The estimate is an energy estimate for a rooftop PV array, not a metered
reading. It uses plane-of-array irradiance for the chosen panel tilt and
azimuth, then applies the system size and a performance ratio.
"""
from __future__ import annotations

import threading
import time
import urllib.parse

from . import api

SOURCE = "Open-Meteo"
_CACHE: dict[tuple, tuple[float, dict]] = {}
_LOCK = threading.Lock()
_TTL = 1200


def estimate_hourly(times, gti, temp=None, kwp: float = 1.0,
                    performance: float = 0.85) -> list[dict]:
    """Group hourly tilted irradiance (W/m²) into daily energy estimates."""
    kwp = max(0.05, float(kwp or 1.0))
    perf = max(0.1, min(1.2, float(performance or 0.85)))
    days: dict[str, dict] = {}
    for i, (stamp, value) in enumerate(zip(times or [], gti or [])):
        if not isinstance(value, (int, float)) or value < 0:
            continue
        day = str(stamp)[:10]
        if not day:
            continue
        bucket = days.setdefault(day, {"date": day, "kwh": 0.0, "gti_kwh_m2": 0.0,
                                       "peak_wm2": 0.0, "hours": 0})
        # Ambient temperature derating: warmer panels lose a little efficiency.
        t_c = None
        if temp and i < len(temp) and isinstance(temp[i], (int, float)):
            t_c = float(temp[i])
        factor = 1.0
        if t_c is not None:
            cell_temp = t_c + 25.0 * min(1.0, float(value) / 800.0)
            factor = max(0.75, 1.0 - 0.004 * (cell_temp - 25.0))
        bucket["kwh"] += (float(value) / 1000.0) * kwp * perf * factor
        bucket["gti_kwh_m2"] += float(value) / 1000.0
        bucket["peak_wm2"] = max(bucket["peak_wm2"], float(value))
        bucket["hours"] += 1
    out = []
    for day in sorted(days):
        bucket = days[day]
        bucket["kwh"] = round(bucket["kwh"], 2)
        bucket["gti_kwh_m2"] = round(bucket["gti_kwh_m2"], 2)
        bucket["peak_sun_hours"] = round(bucket["gti_kwh_m2"], 2)
        bucket["peak_wm2"] = round(bucket["peak_wm2"], 0)
        out.append(bucket)
    return out


def parse_payload(payload: dict, kwp: float = 1.0, performance: float = 0.85) -> list[dict]:
    """Parse an Open-Meteo forecast payload with hourly tilted irradiance."""
    hourly = (payload or {}).get("hourly") or {}
    times = hourly.get("time") or []
    gti = hourly.get("global_tilted_irradiance") or []
    if not any(isinstance(v, (int, float)) for v in gti):
        gti = hourly.get("shortwave_radiation") or []
    temp = hourly.get("temperature_2m") or []
    return estimate_hourly(times, gti, temp=temp, kwp=kwp, performance=performance)


def fetch_solar(lat: float, lon: float, tilt: float = 30.0, azimuth: float = 180.0,
                kwp: float = 1.0, performance: float = 0.85) -> dict:
    """Fetch a 3-day solar output estimate. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"available": False, "days": [], "today_kwh": None, "tomorrow_kwh": None,
                "kwp": kwp, "tilt": tilt, "azimuth": azimuth, "performance": performance,
                "error": "Bad coordinates", "source": SOURCE}
    tilt = max(0.0, min(90.0, float(tilt)))
    azimuth = float(azimuth) % 360.0
    kwp = max(0.05, min(100.0, float(kwp)))
    perf = max(0.3, min(1.0, float(performance)))
    key = (round(lat, 2), round(lon, 2), round(tilt, 1), round(azimuth, 0))
    raw = None
    with _LOCK:
        hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < _TTL:
        raw = hit[1]
    if raw is None:
        params = {
            "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
            "hourly": "global_tilted_irradiance,shortwave_radiation,temperature_2m",
            "tilt": f"{tilt:.1f}", "azimuth": f"{azimuth:.0f}",
            "forecast_days": 3, "timezone": "auto",
            "temperature_unit": "celsius",
        }
        url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
        try:
            raw = api.get_json(url, timeout=20, retries=1)
            hourly = (raw or {}).get("hourly") or {}
            if not hourly.get("time"):
                raise ValueError("No hourly solar data")
            with _LOCK:
                _CACHE[key] = (time.time(), raw)
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "days": [], "today_kwh": None, "tomorrow_kwh": None,
                    "kwp": round(kwp, 2), "tilt": round(tilt, 1), "azimuth": round(azimuth, 0),
                    "performance": round(perf, 2), "error": str(exc) or exc.__class__.__name__,
                    "source": SOURCE}
    days = parse_payload(raw, kwp=kwp, performance=perf)
    today = days[0]["kwh"] if len(days) > 0 else None
    tomorrow = days[1]["kwh"] if len(days) > 1 else None
    return {
        "available": bool(days), "days": days, "today_kwh": today, "tomorrow_kwh": tomorrow,
        "kwp": round(kwp, 2), "tilt": round(tilt, 1), "azimuth": round(azimuth, 0),
        "performance": round(perf, 2), "source": SOURCE, "error": "",
    }


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def derive_alerts(data: dict | None, place: dict | None = None,
                  low_kwh: float = 1.0) -> list[dict]:
    """Alert when the next forecast day has low solar output."""
    if not isinstance(data, dict) or not data.get("available"):
        return []
    days = data.get("days") or []
    threshold = max(0.0, float(low_kwh or 0.0))
    if threshold <= 0 or len(days) < 2:
        return []
    target = None
    for day in days[1:3]:
        try:
            kwh = float(day.get("kwh"))
        except (TypeError, ValueError):
            continue
        if kwh < threshold:
            target = day if target is None or kwh < float(target.get("kwh")) else target
    if target is None:
        return []
    kwh = float(target.get("kwh"))
    date_text = str(target.get("date") or "")
    severe = kwh < threshold * 0.5
    return [{
        "id": f"solar-low-{date_text}", "category": "solar", "severity": "moderate" if severe else "minor",
        "title": "Low Solar Output Forecast",
        "headline": f"{date_text}: {kwh:.1f} kWh (limit {threshold:.1f} kWh)",
        "description": ("Cloud, short days or snow cover can lower the output of your solar "
                        "panels below the limit you set."),
        "instruction": ("Plan heavy electricity use for sunnier hours, charge batteries while "
                        "the sun shines and check the panels for snow or dirt."),
        "onset": f"{date_text}T00:00", "ends": "", "key": "solar-low",
        "source": "Solar forecast (Open-Meteo)", "derived": True, "icon": "sun",
        "link": "https://open-meteo.com",
    }]
