"""Read live values from a personal weather station.

Supported inputs:
  * A local JSON file with normalized keys such as ``temp_c`` or ``temp_f``.
  * A local HTTP(S) JSON endpoint, for example an Ecowitt gateway at
    ``http://192.168.1.50/get_livedata_info``.
  * Ecowitt ``get_livedata_info`` payloads (``common_list``, ``wh25`` and
    ``rain`` / ``piezoRain``).
  * WeatherFlow Tempest observation payloads (``obs`` with dictionaries, or
    the compact UDP list form).

The normalized readings use metric units. ``rain_mm`` is rain rate (mm/h) when
the station supplies a rate, and otherwise the current event or day total.
No third-party modules are needed.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "WeatherAlertMonitor (+https://github.com/MeltdownCore/weather-alert-monitor)"
_MAX_BYTES = 2 * 1024 * 1024
_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")

# Ecowitt get_livedata_info common_list IDs.
_ECO_OUTTEMP = 0x02
_ECO_INHUMI = 0x06
_ECO_OUTHUMI = 0x07
_ECO_ABSBARO = 0x08
_ECO_RELBARO = 0x09
_ECO_WINDSPEED = 0x0B
_ECO_GUSTSPEED = 0x0C
_ECO_RAINEVENT = 0x0D
_ECO_RAINRATE = 0x0E
_ECO_RAINDAY = 0x10

# Tempest UDP obs_st array order (first fields only).
_TEMPEST_FIELDS = (
    "timestamp", "wind_lull", "wind_avg", "wind_gust", "wind_direction",
    "station_pressure", "sea_level_pressure", "relative_humidity",
    "air_temperature", "dew_point",
)


# ---------------------------------------------------------------- helpers
def _number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", ".")
        match = _NUM_RE.search(text)
        if match:
            try:
                return float(match.group(0))
            except ValueError:
                return None
    return None


def _value_and_unit(value, fallback_unit: str = "") -> tuple[float | None, str]:
    """Split strings like ``"2.3 m/s"`` or ``"62%"`` into number and unit."""
    if isinstance(value, bool) or value is None:
        return None, ""
    if isinstance(value, (int, float)):
        return float(value), str(fallback_unit or "").strip().lower()
    text = str(value).strip()
    match = _NUM_RE.search(text)
    if not match:
        return None, ""
    number = _number(match.group(0))
    unit = text[match.end():].strip().lower()
    if not unit:
        unit = str(fallback_unit or "").strip().lower()
    return number, unit


def _temp_c(value, fallback_unit: str = "") -> float | None:
    number, unit = _value_and_unit(value, fallback_unit)
    if number is None:
        return None
    if unit in ("f", "°f", "℉", "fahrenheit"):
        return (number - 32.0) * 5.0 / 9.0
    if unit in ("", "c", "°c", "℃", "celsius"):
        return number
    return None


def _speed_kmh(value, fallback_unit: str = "") -> float | None:
    number, unit = _value_and_unit(value, fallback_unit)
    if number is None:
        return None
    if unit in ("m/s", "mps", "ms"):
        return number * 3.6
    if unit in ("mph", "mi/h"):
        return number * 1.609344
    if unit in ("kn", "kt", "kts", "knot", "knots"):
        return number * 1.852
    if unit in ("", "km/h", "kmh", "kph"):
        return number
    return None


def _pressure_hpa(value, fallback_unit: str = "") -> float | None:
    number, unit = _value_and_unit(value, fallback_unit)
    if number is None:
        return None
    if unit in ("inhg", "in"):
        return number * 33.8638866667
    if unit in ("mmhg", "mm"):
        return number * 1.33322387415
    if unit in ("", "hpa", "mb", "mbar"):
        return number
    return None


def _rain_mm(value, fallback_unit: str = "") -> float | None:
    number, unit = _value_and_unit(value, fallback_unit)
    if number is None:
        return None
    if unit in ("in", "in/h", "in/hr", "inch", "inches", "in/hrs"):
        return number * 25.4
    if unit in ("", "mm", "mm/h", "mm/hr", "mmh", "mm/hrs", "mm/hr."):
        return number
    return None


def _humidity(value, fallback_unit: str = "") -> float | None:
    number, unit = _value_and_unit(value, fallback_unit)
    if number is None:
        return None
    if unit not in ("", "%", "percent", "rh"):
        return None
    if number < 0 or number > 100:
        return None
    return number


def _clean(data: dict) -> dict:
    """Keep only filled normalized readings, rounded to two decimals."""
    out: dict = {}
    for key in ("temp_c", "humidity", "wind_kmh", "gust_kmh", "rain_mm", "pressure_hpa",
                "indoor_temp_c", "indoor_humidity"):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = round(float(value), 2)
    if data.get("observed_at"):
        out["observed_at"] = str(data["observed_at"])
    return out


def _epoch_to_iso(value) -> str:
    number = _number(value)
    if number is None:
        return ""
    if number > 1e12:  # milliseconds
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return ""


# ---------------------------------------------------------------- parsers
def _parse_ecowitt_common(common) -> dict:
    out: dict = {}
    if not isinstance(common, list):
        return out
    values: dict[int, dict] = {}
    for item in common:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        raw_id = str(item.get("id")).strip().lower()
        try:
            code = int(raw_id, 16) if raw_id.startswith("0x") else int(raw_id, 10)
        except ValueError:
            continue
        values[code] = item

    def get(code):
        item = values.get(code)
        if not item:
            return None, ""
        return item.get("val"), item.get("unit") or ""

    val, unit = get(_ECO_OUTTEMP)
    if val is not None:
        temp = _temp_c(val, unit)
        if temp is not None:
            out["temp_c"] = temp
    # Outdoor humidity (0x07) and indoor humidity (0x06). Fall back to the
    # indoor sensor for ``humidity`` when no outdoor humidity exists.
    out_val, out_unit = get(_ECO_OUTHUMI)
    in_val, in_unit = get(_ECO_INHUMI)
    out_rh = _humidity(out_val, out_unit) if out_val is not None else None
    in_rh = _humidity(in_val, in_unit) if in_val is not None else None
    if in_rh is not None:
        out["indoor_humidity"] = in_rh
    if out_rh is not None:
        out["humidity"] = out_rh
    elif in_rh is not None:
        out["humidity"] = in_rh
    # Prefer relative (sea-level) pressure (0x09); fall back to absolute (0x08).
    for code in (_ECO_RELBARO, _ECO_ABSBARO):
        val, unit = get(code)
        if val is not None:
            pressure = _pressure_hpa(val, unit)
            if pressure is not None:
                out["pressure_hpa"] = pressure
                break
    val, unit = get(_ECO_WINDSPEED)
    if val is not None:
        speed = _speed_kmh(val, unit)
        if speed is not None:
            out["wind_kmh"] = speed
    val, unit = get(_ECO_GUSTSPEED)
    if val is not None:
        gust = _speed_kmh(val, unit)
        if gust is not None:
            out["gust_kmh"] = gust
    # Rain rate (0x0E) is the most useful value for rules; fall back to event
    # (0x0D) and day (0x10) totals when no rate is present.
    for code in (_ECO_RAINRATE, _ECO_RAINEVENT, _ECO_RAINDAY):
        val, unit = get(code)
        if val is None:
            continue
        rain = _rain_mm(val, unit)
        if rain is not None:
            out["rain_mm"] = rain
            break
    return out


def _parse_ecowitt_rain(groups) -> float | None:
    found: dict[int, float] = {}
    for group in groups:
        if not isinstance(group, list):
            continue
        for item in group:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            raw_id = str(item.get("id")).strip().lower()
            try:
                code = int(raw_id, 16) if raw_id.startswith("0x") else int(raw_id, 10)
            except ValueError:
                continue
            if code not in (_ECO_RAINRATE, _ECO_RAINEVENT, _ECO_RAINDAY):
                continue
            rain = _rain_mm(item.get("val"), item.get("unit") or "")
            if rain is not None and code not in found:
                found[code] = rain
    for code in (_ECO_RAINRATE, _ECO_RAINEVENT, _ECO_RAINDAY):
        if code in found:
            return found[code]
    return None


def _parse_ecowitt_wh25(wh25) -> dict:
    out: dict = {}
    if not isinstance(wh25, list):
        return out
    for item in wh25:
        if not isinstance(item, dict):
            continue
        unit = item.get("unit") or ""
        hum_unit = item.get("humidity_unit") or ""
        out_temp = None
        for key in ("outtemp", "outdoor_temp"):
            if item.get(key) is not None:
                out_temp = _temp_c(item.get(key), unit)
                if out_temp is not None:
                    out["temp_c"] = out_temp
                    break
        in_temp = None
        for key in ("intemp", "indoor_temp", "temp_in"):
            if item.get(key) is not None:
                in_temp = _temp_c(item.get(key), unit)
                if in_temp is not None:
                    out["indoor_temp_c"] = in_temp
                    break
        if out_temp is None and in_temp is not None:
            # Keep older consoles working: with only an indoor sensor, show it
            # as the main temperature as before.
            out["temp_c"] = in_temp
        out_hum = None
        for key in ("outhumi", "outdoor_humidity"):
            if item.get(key) is not None:
                out_hum = _humidity(item.get(key), hum_unit)
                if out_hum is not None:
                    out["humidity"] = out_hum
                    break
        in_hum = None
        for key in ("inhumi", "indoor_humidity"):
            if item.get(key) is not None:
                in_hum = _humidity(item.get(key), hum_unit)
                if in_hum is not None:
                    out["indoor_humidity"] = in_hum
                    break
        if out_hum is None and in_hum is not None:
            out["humidity"] = in_hum
        for key in ("rel", "relbaro", "relative_pressure", "abs", "absbaro"):
            if item.get(key) is not None:
                pressure = _pressure_hpa(item.get(key), item.get("pressure_unit") or "")
                if pressure is not None:
                    out["pressure_hpa"] = pressure
                    break
        if out:
            break
    return out


def _parse_ecowitt(payload: dict) -> dict:
    out: dict = {}
    out.update(_parse_ecowitt_common(payload.get("common_list")))
    rain = _parse_ecowitt_rain([payload.get("rain"), payload.get("piezoRain")])
    if rain is not None and "rain_mm" not in out:
        out["rain_mm"] = rain
    wh = _parse_ecowitt_wh25(payload.get("wh25"))
    for key, value in wh.items():
        out.setdefault(key, value)
    # Some gateways also expose a timestamp with the live data.
    for key in ("time", "timestamp", "observed_at"):
        if payload.get(key):
            out["observed_at"] = payload[key]
            break
    return out


def _parse_tempest(payload: dict) -> dict:
    obs = payload.get("obs")
    if not isinstance(obs, list) or not obs:
        return {}
    items = []
    for row in obs:
        if isinstance(row, dict):
            items.append(row)
        elif isinstance(row, (list, tuple)) and len(row) >= len(_TEMPEST_FIELDS):
            items.append({name: row[i] for i, name in enumerate(_TEMPEST_FIELDS)})
    if not items:
        return {}
    # Use the newest observation if the payload contains several.
    def stamp(row):
        value = _number(row.get("timestamp"))
        if value is None:
            return 0.0
        return value / 1000.0 if value > 1e12 else value

    latest = max(items, key=stamp)
    out: dict = {}
    temp = _temp_c(latest.get("air_temperature"))
    if temp is not None:
        out["temp_c"] = temp
    humidity = _humidity(latest.get("relative_humidity"))
    if humidity is not None:
        out["humidity"] = humidity
    wind = _speed_kmh(latest.get("wind_avg"), "m/s")
    if wind is not None:
        out["wind_kmh"] = wind
    gust = _speed_kmh(latest.get("wind_gust"), "m/s")
    if gust is not None:
        out["gust_kmh"] = gust
    # Tempest reports rain rate in mm/h when rain_rate is present; precip is
    # the amount (mm) from the previous minute.
    for key in ("rain_rate", "precip"):
        if latest.get(key) is not None:
            rain = _rain_mm(latest.get(key), "mm")
            if rain is not None:
                out["rain_mm"] = rain
                break
    pressure = _pressure_hpa(latest.get("station_pressure"))
    if pressure is None:
        pressure = _pressure_hpa(latest.get("sea_level_pressure"))
    if pressure is not None:
        out["pressure_hpa"] = pressure
    if latest.get("timestamp") is not None:
        iso = _epoch_to_iso(latest.get("timestamp"))
        if iso:
            out["observed_at"] = iso
    return out


def _parse_generic(payload: dict) -> dict:
    out: dict = {}
    if payload.get("temp_c") is not None:
        value = _temp_c(payload.get("temp_c"), "c")
    elif payload.get("temp_f") is not None:
        value = _temp_c(payload.get("temp_f"), "f")
    elif payload.get("temperature") is not None:
        # Bare "temperature" has no unit; the normalized file format is metric.
        value = _temp_c(payload.get("temperature"), "c")
    elif payload.get("air_temperature") is not None:
        value = _temp_c(payload.get("air_temperature"), "c")
    else:
        value = None
    if value is not None:
        out["temp_c"] = value

    humidity = None
    for key in ("humidity", "relative_humidity"):
        if payload.get(key) is not None:
            humidity = _humidity(payload.get(key))
            if humidity is not None:
                break
    if humidity is not None:
        out["humidity"] = humidity

    indoor_temp = None
    for key, unit in (("indoor_temp_c", "c"), ("temp_in_c", "c"), ("room_temp_c", "c"),
                      ("indoor_temperature", "c"), ("indoor_temp_f", "f"),
                      ("temp_in_f", "f")):
        if payload.get(key) is not None:
            indoor_temp = _temp_c(payload.get(key), unit)
            if indoor_temp is not None:
                break
    if indoor_temp is not None:
        out["indoor_temp_c"] = indoor_temp
    indoor_humidity = None
    for key in ("indoor_humidity", "indoor_humidity_pct", "room_humidity", "humidity_in"):
        if payload.get(key) is not None:
            indoor_humidity = _humidity(payload.get(key))
            if indoor_humidity is not None:
                break
    if indoor_humidity is not None:
        out["indoor_humidity"] = indoor_humidity

    if payload.get("wind_kmh") is not None:
        value = _speed_kmh(payload.get("wind_kmh"), "km/h")
    elif payload.get("wind_mph") is not None:
        value = _speed_kmh(payload.get("wind_mph"), "mph")
    elif payload.get("wind_speed_kmh") is not None:
        value = _speed_kmh(payload.get("wind_speed_kmh"), "km/h")
    elif payload.get("wind_speed") is not None:
        value = _speed_kmh(payload.get("wind_speed"), "km/h")
    else:
        value = None
    if value is not None:
        out["wind_kmh"] = value

    if payload.get("gust_kmh") is not None:
        value = _speed_kmh(payload.get("gust_kmh"), "km/h")
    elif payload.get("gust_mph") is not None:
        value = _speed_kmh(payload.get("gust_mph"), "mph")
    elif payload.get("wind_gust_kmh") is not None:
        value = _speed_kmh(payload.get("wind_gust_kmh"), "km/h")
    elif payload.get("gust") is not None:
        value = _speed_kmh(payload.get("gust"), "km/h")
    else:
        value = None
    if value is not None:
        out["gust_kmh"] = value

    for key in ("rain_mm", "rain_rate_mm", "rain_rate", "precip_mm"):
        if payload.get(key) is not None:
            rain = _rain_mm(payload.get(key), "mm")
            if rain is not None:
                out["rain_mm"] = rain
                break
    for key in ("pressure_hpa", "station_pressure", "pressure"):
        if payload.get(key) is not None:
            pressure = _pressure_hpa(payload.get(key), "hpa")
            if pressure is not None:
                out["pressure_hpa"] = pressure
                break
    for key in ("observed_at", "time", "timestamp"):
        if payload.get(key):
            out["observed_at"] = payload[key]
            break
    return out


def parse_payload(data) -> dict:
    """Convert a station payload into normalized metric readings.

    Returns a dict with any of ``temp_c``, ``humidity``, ``wind_kmh``,
    ``gust_kmh``, ``rain_mm``, ``pressure_hpa`` and ``observed_at``. Returns
    ``{}`` when the shape is not recognized or no readings are present.
    """
    if not isinstance(data, dict):
        return {}
    # Ecowitt get_livedata_info.
    if any(key in data for key in ("common_list", "wh25", "rain", "piezoRain")):
        parsed = _parse_ecowitt(data)
        if parsed:
            return _clean(parsed)
    # WeatherFlow Tempest.
    if isinstance(data.get("obs"), list):
        parsed = _parse_tempest(data)
        if parsed:
            return _clean(parsed)
    parsed = _parse_generic(data)
    return _clean(parsed)


# ---------------------------------------------------------------- fetch
def _load_json_url(url: str, timeout: float) -> dict:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(_MAX_BYTES + 1)
    if len(body) > _MAX_BYTES:
        raise ValueError("Station response is too large")
    return json.loads(body.decode("utf-8", "replace"))


def _load_json_file(path: Path) -> dict:
    if not path.is_file():
        raise OSError(f"File not found: {path}")
    if path.stat().st_size > _MAX_BYTES:
        raise ValueError("Station file is too large")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def fetch_station(source: str, timeout: float = 6.0) -> dict:
    """Read one weather station sample from a URL or a JSON file.

    Never raises for network, file or format errors. On success the result
    contains the normalized readings plus ``ok`` (True), ``source``,
    ``fetched_at`` (epoch seconds) and ``error`` (""). On failure it contains
    ``ok`` (False), ``source``, ``fetched_at`` and a short ``error`` message.
    """
    source = str(source or "").strip()
    now = time.time()
    if not source:
        return {"ok": False, "source": source, "fetched_at": now,
                "error": "Station source is empty"}
    try:
        parsed_url = urllib.parse.urlparse(source)
        scheme = parsed_url.scheme.lower()
        is_windows_path = len(source) >= 2 and source[1] == ":" and source[0].isalpha()
        if scheme in ("http", "https"):
            if not parsed_url.netloc:
                raise ValueError("Station URL has no host")
            payload = _load_json_url(source, float(timeout))
        elif scheme and not is_windows_path:
            raise ValueError("Only http(s) URLs or local JSON files are supported")
        else:
            payload = _load_json_file(Path(source))
        parsed = parse_payload(payload)
        if not parsed:
            raise ValueError("No station readings found in the response")
        result = dict(parsed)
        result.update({"ok": True, "source": source, "fetched_at": now, "error": ""})
        return result
    except urllib.error.HTTPError as exc:
        error = f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        error = f"Connection failed: {reason}"
    except TimeoutError:
        error = "Connection timed out"
    except json.JSONDecodeError as exc:
        error = f"Invalid JSON: {exc.msg}"
    except (ValueError, OSError) as exc:
        error = str(exc) or exc.__class__.__name__
    except Exception as exc:  # pragma: no cover - defensive for odd payloads
        error = f"Station error: {exc}"
    return {"ok": False, "source": source, "fetched_at": now, "error": error}


# ---------------------------------------------------------------- freshness / display
def is_fresh(data, max_age_seconds: float = 1800) -> bool:
    """True when the sample is OK and younger than ``max_age_seconds``.

    The measured ``observed_at`` time wins over the download time. This keeps
    a cached or repeated old reading from looking live after a new fetch.
    """
    if not isinstance(data, dict) or data.get("ok") is False:
        return False
    now = time.time()
    observed = data.get("observed_at")
    if observed:
        try:
            parsed = datetime.fromisoformat(str(observed).replace("Z", "+00:00"))
        except ValueError:
            return False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = now - parsed.timestamp()
        return -300.0 <= age <= float(max_age_seconds)
    stamp = data.get("fetched_at")
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
        age = now - float(stamp)
        return -300.0 <= age <= float(max_age_seconds)
    return False


def station_summary(data: dict, temp_unit: str = "c", wind_unit: str = "kmh") -> str:
    """Short one-line summary for the UI, using the chosen display units."""
    if not isinstance(data, dict) or data.get("ok") is False:
        return ""
    parts = []
    temp = data.get("temp_c")
    if isinstance(temp, (int, float)):
        shown = temp * 9 / 5 + 32 if temp_unit == "f" else temp
        suffix = "°F" if temp_unit == "f" else "°C"
        parts.append(f"{shown:.1f}{suffix}")
    wind = data.get("wind_kmh")
    if isinstance(wind, (int, float)):
        factor = {"mph": 0.621371, "ms": 1 / 3.6, "kn": 0.539957}.get(wind_unit, 1.0)
        label = {"mph": "mph", "ms": "m/s", "kn": "kn"}.get(wind_unit, "km/h")
        parts.append(f"{wind * factor:.0f} {label}")
    rain = data.get("rain_mm")
    if isinstance(rain, (int, float)):
        parts.append(f"{rain:.1f} mm")
    return " · ".join(parts)
