"""Tropical cyclone tracker from the free NOAA National Hurricane Center feed.

Active storms come from NHC CurrentStorms.json. The 5-day forecast track is
read from the NHC KMZ file when it is available; if it cannot be read, the
current motion is extrapolated for 48 hours as a fallback.
"""
from __future__ import annotations

import io
import math
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

from . import api
from .utils import compass_long, haversine_km

SOURCE = "NOAA NHC"
CURRENT_URL = "https://www.nhc.noaa.gov/CurrentStorms.json"
_LOCK = threading.Lock()
_STORMS: tuple[float, list[dict]] | None = None
_STORMS_TTL = 600
_TRACKS: dict[str, tuple[float, list[dict]]] = {}
_TRACK_TTL = 600

CLASS_LABELS = {
    "TD": "Tropical Depression", "TS": "Tropical Storm", "HU": "Hurricane",
    "MH": "Major Hurricane", "PTC": "Post-Tropical Cyclone",
    "STD": "Subtropical Depression", "STS": "Subtropical Storm",
    "DB": "Disturbance", "LO": "Low", "EX": "Extratropical Cyclone",
    "SD": "Subtropical Depression", "SS": "Subtropical Storm",
}


def in_coverage(lat: float, lon: float) -> bool:
    """Approximate NOAA NHC area: Atlantic, Gulf, Caribbean and Pacific."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if not (0.0 <= lat <= 72.0):
        return False
    if -180.0 <= lon <= -80.0:
        return True
    return -100.0 <= lon <= -15.0


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _destination(lat: float, lon: float, bearing_deg: float, km: float) -> tuple[float, float]:
    d = km / 6371.0
    br = math.radians(bearing_deg)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(max(-1.0, min(1.0, math.sin(p1) * math.cos(d)
                                 + math.cos(p1) * math.sin(d) * math.cos(br))))
    l2 = l1 + math.atan2(math.sin(br) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return round(math.degrees(p2), 2), round(((math.degrees(l2) + 540.0) % 360.0) - 180.0, 2)


def parse_track_kmz(data: bytes) -> list[dict]:
    """Extract forecast point coordinates from an NHC KMZ track file."""
    if not data:
        return []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
            points: list[dict] = []
            for name in names[:3]:
                try:
                    root = ET.fromstring(zf.read(name))
                except ET.ParseError:
                    continue
                for placemark in root.iter():
                    if not placemark.tag.lower().endswith("placemark"):
                        continue
                    text_bits = []
                    coord_text = ""
                    for node in placemark.iter():
                        tag = node.tag.lower().rsplit("}", 1)[-1]
                        if tag in ("name", "description") and node.text:
                            text_bits.append(node.text.strip())
                        if tag == "point":
                            for child in node.iter():
                                if child.tag.lower().endswith("coordinates") and child.text:
                                    coord_text = child.text.strip()
                    if not coord_text:
                        coord_text = ""
                    for pair in coord_text.split():
                        parts = pair.split(",")
                        if len(parts) < 2:
                            continue
                        try:
                            lon, lat = float(parts[0]), float(parts[1])
                        except ValueError:
                            continue
                        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                            continue
                        text = " ".join(text_bits)
                        hour = None
                        match = re.search(r"(?:tau|hour|hr|h)[^0-9]{0,4}(\d{1,3})", text, re.I)
                        if match:
                            hour = int(match.group(1))
                        points.append({"lat": lat, "lon": lon, "hour": hour})
            points.sort(key=lambda p: p["hour"] if p["hour"] is not None else 0)
            cleaned = []
            for point in points:
                if cleaned and abs(cleaned[-1]["lat"] - point["lat"]) < 1e-4 \
                        and abs(cleaned[-1]["lon"] - point["lon"]) < 1e-4:
                    continue
                cleaned.append(point)
            if cleaned:
                any_hour = any(p["hour"] is not None for p in cleaned)
                if not any_hour and len(cleaned) > 1:
                    step = 120.0 / (len(cleaned) - 1)
                    for i, point in enumerate(cleaned):
                        point["hour"] = int(round(i * step))
                elif any_hour:
                    for i, point in enumerate(cleaned):
                        if point["hour"] is None:
                            point["hour"] = int(round(120.0 * i / max(1, len(cleaned) - 1)))
            return cleaned
    except Exception:  # noqa: BLE001
        return []


def _parse_storm(raw: dict, lat: float, lon: float, track: list[dict] | None = None,
                 now: float | None = None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    try:
        slat = float(raw.get("latitudeNumeric"))
        slon = float(raw.get("longitudeNumeric"))
    except (TypeError, ValueError):
        return None
    try:
        intensity_kt = float(raw.get("intensity")) if raw.get("intensity") is not None else None
    except (TypeError, ValueError):
        intensity_kt = None
    try:
        pressure = float(raw.get("pressure")) if raw.get("pressure") is not None else None
    except (TypeError, ValueError):
        pressure = None
    try:
        move_dir = float(raw.get("movementDir")) if raw.get("movementDir") is not None else None
    except (TypeError, ValueError):
        move_dir = None
    try:
        move_kt = float(raw.get("movementSpeed")) if raw.get("movementSpeed") is not None else None
    except (TypeError, ValueError):
        move_kt = None
    classification = str(raw.get("classification") or "").upper()
    name = str(raw.get("name") or raw.get("id") or "Tropical cyclone").strip()
    wind_kmh = round(intensity_kt * 1.852, 0) if intensity_kt is not None else None
    move_kmh = round(move_kt * 1.852, 0) if move_kt is not None else None
    forecast = raw.get("forecastTrack") if isinstance(raw.get("forecastTrack"), dict) else {}
    public = raw.get("publicAdvisory") if isinstance(raw.get("publicAdvisory"), dict) else {}
    forecast_adv = raw.get("forecastAdvisory") if isinstance(raw.get("forecastAdvisory"), dict) else {}
    storm = {
        "id": str(raw.get("id") or name).lower(),
        "name": name,
        "classification": classification,
        "classification_label": CLASS_LABELS.get(classification, classification or "Tropical cyclone"),
        "intensity_kt": intensity_kt,
        "wind_kmh": wind_kmh,
        "pressure_hpa": pressure,
        "lat": slat, "lon": slon,
        "movement_dir": move_dir,
        "movement_compass": compass_long(move_dir) if move_dir is not None else "",
        "movement_speed_kt": move_kt,
        "movement_kmh": move_kmh,
        "headline": str(raw.get("headline") or ""),
        "advisory_issued": str((forecast_adv.get("issuance") or public.get("issuance")
                                or raw.get("lastUpdate") or "")),
        "public_url": str(public.get("url") or ""),
        "forecast_url": str(forecast_adv.get("url") or ""),
        "forecast_track_url": str(forecast.get("kmzFile") or ""),
        "distance_km": round(haversine_km(lat, lon, slat, slon), 1),
        "bearing_deg": round(_bearing(lat, lon, slat, slon), 0),
    }
    points: list[dict] = []
    if track and isinstance(track, list):
        for i, point in enumerate(track):
            try:
                plat, plon = float(point.get("lat")), float(point.get("lon"))
            except (TypeError, ValueError):
                continue
            hour = point.get("hour")
            if not isinstance(hour, (int, float)):
                hour = int(round(120.0 * i / max(1, len(track) - 1)))
            points.append({"hour": int(hour), "lat": plat, "lon": plon})
    if len(points) < 2 and move_kmh is not None and move_dir is not None and move_kmh > 0:
        points = [{"hour": 0, "lat": slat, "lon": slon}]
        for hour in (12, 24, 36, 48):
            plat, plon = _destination(slat, slon, move_dir, move_kmh * hour)
            points.append({"hour": hour, "lat": plat, "lon": plon})
    closest = None
    for point in points:
        dist = haversine_km(lat, lon, point["lat"], point["lon"])
        point["distance_km"] = round(dist, 1)
        if closest is None or dist < closest["distance_km"]:
            closest = point
    storm["track"] = points
    storm["closest_km"] = closest["distance_km"] if closest else storm["distance_km"]
    storm["closest_hours"] = closest["hour"] if closest else 0
    return storm


def parse_current_storms(payload: dict, lat: float, lon: float,
                         tracks: dict[str, list[dict]] | None = None,
                         now: float | None = None) -> list[dict]:
    """Normalize CurrentStorms.json for a place."""
    tracks = tracks or {}
    storms = []
    for raw in (payload or {}).get("activeStorms") or []:
        if not isinstance(raw, dict):
            continue
        sid = str(raw.get("id") or "").lower()
        storm = _parse_storm(raw, lat, lon, track=tracks.get(sid), now=now)
        if storm is not None:
            storms.append(storm)
    storms.sort(key=lambda s: s.get("closest_km", s.get("distance_km", 99999)))
    return storms


def _raw_storms() -> list[dict]:
    global _STORMS
    with _LOCK:
        hit = _STORMS
    if hit and time.time() - hit[0] < _STORMS_TTL:
        return [dict(row) for row in hit[1]]
    payload = api.get_json(CURRENT_URL, timeout=18, retries=1)
    rows = [row for row in (payload or {}).get("activeStorms") or [] if isinstance(row, dict)]
    with _LOCK:
        _STORMS = (time.time(), [dict(row) for row in rows])
    return rows


def _track_for(storm: dict) -> list[dict]:
    track_meta = storm.get("forecastTrack") if isinstance(storm.get("forecastTrack"), dict) else {}
    url = str(track_meta.get("kmzFile") or "")
    if not url:
        return []
    sid = str(storm.get("id") or "").lower()
    stamp = str(track_meta.get("issuance") or "")
    key = f"{sid}|{stamp}"
    with _LOCK:
        hit = _TRACKS.get(key)
        if hit and time.time() - hit[0] < _TRACK_TTL:
            return list(hit[1])
    try:
        data = api.fetch_bytes(url, timeout=15)
        points = parse_track_kmz(data)
    except Exception:  # noqa: BLE001
        points = []
    if points:
        with _LOCK:
            _TRACKS[key] = (time.time(), list(points))
    return points


def fetch_cyclones(lat: float, lon: float) -> dict:
    """Fetch active NHC storms and forecast tracks. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"available": False, "covered": False, "storms": [], "error": "Bad coordinates",
                "source": SOURCE}
    if not in_coverage(lat, lon):
        # Outside the NHC area of responsibility: no request and a clear state.
        return {"available": True, "covered": False, "storms": [], "error": "",
                "source": SOURCE, "coverage": "NHC Atlantic and eastern/central Pacific"}
    try:
        raw_rows = _raw_storms()
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "covered": True, "storms": [],
                "error": str(exc) or exc.__class__.__name__, "source": SOURCE}
    tracks = {}
    for row in raw_rows:
        points = _track_for(row)
        if points:
            tracks[str(row.get("id") or "").lower()] = points
    storms = parse_current_storms({"activeStorms": raw_rows}, lat, lon, tracks=tracks)
    return {"available": True, "covered": True, "storms": storms, "error": "", "source": SOURCE,
            "coverage": "NHC Atlantic and eastern/central Pacific"}


def clear_cache() -> None:
    global _STORMS
    with _LOCK:
        _STORMS = None
        _TRACKS.clear()


def derive_alerts(data: dict | None, place: dict | None = None) -> list[dict]:
    """Plain alert dictionaries for tropical cyclones near the place or track."""
    if not isinstance(data, dict) or not data.get("available"):
        return []
    out: list[dict] = []
    for storm in data.get("storms") or []:
        if not isinstance(storm, dict):
            continue
        nearest = storm.get("closest_km")
        current_dist = storm.get("distance_km")
        if not isinstance(nearest, (int, float)):
            nearest = current_dist
        if not isinstance(nearest, (int, float)) or nearest > 500.0:
            continue
        if nearest <= 100.0:
            severity = "extreme"
        elif nearest <= 250.0:
            severity = "severe"
        else:
            severity = "moderate"
        label = storm.get("classification_label") or "Tropical cyclone"
        name = storm.get("name") or "Storm"
        wind = storm.get("wind_kmh")
        if isinstance(current_dist, (int, float)) and nearest < current_dist - 20:
            headline = (f"Forecast track within {nearest:.0f} km in about "
                        f"{int(storm.get('closest_hours') or 0)} h"
                        + (f" · winds {wind:.0f} km/h" if isinstance(wind, (int, float)) else ""))
        else:
            headline = (f"{label} {name}: {nearest:.0f} km away"
                        + (f" · winds {wind:.0f} km/h" if isinstance(wind, (int, float)) else ""))
        bits = []
        if isinstance(storm.get("pressure_hpa"), (int, float)):
            bits.append(f"pressure {storm['pressure_hpa']:.0f} hPa")
        if isinstance(storm.get("movement_kmh"), (int, float)):
            movement = f"moving {storm.get('movement_compass') or ''} at {storm['movement_kmh']:.0f} km/h".strip()
            bits.append(movement)
        if isinstance(current_dist, (int, float)):
            bits.append(f"now {current_dist:.0f} km from the place")
        desc = f"{label} {name} from NOAA NHC. " + ". ".join(bits) + "."
        out.append({
            "id": f"nhc-{storm.get('id') or name}".lower(), "category": "hurricane",
            "severity": severity, "title": f"{label} {name}", "headline": headline,
            "description": desc,
            "instruction": ("Follow NOAA NHC advisories and local emergency orders. Charge "
                            "phones, store water, food and medicine for three days and know "
                            "your nearest shelter or evacuation route."),
            "onset": str(storm.get("advisory_issued") or ""), "ends": "",
            "key": f"nhc-{storm.get('id') or ''}", "source": SOURCE, "derived": True,
            "icon": "hurricane",
            "link": str(storm.get("forecast_url") or storm.get("public_url")
                        or "https://www.nhc.noaa.gov"),
            "storm": storm.get("id"), "closest_km": nearest,
        })
    return out
