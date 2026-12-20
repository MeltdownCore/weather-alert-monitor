"""A small local weather diary: one line per day and place, plus records."""
from __future__ import annotations

import csv
import json
import os
import threading
import time
from datetime import date
from pathlib import Path

from . import config

_LOCK = threading.RLock()
_RANK = {"minor": 0, "moderate": 1, "severe": 2, "extreme": 3}
_MAX_ENTRIES = 3000


def _load() -> dict:
    try:
        raw = json.loads(config.DIARY_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("entries"), dict):
            return raw
    except (OSError, ValueError):
        pass
    return {"entries": {}}


def _save(data: dict) -> None:
    entries = data.get("entries") or {}
    if len(entries) > _MAX_ENTRIES:
        keep = sorted(entries.items(), key=lambda kv: str(kv[1].get("date") or ""),
                      reverse=True)[:_MAX_ENTRIES]
        data["entries"] = dict(keep)
    try:
        config.DIARY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = config.DIARY_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, config.DIARY_FILE)
    except OSError:
        pass


def _place_key(place: dict) -> str:
    try:
        return f"{float(place['lat']):.3f},{float(place['lon']):.3f}"
    except (KeyError, TypeError, ValueError):
        return ""


def record_day(weather: dict | None, place: dict, alerts: list | None = None) -> bool:
    """Save or update today's entry for the active place.

    Each refresh updates the same line, so the day keeps its highest wind,
    lowest and highest temperature, and the most alerts seen.
    """
    weather = weather or {}
    daily = weather.get("daily") or {}
    times = daily.get("time") or []
    if not times:
        return False
    date = str(times[0])[:10]
    key = _place_key(place)
    if not date or not key:
        return False
    hourly = weather.get("hourly") or {}
    winds = [v for v in (hourly.get("wind") or [])[:24] if isinstance(v, (int, float))]
    gusts = [v for v in (hourly.get("gust") or [])[:24] if isinstance(v, (int, float))]
    found = alerts or []
    rank = max((_RANK.get(a.severity, 0) for a in found), default=-1)
    top = next((name for name, value in _RANK.items() if value == rank), "")

    with _LOCK:
        data = _load()
        entries = data.setdefault("entries", {})
        entry_key = f"{key}|{date}"
        old = entries.get(entry_key) or {}
        entry = {
            "date": date,
            "place": key,
            "place_name": place.get("name") or "",
            "tmin": (daily.get("tmin") or [None])[0],
            "tmax": (daily.get("tmax") or [None])[0],
            "rain": (daily.get("precip_sum") or [None])[0],
            "wind": max(winds, default=(old.get("wind") or 0.0)),
            "gust": max(gusts, default=(old.get("gust") or 0.0)),
            "code": (daily.get("code") or [None])[0],
            "alerts": max(len(found), int(old.get("alerts") or 0)),
            "top": top or old.get("top") or "",
            "source": old.get("source") or "forecast",
            "station": old.get("station") or "",
            "saved": int(time.time()),
        }
        # Keep the first forecast of the day as the baseline for the report card.
        baseline = {
            "forecast_tmin": entry["tmin"],
            "forecast_tmax": entry["tmax"],
            "forecast_rain": entry["rain"],
            "forecast_wind": max(winds, default=None),
            "forecast_gust": max(gusts, default=None),
            "forecast_prob": (daily.get("prob_max") or [None])[0],
        }
        for field, value in baseline.items():
            if field in old and old.get(field) is not None:
                entry[field] = old[field]
            else:
                entry[field] = value
        if old.get("source") == "station":
            # A finished day already has measured station values. Keep them.
            for field in ("tmin", "tmax", "rain", "wind", "gust", "code", "station"):
                if field in old:
                    entry[field] = old[field]
        if old.get("wind") is not None:
            entry["wind"] = max(entry["wind"] or 0, old.get("wind") or 0)
        if old.get("gust") is not None:
            entry["gust"] = max(entry["gust"] or 0, old.get("gust") or 0)
        entries[entry_key] = entry
        _save(data)
    return True


def apply_observed(place: dict, rows: list[dict]) -> int:
    """Replace stored forecast values with measured station values.

    Only days that already have a diary line are updated. Each row needs
    ``date``; missing measurements are stored as None instead of mixing
    forecast and station values in the same day.
    """
    key = _place_key(place)
    rows = rows or []
    if not key or not rows:
        return 0
    changed = 0
    with _LOCK:
        data = _load()
        entries = data.setdefault("entries", {})
        for row in rows:
            date = str((row or {}).get("date") or "")[:10]
            entry_key = f"{key}|{date}"
            old = entries.get(entry_key)
            if not date or old is None:
                continue
            for field in ("tmin", "tmax", "rain", "wind", "gust"):
                old[field] = row.get(field) if isinstance(row.get(field), (int, float)) else None
            # Forecast baseline fields stay untouched for the report card.
            old["code"] = None
            old["source"] = "station"
            old["station"] = str(row.get("station") or "")
            old["saved"] = int(time.time())
            entries[entry_key] = old
            changed += 1
        if changed:
            _save(data)
    return changed


def entries(place: dict | None = None, limit: int = 14) -> list[dict]:
    key = _place_key(place) if place else ""
    with _LOCK:
        rows = list((_load().get("entries") or {}).values())
    if key:
        rows = [r for r in rows if r.get("place") == key]
    rows.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
    return rows[:max(1, limit)]


def records(place: dict | None = None) -> dict:
    rows = entries(place, limit=4000)
    if not rows:
        return {}

    def best(field: str, high: bool = True):
        usable = [(r.get(field), r) for r in rows if isinstance(r.get(field), (int, float))]
        if not usable:
            return None
        value, row = (max(usable) if high else min(usable))
        return {"value": value, "date": row.get("date")}

    return {
        "hottest": best("tmax", True),
        "coldest": best("tmin", False),
        "wettest": best("rain", True),
        "windiest": best("gust", True) or best("wind", True),
        "days": len(rows),
    }


def report_card(place: dict | None = None, days: int = 7) -> dict:
    """Compare saved first forecasts with the final values in the diary.

    Returns mean absolute errors for high, low, rain and gust, plus how often
    the forecast correctly said whether rain would fall (1 mm or more).
    """
    rows = entries(place, limit=max(1, int(days)))
    high_err, low_err, rain_err, wind_err = [], [], [], []
    hits = total = 0
    today = date.today().isoformat()
    for row in rows:
        day = str(row.get("date") or "")[:10]
        # A forecast line for today is not verified yet. Only a measured
        # station row counts for today; past and future days are skipped.
        if day > today:
            continue
        if day == today and row.get("source") != "station":
            continue
        pairs = (
            ("forecast_tmax", "tmax", high_err),
            ("forecast_tmin", "tmin", low_err),
            ("forecast_rain", "rain", rain_err),
            ("forecast_gust", "gust", wind_err),
        )
        for forecast_key, actual_key, bucket in pairs:
            f, a = row.get(forecast_key), row.get(actual_key)
            if isinstance(f, (int, float)) and isinstance(a, (int, float)):
                bucket.append(abs(float(f) - float(a)))
        fr, ar = row.get("forecast_rain"), row.get("rain")
        if isinstance(fr, (int, float)) and isinstance(ar, (int, float)):
            total += 1
            if (float(fr) >= 1.0) == (float(ar) >= 1.0):
                hits += 1

    def mean(values):
        return sum(values) / len(values) if values else None

    return {
        "days": total,
        "high_mae": mean(high_err),
        "low_mae": mean(low_err),
        "rain_mae": mean(rain_err),
        "wind_mae": mean(wind_err),
        "rain_hit_pct": (100.0 * hits / total) if total else None,
    }


def export_csv(path: str | Path, place: dict | None = None) -> int:
    rows = entries(place, limit=4000)
    rows.sort(key=lambda r: str(r.get("date") or ""))
    with Path(path).open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["date", "place", "low_c", "high_c", "rain_mm", "wind_kmh",
                         "gust_kmh", "weather_code", "alerts", "top_alert", "source", "station",
                         "forecast_low_c", "forecast_high_c", "forecast_rain_mm",
                         "forecast_gust_kmh"])
        for row in rows:
            writer.writerow([
                row.get("date"), row.get("place_name"), row.get("tmin"), row.get("tmax"),
                row.get("rain"), row.get("wind"), row.get("gust"), row.get("code"),
                row.get("alerts"), row.get("top"), row.get("source") or "forecast",
                row.get("station") or "", row.get("forecast_tmin"), row.get("forecast_tmax"),
                row.get("forecast_rain"), row.get("forecast_gust"),
            ])
    return len(rows)


def clear() -> None:
    with _LOCK:
        try:
            config.DIARY_FILE.unlink(missing_ok=True)
        except OSError:
            pass
