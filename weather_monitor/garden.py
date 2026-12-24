"""Soil and garden watch built from Open-Meteo soil, evapotranspiration and
temperature fields. Pure functions; all depths and rain amounts are metric."""
from __future__ import annotations

import time


def _nums(values) -> list:
    return [float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
            for v in (values or [])]


def _first(values, limit=None):
    part = values[:limit] if limit else values
    for value in part:
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _sum(values, limit=None) -> float:
    part = values[:limit] if limit else values
    return round(sum(v for v in part if isinstance(v, (int, float))), 2)


def _clean(values):
    return [v for v in values if isinstance(v, (int, float))]


def analyze(weather: dict | None, soil_min_pct: float = 15.0) -> dict:
    """Summarize soil moisture, soil temperature, ET0, rain, GDD and frost."""
    weather = weather if isinstance(weather, dict) else {}
    hourly = weather.get("hourly") or {}
    daily = weather.get("daily") or {}
    times = [str(t) for t in (hourly.get("time") or [])]
    soil = _nums(hourly.get("soil_moisture"))
    soil_temp = _nums(hourly.get("soil_temp"))
    et0 = _nums(hourly.get("et0"))
    precip = _nums(hourly.get("precip"))
    temp = _nums(hourly.get("temp"))

    limit = float(soil_min_pct or 15.0)
    soil_now = _first(soil, 6)
    soil_min = min((v * 100.0 for v in _clean(soil[:24])), default=None)
    soil_now_pct = round(soil_now * 100.0, 1) if soil_now is not None else None
    soil_min_pct = round(soil_min, 1) if soil_min is not None else None
    soil_temp_now = _first(soil_temp, 6)
    et0_24 = _sum(et0, 24)
    rain_24 = _sum(precip, 24)
    et_available = any(isinstance(v, (int, float)) for v in et0[:24])

    tmax = _nums(daily.get("tmax"))
    tmin = _nums(daily.get("tmin"))
    gdd = 0.0
    gdd_days = 0
    for hi, lo in list(zip(tmax, tmin))[:7]:
        if isinstance(hi, (int, float)) and isinstance(lo, (int, float)):
            gdd += max(0.0, (hi + lo) / 2.0 - 10.0)
            gdd_days += 1

    temps_24 = _clean(temp[:24])
    min_temp = min(temps_24) if temps_24 else None
    if min_temp is None:
        frost = "none"
    elif min_temp <= 0.0:
        frost = "hard_frost"
    elif min_temp <= 2.0:
        frost = "frost"
    else:
        frost = "none"

    frozen = soil_temp_now is not None and soil_temp_now <= 2.0
    if soil_min_pct is None:
        advice = "no_data"
    elif frozen:
        advice = "no_water"
    elif soil_min_pct < limit and rain_24 < 2.0 and et0_24 >= 0.3:
        advice = "water"
    elif rain_24 >= 5.0 or (soil_now_pct is not None and soil_now_pct >= 25.0):
        advice = "no_water"
    else:
        advice = "watch"

    available = bool(soil_min_pct is not None or soil_temp_now is not None or et_available)
    return {
        "available": available,
        "soil_moisture_pct": soil_now_pct,
        "soil_moisture_min_pct": soil_min_pct,
        "soil_temp_c": round(soil_temp_now, 1) if soil_temp_now is not None else None,
        "et0_mm": et0_24 if et_available else None,
        "rain_24h_mm": rain_24,
        "gdd_7d": round(gdd, 1) if gdd_days else None,
        "min_temp_24h_c": round(min_temp, 1) if min_temp is not None else None,
        "frost_risk": frost,
        "advice": advice,
        "soil_min_pct": limit,
        "onset": times[0] if times else "",
    }


def derive_alerts(data: dict | None, place: dict | None = None,
                  soil_min_pct: float = 15.0) -> list[dict]:
    """Plain alert dictionaries for dry soil and garden frost."""
    if not isinstance(data, dict) or not data.get("available"):
        return []
    out: list[dict] = []
    threshold = float(soil_min_pct or 15.0)
    onset = str(data.get("onset") or time.strftime("%Y-%m-%dT00:00"))
    soil_min = data.get("soil_moisture_min_pct")
    rain = float(data.get("rain_24h_mm") or 0.0)
    if (isinstance(soil_min, (int, float)) and soil_min < threshold
            and data.get("advice") == "water"):
        severity = "moderate" if soil_min < threshold * 0.7 else "minor"
        title = "Garden Watering Advisory" if severity == "moderate" else "Dry Soil Watch"
        out.append({
            "id": "soil-dry", "category": "soil", "severity": severity, "title": title,
            "headline": (f"Soil moisture {soil_min:.0f}% · limit {threshold:.0f}% · "
                         f"rain next 24 h {rain:.1f} mm"),
            "description": ("Soil moisture near the surface is below your garden limit and "
                            "little rain is expected. Evapotranspiration can dry beds further."),
            "instruction": ("Water deeply in the early morning or evening. Add mulch to keep "
                            "moisture in the soil and check young plants."),
            "onset": onset, "ends": "", "key": "soil-dry", "source": "Garden watch (Open-Meteo)",
            "derived": True, "icon": "sun",
        })
    frost = data.get("frost_risk")
    if frost in ("frost", "hard_frost"):
        min_temp = data.get("min_temp_24h_c")
        severe = frost == "hard_frost"
        out.append({
            "id": "soil-frost", "category": "soil",
            "severity": "severe" if severe else "moderate",
            "title": "Garden Frost Warning" if severe else "Garden Frost Advisory",
            "headline": (f"Low near {min_temp:.0f} °C in the next 24 h"
                         if isinstance(min_temp, (int, float)) else "Frost expected in the next 24 h"),
            "description": ("Cold air can damage tender plants, seedlings and flowers near "
                            "the ground."),
            "instruction": ("Bring pots inside or cover plants before evening. Protect "
                            "seedlings and check greenhouse vents."),
            "onset": onset, "ends": "", "key": "soil-frost", "source": "Garden watch (Open-Meteo)",
            "derived": True, "icon": "snow",
        })
    return out
