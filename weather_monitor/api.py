"""Free weather data sources. No API keys, no accounts, no cost.

Open-Meteo  : worldwide forecast + current conditions + geocoding
NWS         : official US alerts (weather.gov)
GDACS       : worldwide tropical cyclone / flood / wildfire / drought alerts
RainViewer  : worldwide radar frames
NASA GIBS   : public-domain base map tiles
"""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config
from .utils import haversine_km, utcnow

_TIMEOUT = 18
_HEADERS = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}
_SSL_CTX = None

_current_fields = ",".join((
    "temperature_2m", "relative_humidity_2m", "apparent_temperature", "is_day",
    "precipitation", "rain", "snowfall", "snow_depth", "weather_code", "cloud_cover",
    "pressure_msl", "surface_pressure", "wind_speed_10m", "wind_direction_10m",
    "wind_gusts_10m", "uv_index", "visibility", "dew_point_2m",
))
_hourly_fields = ",".join((
    "temperature_2m", "apparent_temperature", "precipitation", "precipitation_probability",
    "weather_code", "wind_speed_10m", "wind_gusts_10m", "wind_direction_10m", "snowfall",
    "snow_depth", "visibility", "freezing_level_height", "cape", "uv_index", "pressure_msl",
    "soil_moisture_0_to_7cm", "soil_temperature_0_to_7cm", "et0_fao_evapotranspiration",
))
_daily_fields = ",".join((
    "weather_code", "temperature_2m_max", "temperature_2m_min", "apparent_temperature_max",
    "sunrise", "sunset", "daylight_duration", "precipitation_sum", "rain_sum", "snowfall_sum",
    "snow_depth_max", "precipitation_probability_max", "wind_speed_10m_max", "wind_gusts_10m_max",
    "wind_direction_10m_dominant", "uv_index_max",
))
_EXTRA_HOURLY = "cape,visibility,wind_gusts_10m,snowfall,precipitation,apparent_temperature,weather_code,temperature_2m"


def _context():
    global _SSL_CTX
    if _SSL_CTX is None:
        import ssl
        _SSL_CTX = ssl.create_default_context()
    return _SSL_CTX


class NetworkError(Exception):
    pass


def get_json(url: str, timeout: int = _TIMEOUT, retries: int = 1):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
                body = resp.read()
            return json.loads(body.decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
            if exc.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(getattr(exc, "reason", exc))
        except ValueError as exc:
            last = f"Bad JSON: {exc}"
        if attempt < retries:
            time.sleep(0.8 + attempt)
    raise NetworkError(last or "Network request failed")


def _get_raw(url: str, timeout: int, retries: int, accept: str,
             headers: dict | None = None) -> bytes:
    last = None
    request_headers = dict(_HEADERS)
    request_headers["Accept"] = accept
    if headers:
        request_headers.update(headers)
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=request_headers)
            with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
            if exc.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(getattr(exc, "reason", exc))
        if attempt < retries:
            time.sleep(0.8 + attempt)
    raise NetworkError(last or "Network request failed")


def get_text(url: str, timeout: int = _TIMEOUT, retries: int = 1,
             headers: dict | None = None) -> str:
    """Fetch an XML or text feed (Atom, RSS, CSV) with the same retry rules."""
    return _get_raw(url, timeout, retries, "*/*", headers).decode("utf-8", "replace")


def get_bytes(url: str, timeout: int = _TIMEOUT, retries: int = 1,
              headers: dict | None = None) -> bytes:
    """Fetch binary data (gzip files, archives) with the same retry rules."""
    return _get_raw(url, timeout, retries, "*/*", headers)


# ------------------------------------------------------------------ geocoding
def geocode(query: str, count: int = 8, language: str = "en") -> list[dict]:
    query = (query or "").strip()
    if len(query) < 2:
        return []
    url = (
        "https://geocoding-api.open-meteo.com/v1/search?"
        + urllib.parse.urlencode({
            "name": query, "count": count, "language": language, "format": "json",
        })
    )
    data = get_json(url)
    out = []
    for item in data.get("results") or []:
        if item.get("latitude") is None:
            continue
        out.append({
            "name": item.get("name", ""),
            "admin1": item.get("admin1", "") or "",
            "country": item.get("country", "") or "",
            "country_code": (item.get("country_code", "") or "").upper(),
            "lat": float(item["latitude"]),
            "lon": float(item["longitude"]),
            "timezone": item.get("timezone", "auto") or "auto",
            "population": item.get("population") or 0,
        })
    return out


def locate_by_ip() -> dict | None:
    """Best-effort automatic location. Free, no key."""
    try:
        data = get_json("https://ipapi.co/json/", timeout=10, retries=0)
        lat, lon = data.get("latitude"), data.get("longitude")
        if lat is None or lon is None:
            raise NetworkError("no coordinates")
        return {
            "name": data.get("city") or data.get("region") or "My location",
            "admin1": data.get("region") or "",
            "country": data.get("country_name") or "",
            "country_code": (data.get("country_code") or "").upper(),
            "lat": float(lat),
            "lon": float(lon),
            "timezone": data.get("timezone", "auto") or "auto",
            "population": 0,
            "approximate": True,
        }
    except (NetworkError, ValueError, TypeError):
        return None


def reverse_label(lat: float, lon: float) -> dict | None:
    try:
        url = (
            "https://api.bigdatacloud.net/data/reverse-geocode-client?"
            + urllib.parse.urlencode({
                "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}", "localityLanguage": "en",
            })
        )
        data = get_json(url, timeout=10, retries=0)
        name = data.get("city") or data.get("locality") or data.get("principalSubdivision") or "Point"
        return {
            "name": name,
            "admin1": data.get("principalSubdivision") or "",
            "country": data.get("countryName") or "",
            "country_code": (data.get("countryCode") or "").upper(),
            "lat": lat, "lon": lon, "timezone": "auto", "population": 0,
        }
    except NetworkError:
        return None


# ------------------------------------------------------------------ weather
def _fetch_open_meteo(lat: float, lon: float) -> dict:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": _current_fields,
        "hourly": _hourly_fields,
        "daily": _daily_fields,
        "forecast_days": 7,
        "forecast_minutely_15": 8,
        "minutely_15": "precipitation,precipitation_probability",
        "past_days": 1,
        "timezone": "auto",
        "wind_speed_unit": "kmh",
        "temperature_unit": "celsius",
        "precipitation_unit": "mm",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    data = get_json(url, timeout=20, retries=2)
    return _normalise_weather(data)


def _fetch_metno_backup(lat: float, lon: float) -> dict:
    """Backup forecast from MET Norway (free, no key, global coverage)."""
    url = ("https://api.met.no/weatherapi/locationforecast/2.0/compact?"
           + urllib.parse.urlencode({"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}))
    data = get_json(url, timeout=20, retries=1)
    return _normalise_metno(data, lat, lon)


def fetch_weather(lat: float, lon: float) -> dict:
    """Fetch weather, with an automatic backup source if Open-Meteo fails."""
    try:
        return _fetch_open_meteo(lat, lon)
    except Exception as exc:  # noqa: BLE001
        try:
            fallback = _fetch_metno_backup(lat, lon)
            fallback["primary_error"] = str(exc) or exc.__class__.__name__
            return fallback
        except Exception as backup_exc:  # noqa: BLE001
            raise NetworkError(f"Open-Meteo: {exc}; backup MET Norway: {backup_exc}") from backup_exc


def _series(block: dict, key: str) -> list:
    if not isinstance(block, dict):
        return []
    return block.get(key) or []


def _normalise_weather(data: dict) -> dict:
    current = data.get("current") or {}
    hourly = data.get("hourly") or {}
    daily = data.get("daily") or {}
    now_local = current.get("time") or ""
    offset = data.get("utc_offset_seconds") or 0

    # keep only hours from now onward (48h window)
    times = _series(hourly, "time")
    yesterday_temp = None
    if now_local:
        try:
            stamp = datetime.fromisoformat(str(now_local))
            ykey = (stamp - timedelta(days=1)).strftime("%Y-%m-%dT%H")
        except ValueError:
            ykey = ""
        for i, t in enumerate(times):
            if str(t)[:13] == ykey:
                try:
                    yesterday_temp = (hourly.get("temperature_2m") or [])[i]
                except IndexError:
                    pass
                break
    start = 0
    if now_local:
        hour_key = now_local[:13]
        for i, t in enumerate(times):
            if str(t)[:13] >= hour_key:
                start = i
                break

    def hcut(key):
        return _series(hourly, key)[start:]

    # The hourly request needs one past day for yesterday's temperature, but
    # that past day also appears in the daily arrays. Start the week at the
    # place's local date so index 0 is today, not yesterday.
    daily_times = _series(daily, "time")
    today_key = str(now_local)[:10]
    if not today_key:
        today_key = (datetime.now(timezone.utc) + timedelta(seconds=offset)).date().isoformat()
    day_start = 0
    for i, day in enumerate(daily_times):
        if str(day)[:10] >= today_key:
            day_start = i
            break

    def dcut(key):
        return _series(daily, key)[day_start:]

    pressure_all = _series(hourly, "pressure_msl")
    pressure_drop = None
    if start >= 3 and start < len(pressure_all):
        now_p, past_p = pressure_all[start], pressure_all[start - 3]
        if isinstance(now_p, (int, float)) and isinstance(past_p, (int, float)):
            pressure_drop = round(float(now_p) - float(past_p), 1)

    norm = {
        "fetched_at": time.time(),
        "timezone": data.get("timezone", "UTC"),
        "tz_abbr": data.get("timezone_abbreviation", ""),
        "utc_offset": offset,
        "elevation": data.get("elevation"),
        "current": {
            "time": current.get("time"),
            "temp": current.get("temperature_2m"),
            "feels": current.get("apparent_temperature"),
            "humidity": current.get("relative_humidity_2m"),
            "dew_point": current.get("dew_point_2m"),
            "is_day": bool(current.get("is_day", 1)),
            "precip": current.get("precipitation") or 0.0,
            "rain": current.get("rain") or 0.0,
            "snow": current.get("snowfall") or 0.0,
            "snow_depth": current.get("snow_depth"),
            "code": current.get("weather_code"),
            "cloud": current.get("cloud_cover"),
            "pressure": current.get("pressure_msl") or current.get("surface_pressure"),
            "pressure_drop_3h": pressure_drop,
            "wind": current.get("wind_speed_10m"),
            "wind_dir": current.get("wind_direction_10m"),
            "gust": current.get("wind_gusts_10m"),
            "uv": current.get("uv_index"),
            "visibility": current.get("visibility"),
            "yesterday_temp": yesterday_temp,
        },
        "hourly": {
            "time": hcut("time"),
            "temp": hcut("temperature_2m"),
            "feels": hcut("apparent_temperature"),
            "precip": hcut("precipitation"),
            "prob": hcut("precipitation_probability"),
            "code": hcut("weather_code"),
            "wind": hcut("wind_speed_10m"),
            "wind_dir": hcut("wind_direction_10m"),
            "gust": hcut("wind_gusts_10m"),
            "snow": hcut("snowfall"),
            "snow_depth": hcut("snow_depth"),
            "visibility": hcut("visibility"),
            "freezing": hcut("freezing_level_height"),
            "cape": hcut("cape"),
            "uv": hcut("uv_index"),
            "pressure": hcut("pressure_msl"),
            "soil_moisture": hcut("soil_moisture_0_to_7cm"),
            "soil_temp": hcut("soil_temperature_0_to_7cm"),
            "et0": hcut("et0_fao_evapotranspiration"),
        },
        "minutely": {
            "time": _series(data.get("minutely_15") or {}, "time"),
            "precip": _series(data.get("minutely_15") or {}, "precipitation"),
            "prob": _series(data.get("minutely_15") or {}, "precipitation_probability"),
        },
        "daily": {
            "time": dcut("time"),
            "code": dcut("weather_code"),
            "tmax": dcut("temperature_2m_max"),
            "tmin": dcut("temperature_2m_min"),
            "feels_max": dcut("apparent_temperature_max"),
            "sunrise": dcut("sunrise"),
            "sunset": dcut("sunset"),
            "precip_sum": dcut("precipitation_sum"),
            "rain_sum": dcut("rain_sum"),
            "snow_sum": dcut("snowfall_sum"),
            "snow_depth_max": dcut("snow_depth_max"),
            "prob_max": dcut("precipitation_probability_max"),
            "wind_max": dcut("wind_speed_10m_max"),
            "gust_max": dcut("wind_gusts_10m_max"),
            "wind_dir": dcut("wind_direction_10m_dominant"),
            "uv_max": dcut("uv_index_max"),
        },
    }
    norm["summary"] = _build_summary(norm)
    norm["source"] = "Open-Meteo"
    norm["backup"] = False
    return norm


def _metno_code(symbol: str) -> int:
    """Map a MET Norway symbol_code to a WMO weather code."""
    s = str(symbol or "").lower()
    if not s:
        return 3
    if "thunder" in s:
        return 95
    if "sleet" in s:
        return 56 if "light" in s else 66
    if "snow" in s:
        if "heavy" in s:
            return 75
        if "light" in s or "showers" in s:
            return 71
        return 73
    if "rain" in s:
        if "heavy" in s:
            return 65
        if "light" in s:
            return 61
        return 63
    if "drizzle" in s:
        return 51
    if "fog" in s:
        return 45
    if "cloudy" in s:
        return 2 if "partly" in s else 3
    if "clear" in s or "fair" in s or "sun" in s:
        return 1 if "fair" in s else 0
    return 3


def _normalise_metno(data: dict, lat: float, lon: float) -> dict:
    """Convert a MET Norway compact forecast to the app's weather shape."""
    ts = ((data or {}).get("properties") or {}).get("timeseries") or []
    if not isinstance(ts, list) or not ts:
        raise ValueError("No timeseries in MET Norway response")
    try:
        offset_h = max(-12, min(14, int(round(float(lon) / 15.0))))
    except (TypeError, ValueError):
        offset_h = 0
    tz = timezone(timedelta(hours=offset_h))
    parsed = []
    for entry in ts[:72]:
        if not isinstance(entry, dict):
            continue
        stamp = str(entry.get("time") or "")
        try:
            dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        body = entry.get("data") or {}
        inst = ((body.get("instant") or {}).get("details") or {})
        next1 = body.get("next_1_hours") or {}
        next6 = body.get("next_6_hours") or {}
        next12 = body.get("next_12_hours") or {}
        d1 = next1.get("details") or {}
        d6 = next6.get("details") or {}
        d12 = next12.get("details") or {}
        precip = d1.get("precipitation_amount")
        if not isinstance(precip, (int, float)):
            if isinstance(d6.get("precipitation_amount"), (int, float)):
                precip = float(d6["precipitation_amount"]) / 6.0
            elif isinstance(d12.get("precipitation_amount"), (int, float)):
                precip = float(d12["precipitation_amount"]) / 12.0
            else:
                precip = 0.0
        prob = d1.get("probability_of_precipitation")
        if not isinstance(prob, (int, float)):
            prob = d6.get("probability_of_precipitation")
        symbol = ((next1.get("summary") or {}).get("symbol_code")
                  or (next6.get("summary") or {}).get("symbol_code")
                  or (next12.get("summary") or {}).get("symbol_code") or "")
        wind_ms = inst.get("wind_speed")
        wind_kmh = round(float(wind_ms) * 3.6, 1) if isinstance(wind_ms, (int, float)) else None
        # MET Norway has no snowfall field: estimate snow from the symbol and
        # liquid precipitation (about 1 mm water to 0.7 cm fresh snow).
        sym = str(symbol or "").lower()
        precip_mm = float(precip) if isinstance(precip, (int, float)) else 0.0
        if "sleet" in sym:
            snow_cm = round(precip_mm * 0.35, 2)
        elif "snow" in sym:
            snow_cm = round(precip_mm * 0.7, 2)
        else:
            snow_cm = 0.0
        parsed.append({
            "time": dt.astimezone(tz).strftime("%Y-%m-%dT%H:%M"),
            "temp": inst.get("air_temperature"),
            "humidity": inst.get("relative_humidity"),
            "dew_point": inst.get("dew_point_temperature"),
            "cloud": inst.get("cloud_area_fraction"),
            "pressure": inst.get("air_pressure_at_sea_level"),
            "wind": wind_kmh,
            "gust": round(wind_kmh * 1.25, 1) if wind_kmh is not None else None,
            "wind_dir": inst.get("wind_from_direction"),
            "precip": round(precip_mm, 2),
            "snow": snow_cm,
            "prob": round(float(prob), 0) if isinstance(prob, (int, float)) else None,
            "code": _metno_code(symbol),
        })
    if not parsed:
        raise ValueError("No usable MET Norway hours")
    first = parsed[0]
    n = len(parsed)
    hourly = {
        "time": [row["time"] for row in parsed],
        "temp": [row["temp"] for row in parsed],
        "feels": [row["temp"] for row in parsed],
        "precip": [row["precip"] for row in parsed],
        "prob": [row["prob"] for row in parsed],
        "code": [row["code"] for row in parsed],
        "wind": [row["wind"] for row in parsed],
        "wind_dir": [row["wind_dir"] for row in parsed],
        "gust": [row["gust"] for row in parsed],
        "snow": [row["snow"] for row in parsed],
        "snow_depth": [None] * n,
        "visibility": [None] * n,
        "freezing": [None] * n,
        "cape": [0.0] * n,
        "uv": [0.0] * n,
        "pressure": [row["pressure"] for row in parsed],
        "soil_moisture": [None] * n,
        "soil_temp": [None] * n,
        "et0": [None] * n,
    }
    days = []
    by_day: dict[str, list[dict]] = {}
    for row in parsed:
        by_day.setdefault(row["time"][:10], []).append(row)
    for day in sorted(by_day)[:7]:
        rows = by_day[day]
        temps = [r["temp"] for r in rows if isinstance(r["temp"], (int, float))]
        probs = [r["prob"] for r in rows if isinstance(r["prob"], (int, float))]
        winds = [r["wind"] for r in rows if isinstance(r["wind"], (int, float))]
        gusts = [r["gust"] for r in rows if isinstance(r["gust"], (int, float))]
        days.append({
            "time": day, "code": max((r["code"] for r in rows), default=3),
            "tmax": max(temps) if temps else None, "tmin": min(temps) if temps else None,
            "feels_max": max(temps) if temps else None,
            "sunrise": "", "sunset": "", "daylight_duration": None,
            "precip_sum": round(sum(r["precip"] for r in rows), 1),
            "rain_sum": round(sum(r["precip"] for r in rows), 1),
            "snow_sum": round(sum(r["snow"] for r in rows), 1), "snow_depth_max": None,
            "prob_max": max(probs) if probs else None,
            "wind_max": max(winds) if winds else None,
            "gust_max": max(gusts) if gusts else None,
            "wind_dir": rows[0].get("wind_dir"), "uv_max": None,
        })
    daily = {key: [row.get(key) for row in days] for key in (
        "time", "code", "tmax", "tmin", "feels_max", "sunrise", "sunset",
        "daylight_duration", "precip_sum", "rain_sum", "snow_sum", "snow_depth_max",
        "prob_max", "wind_max", "gust_max", "wind_dir", "uv_max")}
    norm = {
        "fetched_at": time.time(),
        "timezone": f"UTC{offset_h:+d}", "tz_abbr": f"UTC{offset_h:+d}",
        "utc_offset": offset_h * 3600, "elevation": None,
        "source": "MET Norway (backup)", "backup": True,
        "current": {
            "time": first["time"], "temp": first["temp"], "feels": first["temp"],
            "humidity": first["humidity"], "dew_point": first["dew_point"],
            "is_day": True, "precip": first["precip"], "rain": first["precip"],
            "snow": first["snow"], "snow_depth": None, "code": first["code"],
            "cloud": first["cloud"], "pressure": first["pressure"],
            "pressure_drop_3h": None, "wind": first["wind"],
            "wind_dir": first["wind_dir"], "gust": first["gust"],
            "uv": None, "visibility": None, "yesterday_temp": None,
        },
        "hourly": hourly,
        "minutely": {"time": [], "precip": [], "prob": []},
        "daily": daily,
    }
    norm["summary"] = _build_summary(norm)
    return norm


def _build_summary(weather: dict) -> dict:
    """Free-text style summary computed locally (no extra API)."""
    cur = weather.get("current", {})
    today = weather.get("daily", {})
    hi = (today.get("tmax") or [None])[0]
    lo = (today.get("tmin") or [None])[0]
    bits = []
    code = cur.get("code")
    if code is not None:
        from .theme import condition_text
        bits.append(condition_text(code))
    if hi is not None and lo is not None:
        bits.append(f"High {hi:.0f}°, low {lo:.0f}°")
    gust = cur.get("gust")
    if gust and gust >= 50:
        bits.append(f"Gusts to {gust:.0f} km/h")
    return {"short": " · ".join(bits)}


def pressure_trend(daily_wind=None) -> str:
    return "steady"


# ------------------------------------------------------------------ alerts
def _nws_point(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"


def fetch_nws_alerts(lat: float, lon: float, raise_errors: bool = False) -> list[dict]:
    """Official US alerts. Returns [] outside the US or on failure."""
    if not (24.0 <= lat <= 50.0 and -125.0 <= lon <= -66.0) and not (51.0 <= lat <= 72.0 and -170.0 <= lon <= -129.0):
        return []
    url = "https://api.weather.gov/alerts/active?" + urllib.parse.urlencode({
        "point": _nws_point(lat, lon), "status": "actual",
    })
    try:
        data = get_json(url, timeout=15, retries=1)
    except NetworkError:
        if raise_errors:
            raise
        return []
    out = []
    for feature in data.get("features") or []:
        props = feature.get("properties") or {}
        out.append({
            "id": props.get("id") or feature.get("id") or "",
            "event": props.get("event") or "Weather alert",
            "severity": (props.get("severity") or "Moderate"),
            "certainty": props.get("certainty"),
            "urgency": props.get("urgency"),
            "onset": props.get("onset") or props.get("effective"),
            "ends": props.get("ends") or props.get("expires"),
            "headline": props.get("headline") or "",
            "description": props.get("description") or "",
            "instruction": props.get("instruction") or "",
            "area": props.get("areaDesc") or "",
            "sender": props.get("senderName") or "National Weather Service",
            "source": "NWS",
            "geometry": feature.get("geometry") or {},
            "url": props.get("uri") or "https://www.weather.gov",
            "references": [str(ref.get("identifier")) for ref in (props.get("references") or [])
                           if isinstance(ref, dict) and ref.get("identifier")],
        })
    return out


def fetch_gdacs_alerts(lat: float, lon: float, radius_km: float = 600.0,
                       raise_errors: bool = False) -> list[dict]:
    """Worldwide disasters reported by GDACS (cyclones, floods, wildfires)."""
    end = utcnow().date()
    start = end - timedelta(days=14)
    url = (
        "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?"
        + urllib.parse.urlencode({
            "fromDate": start.isoformat(),
            "toDate": end.isoformat(),
            "eventlist": "TC;FL;WF;TS",
            "limit": 60,
        })
    )
    try:
        data = get_json(url, timeout=7, retries=0)
    except NetworkError:
        if raise_errors:
            raise
        return []
    out = []
    for feature in data.get("features") or []:
        props = feature.get("properties") or {}
        geom = feature.get("geometry") or {}
        coords = geom.get("coordinates") or [None, None]
        if geom.get("type") != "Point" or len(coords) < 2:
            continue
        elon, elat = coords[0], coords[1]
        if elat is None or elon is None:
            continue
        etype = (props.get("eventtype") or "").upper()
        dist = haversine_km(lat, lon, float(elat), float(elon))
        if dist > radius_km:
            continue
        if etype == "TC" and dist > 650:
            continue
        if etype == "TS" and dist > 1200:
            continue
        if etype in ("FL", "WF") and dist > 320:
            continue
        out.append({
            "id": f"gdacs-{props.get('eventtype')}-{props.get('eventid')}-{props.get('episodeid')}",
            "event": props.get("eventname") or props.get("name") or "Disaster alert",
            "name": props.get("name") or "",
            "type": props.get("eventtype") or "",
            "alertlevel": (props.get("alertlevel") or "Green"),
            "description": props.get("htmldescription") or props.get("description") or "",
            "from": props.get("fromdate"), "to": props.get("todate"),
            "lat": float(elat), "lon": float(elon), "distance_km": dist,
            "url": (props.get("url") or {}).get("report") or "https://www.gdacs.org",
            "source": "GDACS",
        })
    return out


# ------------------------------------------------------------------ radar
def fetch_radar_index() -> dict:
    data = get_json("https://api.rainviewer.com/public/weather-maps.json", timeout=15, retries=1)
    host = data.get("host") or "https://tilecache.rainviewer.com"
    radar = data.get("radar") or {}
    frames = []
    for item in (radar.get("past") or [])[-10:]:
        if item.get("path"):
            frames.append({"time": int(item["time"]), "path": item["path"]})
    for item in radar.get("nowcast") or []:
        if item.get("path"):
            frames.append({"time": int(item["time"]), "path": item["path"], "forecast": True})
    return {"host": host, "frames": frames, "generated": data.get("generated")}


# ------------------------------------------------------------------ tiles
def fetch_bytes(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
        return resp.read()


def parallel_map(func, items, workers: int = 6):
    """Run func over items with a thread pool and return results in order."""
    results = [None] * len(items)
    lock = threading.Lock()
    index = [0]

    def worker():
        while True:
            with lock:
                i = index[0]
                index[0] += 1
            if i >= len(items):
                return
            try:
                results[i] = func(items[i])
            except Exception:
                results[i] = None

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(workers, max(1, len(items))))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def sunrise_sunset_today(weather: dict):
    try:
        sr = datetime.fromisoformat(weather["daily"]["sunrise"][0])
        ss = datetime.fromisoformat(weather["daily"]["sunset"][0])
        return sr, ss
    except (KeyError, IndexError, TypeError, ValueError):
        return None, None


# ------------------------------------------------------------------ air / sea
_AIR_FIELDS = (
    "european_aqi,us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide,sulphur_dioxide,"
    "carbon_monoxide,alder_pollen,birch_pollen,grass_pollen,mugwort_pollen,"
    "olive_pollen,ragweed_pollen"
)
POLLEN_FIELDS = ("grass_pollen", "birch_pollen", "alder_pollen", "olive_pollen",
                 "ragweed_pollen", "mugwort_pollen")
_AIR_HOURLY = ("european_aqi,us_aqi,pm2_5,grass_pollen,birch_pollen,alder_pollen,"
               "olive_pollen,ragweed_pollen,mugwort_pollen")


def fetch_air(lat: float, lon: float) -> dict | None:
    """Air quality and pollen. Free, no key. Pollen is only in Europe."""
    url = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urllib.parse.urlencode({
        "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
        "current": _AIR_FIELDS, "hourly": _AIR_HOURLY,
        "forecast_days": 3, "timezone": "auto",
    })
    try:
        data = get_json(url, timeout=12, retries=1)
    except NetworkError:
        return None
    current = data.get("current") or {}
    if not current:
        return None
    hourly = data.get("hourly") or {}
    keys = [k for k in _AIR_HOURLY.split(",") if k]
    # An outage can return a block of zeros. That is not clean air. Mark it as
    # unavailable so the health page can show "No data" or a last good reading.
    measures = [current.get(k) for k in ("european_aqi", "us_aqi", "pm2_5", "pm10", "ozone")]
    numbers = [v for v in measures if isinstance(v, (int, float))]
    unavailable = not numbers or all(float(v) == 0.0 for v in numbers)
    result = {"current": current, "timezone": data.get("timezone", "UTC"),
              "hourly": {"time": hourly.get("time") or [],
                         **{key: hourly.get(key) or [] for key in keys}},
              "fetched_at": time.time(), "observed_at": current.get("time") or "",
              "unavailable": bool(unavailable), "source": "Open-Meteo"}
    return result



# ------------------------------------------------------------------ forecast aids
_CONF_MODELS = ("ecmwf_ifs025", "gfs_seamless", "icon_seamless")
_CONF_CACHE: dict[tuple, tuple[float, dict | None]] = {}
_CLIMATE_CACHE: dict[tuple, tuple[float, dict | None]] = {}
_CACHE_LOCK = threading.Lock()


def fetch_confidence(lat: float, lon: float) -> dict | None:
    """How much three forecast systems disagree, day by day. Free, no key."""
    key = (round(lat, 2), round(lon, 2), datetime.now().date().isoformat())
    with _CACHE_LOCK:
        hit = _CONF_CACHE.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    params = {
        "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
        "daily": "temperature_2m_max,precipitation_sum",
        "models": ",".join(_CONF_MODELS),
        "forecast_days": 7, "timezone": "auto",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, timeout=15, retries=1)
    except NetworkError:
        return None
    daily = data.get("daily") or {}
    dates = daily.get("time") or []
    by_date = {}
    overall = "high"
    worst_date = ""
    worst_spread = 0.0
    order = {"high": 0, "medium": 1, "low": 2}
    for i, date in enumerate(dates[:7]):
        temps, rains = [], []
        for model in _CONF_MODELS:
            temp = (daily.get(f"temperature_2m_max_{model}") or [None])[i]
            rain = (daily.get(f"precipitation_sum_{model}") or [None])[i]
            if isinstance(temp, (int, float)):
                temps.append(float(temp))
            if isinstance(rain, (int, float)):
                rains.append(float(rain))
        if len(temps) < 2:
            continue
        spread = max(temps) - min(temps)
        rain_spread = (max(rains) - min(rains)) if len(rains) >= 2 else 0.0
        if spread <= 2.0 and rain_spread <= 3.0:
            level = "high"
        elif spread <= 4.0 and rain_spread <= 8.0:
            level = "medium"
        else:
            level = "low"
        if order[level] > order[overall]:
            overall = level
        if spread >= worst_spread:
            worst_spread = spread
            worst_date = str(date)
        by_date[str(date)] = {"temp": round(spread, 1), "rain": round(rain_spread, 1),
                              "level": level}
    if not by_date:
        return None
    result = {"level": overall, "by_date": by_date, "worst": worst_date,
              "spread": round(worst_spread, 1), "models": len(_CONF_MODELS)}
    with _CACHE_LOCK:
        _CONF_CACHE[key] = (time.time(), result)
    return result


def _climate_year(lat: float, lon: float, start: datetime, year: int) -> dict | None:
    try:
        first = start.replace(year=year)
    except ValueError:  # 29 February
        first = start.replace(year=year, day=28)
    last = first + timedelta(days=6)
    params = {
        "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
        "start_date": first.date().isoformat(), "end_date": last.date().isoformat(),
        "daily": "temperature_2m_max,precipitation_sum", "timezone": "auto",
    }
    url = "https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, timeout=15, retries=1)
    except NetworkError:
        return None
    daily = data.get("daily") or {}
    temps = [v for v in (daily.get("temperature_2m_max") or []) if isinstance(v, (int, float))]
    rains = [v for v in (daily.get("precipitation_sum") or []) if isinstance(v, (int, float))]
    if len(temps) < 4:
        return None
    return {"temp": sum(temps) / len(temps), "rain": sum(rains) if rains else 0.0}


def fetch_climate(lat: float, lon: float) -> dict | None:
    """Compare the next week with the same week in the past ten years.

    Uses the free Open-Meteo archive. The result stays in memory for a week,
    so the ten small requests run rarely.
    """
    today = datetime.now().date()
    key = (round(lat, 2), round(lon, 2), today.isoformat())
    with _CACHE_LOCK:
        hit = _CLIMATE_CACHE.get(key)
    if hit and time.time() - hit[0] < 7 * 86400:
        return hit[1]
    start = datetime.combine(today, datetime.min.time())
    years = list(range(today.year - 10, today.year))
    results = parallel_map(lambda year: _climate_year(lat, lon, start, year), years, workers=4)
    usable = [r for r in results if r]
    if len(usable) < 5:
        return None
    result = {
        "temp": round(sum(r["temp"] for r in usable) / len(usable), 1),
        "rain": round(sum(r["rain"] for r in usable) / len(usable), 1),
        "years": len(usable),
        "first_year": years[0],
        "last_year": years[-1],
    }
    with _CACHE_LOCK:
        _CLIMATE_CACHE[key] = (time.time(), result)
    return result


def fetch_marine(lat: float, lon: float) -> dict | None:
    """Wave and sea data from the free Open-Meteo marine model."""
    url = "https://marine-api.open-meteo.com/v1/marine?" + urllib.parse.urlencode({
        "latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}",
        "current": "wave_height,wave_period,wave_direction,sea_surface_temperature",
        "timezone": "auto",
    })
    try:
        data = get_json(url, timeout=12, retries=0)
    except NetworkError:
        return None
    current = data.get("current") or {}
    if not any(current.get(k) is not None for k in
               ("wave_height", "wave_period", "sea_surface_temperature")):
        return None
    return {"current": current, "timezone": data.get("timezone", "UTC")}


# ------------------------------------------------------------------ official extra feeds
def _in_us(lat: float, lon: float) -> bool:
    return (24.0 <= lat <= 50.0 and -125.0 <= lon <= -66.0) or \
           (51.0 <= lat <= 72.0 and -170.0 <= lon <= -129.0)


def _in_canada(lat: float, lon: float) -> bool:
    return 41.0 <= lat <= 84.0 and -141.0 <= lon <= -52.0


def _ring_has(ring, x: float, y: float) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _geometry_has(geometry: dict, lon: float, lat: float) -> bool:
    if not isinstance(geometry, dict):
        return True
    kind = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if kind == "Polygon":
        return bool(coords) and _ring_has(coords[0], lon, lat)
    if kind == "MultiPolygon":
        return any(poly and _ring_has(poly[0], lon, lat) for poly in coords)
    return True


def fetch_spc(lat: float, lon: float) -> dict | None:
    """US Storm Prediction Center Day 1 outlook for the point.

    Returns the strongest risk area that contains the place, or None.
    """
    if not _in_us(lat, lon):
        return None
    url = "https://www.spc.noaa.gov/products/outlook/day1otlk_cat.nolyr.geojson"
    try:
        data = get_json(url, timeout=20, retries=1)
    except NetworkError:
        return None
    best = None
    for feature in data.get("features") or []:
        props = feature.get("properties") or {}
        dn = props.get("DN")
        label = (props.get("LABEL") or "").upper()
        if not isinstance(dn, (int, float)) or dn < 4:
            continue
        if not _geometry_has(feature.get("geometry") or {}, lon, lat):
            continue
        if best is None or dn > best.get("dn", 0):
            best = {
                "dn": int(dn), "label": label,
                "name": props.get("LABEL2") or label,
                "valid": props.get("VALID_ISO") or "",
                "expire": props.get("EXPIRE_ISO") or "",
            }
    return best


def _iso_after(value: str, when: datetime) -> bool:
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp > when


def fetch_eccc_alerts(lat: float, lon: float, raise_errors: bool = False) -> list[dict]:
    """Official Environment Canada weather alerts near the point."""
    if not _in_canada(lat, lon):
        return []
    bbox = f"{lon - 1.0:.3f},{lat - 0.7:.3f},{lon + 1.0:.3f},{lat + 0.7:.3f}"
    url = "https://api.weather.gc.ca/collections/weather-alerts/items?" + urllib.parse.urlencode({
        "f": "json", "limit": 100, "bbox": bbox,
    })
    try:
        data = get_json(url, timeout=20, retries=1)
    except NetworkError:
        if raise_errors:
            raise
        return []
    now = utcnow()
    out = []
    for feature in data.get("features") or []:
        props = feature.get("properties") or {}
        status = (props.get("status_en") or "").lower()
        if status in ("ended", "cancelled"):
            continue
        if not _iso_after(props.get("expiration_datetime") or "", now):
            continue
        if not _geometry_has(feature.get("geometry") or {}, lon, lat):
            continue
        out.append(dict(props))
    return out
