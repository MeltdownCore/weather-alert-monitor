"""Real weather station daily data from Meteostat, free and without a key.

The station list and the daily files are gzip files from data.meteostat.net.
Data is published under CC BY 4.0. The app keeps small files in the cache
folder, so a place asks for a station file only once a day.

Used to replace forecast values in the weather diary with measured station
values after the day ends.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import threading
import time
from datetime import date

from . import api, config
from .utils import haversine_km

STATIONS_URL = "https://bulk.meteostat.net/v2/stations/lite.json.gz"
DAILY_URL = "https://data.meteostat.net/daily/{year}/{station}.csv.gz"
_STATIONS_TTL = 30 * 86400
_STATIONS_FILE = "meteostat_stations.json"
_LOCK = threading.Lock()
_STATIONS: dict = {"time": 0.0, "rows": []}


def _stations_path():
    return config.CACHE_DIR / _STATIONS_FILE


def _compact_station(raw: dict) -> dict | None:
    try:
        loc = raw.get("location") or {}
        lat, lon = float(loc.get("latitude")), float(loc.get("longitude"))
    except (TypeError, ValueError):
        return None
    name = raw.get("name") or {}
    if isinstance(name, dict):
        name = name.get("en") or next(iter(name.values()), "")
    inventory = raw.get("inventory") or {}
    daily = inventory.get("daily") or {}
    return {
        "id": str(raw.get("id") or ""),
        "name": str(name or ""),
        "country": str(raw.get("country") or ""),
        "lat": lat, "lon": lon,
        "start": str(daily.get("start") or ""),
        "end": str(daily.get("end") or ""),
    }


def load_stations(force: bool = False) -> list[dict]:
    """Return the compact station list, from cache or from Meteostat."""
    with _LOCK:
        cached = _STATIONS.get("rows") or []
        if not force and cached and time.time() - float(_STATIONS.get("time") or 0) < _STATIONS_TTL:
            return cached
    path = _stations_path()
    rows: list[dict] = []
    try:
        if not force and path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            saved = float(payload.get("saved") or 0)
            if saved and time.time() - saved < _STATIONS_TTL:
                rows = payload.get("stations") or []
    except (OSError, ValueError):
        rows = []
    if not rows:
        try:
            raw = api.get_bytes(STATIONS_URL, timeout=45, retries=1)
            data = json.loads(gzip.decompress(raw).decode("utf-8", "replace"))
            rows = [item for item in (_compact_station(st) for st in data if isinstance(st, dict))
                    if item and item["id"]]
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"saved": time.time(), "stations": rows}),
                               encoding="utf-8")
                os.replace(tmp, path)
            except OSError:
                pass
        except Exception:
            rows = rows or []
    with _LOCK:
        _STATIONS["time"] = time.time() if rows else 0.0
        _STATIONS["rows"] = rows
    return rows


_MAX_STATION_KM = 250.0


def nearest_stations(lat: float, lon: float, day: str = "", limit: int = 6) -> list[dict]:
    """Nearest stations that can have a daily row for the date.

    Only stations within 250 km count, so a far-away station never stands in
    for a local one. Stations are ordered by distance; stale inventory dates do
    not push a nearby station down. The caller tries the next candidate when a
    file has no row for the date.
    """
    rows = load_stations()
    candidates = []
    for station in rows:
        try:
            distance = haversine_km(lat, lon, float(station["lat"]), float(station["lon"]))
        except (KeyError, TypeError, ValueError):
            continue
        if distance > _MAX_STATION_KM:
            continue
        if day and station.get("start") and day < str(station["start"]):
            continue
        candidates.append((distance, station))
    candidates.sort(key=lambda item: item[0])
    return [dict(item[1], distance_km=round(item[0], 1)) for item in candidates[:max(1, limit)]]


def _number(value) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _daily_text(station_id: str, year: int) -> str:
    """Download and cache one station-year file. Current year refreshes every 6 hours."""
    safe = "".join(ch for ch in station_id if ch.isalnum() or ch in "-_")
    if not safe:
        return ""
    path = config.CACHE_DIR / f"meteostat_{safe}_{year}.csv.gz"
    try:
        if path.exists():
            age = time.time() - path.stat().st_mtime
            if year < date.today().year or age < 6 * 3600:
                return gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
    except OSError:
        pass
    raw = api.get_bytes(DAILY_URL.format(year=year, station=safe), timeout=25, retries=1)
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    except OSError:
        pass
    return gzip.decompress(raw).decode("utf-8", "replace")


def fetch_observed_day(lat: float, lon: float, day: str,
                       status: dict | None = None) -> dict | None:
    """Measured daily values for one date from the nearest station with data.

    Returns temperature in °C, rain in mm and wind in km/h, or None when no
    nearby station has a row for the date. When ``status`` is given, its "ok"
    key is True if at least one station file could be read, even without a row
    for the date. The caller uses it to tell missing data from a network error.
    """
    if status is not None:
        status["ok"] = False
    day = str(day or "")[:10]
    if len(day) != 10:
        return None
    try:
        year, month, dom = int(day[:4]), int(day[5:7]), int(day[8:10])
    except ValueError:
        return None
    for station in nearest_stations(float(lat), float(lon), day=day, limit=6):
        try:
            text = _daily_text(station["id"], year)
        except Exception:
            continue
        if not text:
            continue
        if status is not None:
            status["ok"] = True
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            try:
                if (int(row.get("year") or 0), int(row.get("month") or 0),
                        int(row.get("day") or 0)) != (year, month, dom):
                    continue
            except ValueError:
                continue
            tmin, tmax = _number(row.get("tmin")), _number(row.get("tmax"))
            if tmin is None and tmax is None:
                break
            return {
                "date": day,
                "tmin": tmin,
                "tmax": tmax,
                "rain": _number(row.get("prcp")),
                "wind": _number(row.get("wspd")),
                "gust": _number(row.get("wpgt")),
                "station": station.get("name") or station.get("id") or "",
                "station_id": station.get("id") or "",
                "distance_km": station.get("distance_km"),
            }
    return None
