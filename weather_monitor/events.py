"""Local event weather watch: one-time plans and their forecast risk.

Plans are stored in a small JSON file in the app data folder. All checks are
local and use the forecast data that the app already downloads.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config

_LOCK = threading.RLock()
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _path() -> Path:
    return Path(config.DATA_DIR) / "events.json"


def _sort_key(event: dict) -> tuple[str, str, str]:
    return (str(event.get("date") or ""), str(event.get("start") or ""),
            str(event.get("name") or "").lower())


def _normalise(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    for item in raw:
        if not isinstance(item, dict):
            continue
        date_text = str(item.get("date") or "").strip()[:10]
        try:
            date.fromisoformat(date_text)
        except ValueError:
            continue
        if date_text < yesterday:
            continue
        start = str(item.get("start") or "").strip()
        end = str(item.get("end") or "").strip()
        if not _TIME_RE.match(start) or not _TIME_RE.match(end) or end <= start:
            continue
        name = " ".join(str(item.get("name") or "").split())[:80]
        if not name:
            continue
        out.append({
            "id": str(item.get("id") or uuid.uuid4().hex[:12]),
            "name": name,
            "place_key": str(item.get("place_key") or ""),
            "place_name": str(item.get("place_name") or ""),
            "date": date_text,
            "start": start,
            "end": end,
            "created": item.get("created") or int(time.time()),
        })
    out.sort(key=_sort_key)
    return out


def _write(events: list[dict]) -> None:
    path = _path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def load_events() -> list[dict]:
    """Load plans, drop plans older than yesterday, and sort by start."""
    with _LOCK:
        path = _path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        before = len(raw) if isinstance(raw, list) else 0
        events = _normalise(raw)
        if path.exists() and (len(events) != before or not isinstance(raw, list)):
            _write(events)
        return events


def save_events(events: list[dict]) -> None:
    with _LOCK:
        _write(_normalise(events))


def _validate_input(name: str, place_key: str, date_text: str,
                    start: str, end: str) -> tuple[str, str, str, str]:
    name = " ".join(str(name or "").split())
    if not name:
        raise ValueError("Event name is required.")
    if len(name) > 80:
        raise ValueError("Event name must be 80 characters or fewer.")
    date_text = str(date_text or "").strip()
    try:
        parsed = date.fromisoformat(date_text)
    except ValueError as exc:
        raise ValueError("Date must use YYYY-MM-DD.") from exc
    if len(date_text) != 10 or parsed.isoformat() != date_text:
        raise ValueError("Date must use YYYY-MM-DD.")
    if parsed < date.today():
        raise ValueError("Date cannot be in the past.")
    start = str(start or "").strip()
    end = str(end or "").strip()
    if not _TIME_RE.match(start):
        raise ValueError("Start time must use HH:MM.")
    if not _TIME_RE.match(end):
        raise ValueError("End time must use HH:MM.")
    if end <= start:
        raise ValueError("End time must be after the start time.")
    return name, str(place_key or "").strip(), date_text, start, end


def add_event(name: str, place_key: str, place_name: str, date: str,
              start: str, end: str) -> dict:
    name, place_key, date_text, start, end = _validate_input(
        name, place_key, date, start, end)
    event = {
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "place_key": place_key,
        "place_name": str(place_name or "").strip(),
        "date": date_text,
        "start": start,
        "end": end,
        "created": int(time.time()),
    }
    with _LOCK:
        events = load_events()
        events.append(event)
        events.sort(key=_sort_key)
        _write(events)
    return event


def remove_event(event_id: str) -> bool:
    target = str(event_id or "")
    if not target:
        return False
    with _LOCK:
        events = load_events()
        kept = [event for event in events if event.get("id") != target]
        if len(kept) == len(events):
            return False
        _write(kept)
        return True


# ------------------------------------------------------------------ forecast checks
def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _series(hourly: dict, key: str) -> list:
    values = hourly.get(key)
    return values if isinstance(values, list) else []


def event_window_weather(event: dict, weather: dict | None) -> dict:
    """Return forecast extremes for the event hours.

    Hourly stamps are normally like ``2026-12-20T14:00``. The start and end
    hour are both included. Missing arrays or missing values are safe.
    """
    result = {
        "found": False, "hours": 0, "max_prob": None, "max_precip": None,
        "total_precip": None, "total_snow": None, "max_gust": None,
        "max_wind": None, "max_temp": None, "min_temp": None,
        "max_uv": None, "max_code": None,
    }
    if not isinstance(event, dict) or not isinstance(weather, dict):
        return result
    day = str(event.get("date") or "")[:10]
    start = str(event.get("start") or "")
    end = str(event.get("end") or "")
    if not day or not _TIME_RE.match(start) or not _TIME_RE.match(end) or end <= start:
        return result
    hourly = weather.get("hourly")
    if not isinstance(hourly, dict):
        return result
    times = hourly.get("time")
    if not isinstance(times, list) or not times:
        return result
    indices = []
    for index, stamp in enumerate(times):
        text = str(stamp or "")
        stamp_day = text[:10]
        stamp_time = text[11:16]
        if stamp_day == day and start <= stamp_time <= end:
            indices.append(index)
    if not indices:
        return result

    def collect(key: str) -> list[float]:
        values = _series(hourly, key)
        out = []
        for index in indices:
            if index < len(values):
                number = _number(values[index])
                if number is not None:
                    out.append(number)
        return out

    def maximum(values: list[float]):
        return max(values) if values else None

    def minimum(values: list[float]):
        return min(values) if values else None

    probs = collect("prob")
    precips = collect("precip")
    snows = collect("snow")
    gusts = collect("gust")
    winds = collect("wind")
    temps = collect("temp")
    uvs = collect("uv")
    codes = collect("code")
    result.update({
        "found": True,
        "hours": len(indices),
        "max_prob": maximum(probs),
        "max_precip": maximum(precips),
        "total_precip": round(sum(precips), 2) if precips else None,
        "total_snow": round(sum(snows), 2) if snows else None,
        "max_gust": maximum(gusts),
        "max_wind": maximum(winds),
        "max_temp": maximum(temps),
        "min_temp": minimum(temps),
        "max_uv": maximum(uvs),
        "max_code": maximum(codes),
    })
    return result


def _set_reason(states: dict[str, int], reason: str, state: int) -> None:
    if state > states.get(reason, 0):
        states[reason] = state


def assess_event(event: dict, weather: dict | None, air: dict | None = None,
                 rules: dict | None = None, allergens: list[str] | None = None) -> dict:
    """Score one event as good, watch, poor or unknown."""
    window = event_window_weather(event, weather)
    if not window.get("found"):
        return {"level": "unknown", "reasons": [], "window": window,
                "summary": {}, "event": event}

    states: dict[str, int] = {}

    prob = window.get("max_prob")
    rain_total = window.get("total_precip")
    if ((prob is not None and prob >= 50)
            or (rain_total is not None and rain_total >= 2)):
        _set_reason(states, "rain", 1)
    if ((rain_total is not None and rain_total >= 8)
            or (prob is not None and prob >= 80)):
        _set_reason(states, "rain", 2)

    code = window.get("max_code")
    gust = window.get("max_gust")
    if code is not None and code >= 95:
        _set_reason(states, "storm", 2 if code >= 96 else 1)

    if gust is not None:
        if gust >= 50:
            _set_reason(states, "wind", 1)
        if gust >= 75:
            _set_reason(states, "wind", 2)

    high = window.get("max_temp")
    if high is not None:
        if high >= 32:
            _set_reason(states, "heat", 1)
        if high >= 38:
            _set_reason(states, "heat", 2)

    low = window.get("min_temp")
    if low is not None:
        if low <= 0:
            _set_reason(states, "cold", 1)
        if low <= -8:
            _set_reason(states, "cold", 2)

    snow = window.get("total_snow")
    if snow is not None:
        if snow >= 1:
            _set_reason(states, "snow", 1)
        if snow >= 5:
            _set_reason(states, "snow", 2)

    uv = window.get("max_uv")
    if uv is not None:
        if uv >= 8:
            _set_reason(states, "uv", 1)
        if uv >= 11:
            _set_reason(states, "uv", 2)

    if isinstance(air, dict) and not air.get("unavailable") and not air.get("stale"):
        cur = air.get("current") or {}
        us_aqi = _number(cur.get("us_aqi"))
        if us_aqi is not None and us_aqi >= 100:
            _set_reason(states, "air", 1)
        pollen_values = []
        allowed = None if allergens is None else {str(item) for item in allergens}
        for key, value in cur.items():
            if str(key).endswith("_pollen") and (allowed is None or str(key) in allowed):
                number = _number(value)
                if number is not None:
                    pollen_values.append(number)
        if pollen_values and max(pollen_values) >= 50:
            _set_reason(states, "pollen", 1)

    if isinstance(rules, dict) and rules.get("enabled"):
        wind_limit = _number(rules.get("wind")) or 0.0
        if wind_limit > 0 and gust is not None and gust >= wind_limit:
            _set_reason(states, "wind", 1)
        rain_limit = _number(rules.get("rain")) or 0.0
        if rain_limit > 0 and rain_total is not None and rain_total >= rain_limit:
            _set_reason(states, "rain", 1)
        heat_limit = _number(rules.get("heat")) or 0.0
        if heat_limit > 1.0 and high is not None and high >= heat_limit:
            _set_reason(states, "heat", 1)
        cold_limit = _number(rules.get("cold")) or 0.0
        if cold_limit != 0.0 and low is not None and low <= cold_limit:
            _set_reason(states, "cold", 1)

    order = ("rain", "storm", "wind", "heat", "cold", "snow", "uv", "air", "pollen")
    reasons = [reason for reason in order if states.get(reason)]
    if any(states.get(reason, 0) >= 2 for reason in reasons):
        level = "poor"
    elif reasons:
        level = "watch"
    else:
        level = "good"
    return {
        "level": level,
        "reasons": reasons,
        "window": window,
        "summary": {
            "rain_prob": window.get("max_prob"),
            "rain_mm": window.get("total_precip"),
            "gust_kmh": window.get("max_gust"),
            "temp_high": window.get("max_temp"),
            "temp_low": window.get("min_temp"),
            "uv": window.get("max_uv"),
            "code": window.get("max_code"),
        },
        "event": event,
    }


def _event_start(event: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(f"{event.get('date')}T{event.get('start')}")
    except (TypeError, ValueError):
        return None


def _local_now(event: dict, weather: dict | None) -> datetime:
    if isinstance(weather, dict):
        current = weather.get("current") or {}
        stamp = str(current.get("time") or "")
        try:
            return datetime.fromisoformat(stamp[:16])
        except ValueError:
            pass
    return datetime.now().replace(second=0, microsecond=0)


def upcoming_risky_events(events: list[dict], place_data: dict | None,
                          settings=None, within_hours: int = 48) -> list[dict]:
    """Events starting in the next N hours with a watch or poor forecast."""
    data = place_data if isinstance(place_data, dict) else {}
    rules = None
    allergens = None
    if settings is not None:
        try:
            rules = settings.get("custom_rules", {}) or {}
            allergens = settings.get("allergens", None)
        except Exception:
            rules = None
            allergens = None
    out = []
    try:
        limit = timedelta(hours=max(0, float(within_hours)))
    except (TypeError, ValueError):
        limit = timedelta(hours=48)
    for event in events or []:
        if not isinstance(event, dict):
            continue
        start_at = _event_start(event)
        if start_at is None:
            continue
        place_key = str(event.get("place_key") or "")
        item = data.get(place_key) or {}
        weather = item.get("weather")
        air = item.get("air")
        now = _local_now(event, weather)
        if not (now <= start_at <= now + limit):
            continue
        result = assess_event(event, weather, air, rules, allergens)
        if result.get("level") not in ("watch", "poor"):
            continue
        out.append({
            **event,
            "assessment": result,
            "level": result["level"],
            "reasons": result["reasons"],
            "window": result["window"],
            "summary": result["summary"],
        })
    out.sort(key=lambda row: (_event_start(row) or datetime.max, row.get("name") or ""))
    return out


def format_window(window: dict | None, units: dict | None = None) -> str:
    """Short readable line for an event window, or an empty string."""
    if not isinstance(window, dict) or not window.get("found"):
        return ""
    units = units or {}
    temp_unit = str(units.get("temp") or "c").lower()
    wind_unit = str(units.get("wind") or "kmh").lower()

    def temp(value):
        if not isinstance(value, (int, float)):
            return "—"
        number = value * 9 / 5 + 32 if temp_unit == "f" else value
        return f"{number:.0f}°"

    def speed(value):
        if not isinstance(value, (int, float)):
            return "—"
        if wind_unit == "mph":
            number = value * 0.621371
        elif wind_unit == "ms":
            number = value / 3.6
        elif wind_unit == "kn":
            number = value * 0.539957
        else:
            number = value
        return f"{number:.0f}"

    parts = []
    high = window.get("max_temp")
    low = window.get("min_temp")
    if isinstance(high, (int, float)) or isinstance(low, (int, float)):
        parts.append(f"{temp(low)}–{temp(high)}".replace("-", "−"))
    prob = window.get("max_prob")
    if isinstance(prob, (int, float)):
        parts.append(f"{prob:.0f}% rain")
    gust = window.get("max_gust")
    if isinstance(gust, (int, float)):
        parts.append(f"gusts {speed(gust)} {wind_unit if wind_unit in ('mph', 'kn') else 'km/h'}")
    return " · ".join(parts)
