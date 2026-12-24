"""Indoor comfort and window guide from a home weather station.

Indoor temperature and humidity come from the configured Ecowitt/Tempest or
generic station feed. Window surface temperature is a simple estimate:
the cooler of the room air and outdoor air plus 5 °C.
"""
from __future__ import annotations

import math

from . import station as station_mod

POLLEN_FIELDS = ("grass_pollen", "birch_pollen", "alder_pollen", "olive_pollen",
                 "ragweed_pollen", "mugwort_pollen")
_RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
_SNOW_CODES = {71, 73, 75, 77, 85, 86}


def dew_point(temp_c: float, humidity: float) -> float | None:
    """Magnus dew point in °C. Returns None when inputs are not usable."""
    try:
        temp_c, humidity = float(temp_c), float(humidity)
    except (TypeError, ValueError):
        return None
    if humidity <= 0 or humidity > 100:
        return None
    gamma = math.log(humidity / 100.0) + 17.62 * temp_c / (243.12 + temp_c)
    return round(243.12 * gamma / (17.62 - gamma), 1)


def _fmt_time(stamp) -> str:
    return str(stamp or "").replace("T", " ")[:16]


def analyze(station_data: dict | None, weather: dict | None = None,
            air: dict | None = None, settings=None) -> dict:
    """Return indoor readings, risk levels and a window guide."""
    if not isinstance(station_data, dict) or station_data.get("ok") is False:
        return {"available": False, "reason": "off"}
    indoor_temp = station_data.get("indoor_temp_c")
    indoor_rh = station_data.get("indoor_humidity")
    if not isinstance(indoor_temp, (int, float)) and not isinstance(indoor_rh, (int, float)):
        return {"available": False, "reason": "no_sensor"}
    stamp = station_data.get("observed_at") or station_data.get("fetched_at")
    if stamp:
        try:
            if not station_mod.is_fresh(station_data):
                return {"available": True, "reason": "stale", "stale": True,
                        "indoor_temp_c": indoor_temp, "indoor_humidity": indoor_rh}
        except Exception:
            pass
    indoor_temp = float(indoor_temp) if isinstance(indoor_temp, (int, float)) else None
    indoor_rh = float(indoor_rh) if isinstance(indoor_rh, (int, float)) else None
    cur = (weather or {}).get("current") or {}
    outdoor_temp = cur.get("temp")
    outdoor_rh = cur.get("humidity")
    outdoor_temp = float(outdoor_temp) if isinstance(outdoor_temp, (int, float)) else None
    outdoor_rh = float(outdoor_rh) if isinstance(outdoor_rh, (int, float)) else None
    indoor_dew = dew_point(indoor_temp, indoor_rh) if indoor_temp is not None and indoor_rh is not None else None
    outdoor_dew = dew_point(outdoor_temp, outdoor_rh) if outdoor_temp is not None and outdoor_rh is not None else None

    surface = None
    condensation = "unknown"
    if indoor_temp is not None and outdoor_temp is not None:
        surface = round(min(indoor_temp, outdoor_temp + 5.0), 1)
        if indoor_dew is not None:
            if indoor_dew >= surface - 0.5:
                condensation = "high"
            elif indoor_dew >= surface - 2.5:
                condensation = "watch"
            else:
                condensation = "low"
        else:
            condensation = "unknown"

    mold = "unknown"
    if indoor_rh is not None:
        if indoor_rh >= 70:
            mold = "high"
        elif indoor_rh >= 60:
            mold = "watch"
        else:
            mold = "low"

    comfort = "unknown"
    if indoor_temp is not None and indoor_rh is not None:
        if 18.0 <= indoor_temp <= 26.0 and 35.0 <= indoor_rh <= 60.0:
            comfort = "comfortable"
        elif indoor_rh < 30.0:
            comfort = "dry"
        elif indoor_rh > 65.0:
            comfort = "humid"
        elif indoor_temp < 18.0:
            comfort = "cool"
        elif indoor_temp > 26.0:
            comfort = "warm"
        else:
            comfort = "comfortable"
    elif indoor_temp is not None:
        comfort = "cool" if indoor_temp < 18 else "warm" if indoor_temp > 26 else "comfortable"

    # Air quality and pollen (selected allergens).
    aqi = None
    aqi_eu = None
    pollen = None
    air_cur = (air or {}).get("current") or {}
    if isinstance(air_cur.get("us_aqi"), (int, float)):
        aqi = float(air_cur["us_aqi"])
    if isinstance(air_cur.get("european_aqi"), (int, float)):
        aqi_eu = float(air_cur["european_aqi"])
    selected = None
    if settings is not None:
        try:
            selected = settings.get("allergens", list(POLLEN_FIELDS)) or []
        except Exception:
            selected = None
    for key in (selected if selected is not None else POLLEN_FIELDS):
        value = air_cur.get(key)
        if isinstance(value, (int, float)):
            pollen = float(value) if pollen is None else max(pollen, float(value))

    precip = cur.get("precip")
    if not isinstance(precip, (int, float)):
        precip = cur.get("rain") if isinstance(cur.get("rain"), (int, float)) else 0.0
    snow = cur.get("snow") if isinstance(cur.get("snow"), (int, float)) else 0.0
    code = cur.get("code")
    gust = cur.get("gust") if isinstance(cur.get("gust"), (int, float)) else cur.get("wind")
    gust = float(gust) if isinstance(gust, (int, float)) else 0.0
    raining = bool(precip >= 0.1 or (isinstance(code, (int, float)) and int(code) in _RAIN_CODES))
    snowing = bool(snow >= 0.1 or (isinstance(code, (int, float)) and int(code) in _SNOW_CODES))
    bad_air = bool((aqi is not None and aqi >= 100) or (aqi_eu is not None and aqi_eu >= 60))
    high_pollen = bool(pollen is not None and pollen >= 50)
    aqi_ok = not bad_air and not (aqi is not None and aqi > 60)
    pollen_ok = not high_pollen and not (pollen is not None and pollen >= 30)
    windy = gust >= 40

    reasons: list[str] = []
    window = "closed"
    if outdoor_temp is None:
        window = "closed"
        reasons = []
    elif 12.0 <= outdoor_temp <= 26.0 and not raining and not snowing and not windy \
            and aqi_ok and pollen_ok:
        if indoor_temp is not None and indoor_temp >= 27.0:
            window = "short"
            reasons = ["fresh"]
        elif indoor_temp is not None and indoor_temp <= 16.0 and outdoor_temp < indoor_temp:
            window = "short"
            reasons = ["cold"]
        else:
            window = "open"
            reasons = ["fresh"]
    elif (indoor_temp is not None and indoor_temp >= 26.0 and outdoor_temp >= 12.0
          and outdoor_temp <= 27.0 and outdoor_temp <= indoor_temp - 2.0
          and not raining and not snowing and aqi_ok):
        window = "short"
        reasons = ["fresh"]
    else:
        if outdoor_temp > 26.0:
            reasons.append("hot")
        if outdoor_temp < 12.0:
            reasons.append("cold")
        if raining or snowing:
            reasons.append("precip")
        if windy:
            reasons.append("wind")
        if bad_air:
            reasons.append("air")
        if high_pollen:
            reasons.append("pollen")
        if not reasons:
            reasons.append("cold" if outdoor_temp < 14.0 else "hot")

    return {
        "available": True, "reason": "", "stale": False,
        "observed_at": stamp or "",
        "indoor_temp_c": round(indoor_temp, 1) if indoor_temp is not None else None,
        "indoor_humidity": round(indoor_rh, 0) if indoor_rh is not None else None,
        "indoor_dew_point_c": indoor_dew,
        "outdoor_temp_c": round(outdoor_temp, 1) if outdoor_temp is not None else None,
        "outdoor_dew_point_c": outdoor_dew,
        "window_surface_c": surface,
        "condensation_risk": condensation,
        "mold_risk": mold,
        "comfort": comfort,
        "window": window, "window_reasons": reasons,
        "fresh": bool(station_mod.is_fresh(station_data)) if stamp else True,
    }
