"""Official local warning feeds and country coverage.

The official-feed layer is a small registry. Each entry says which countries it
covers and, when enabled, has a fetch function that returns raw warning dicts.
The app sends every raw warning through ``alerts.build_alerts``.

  US : National Weather Service + Storm Prediction Center (see api.py)
  CA : Environment and Climate Change Canada (see api.py)
  DE : Deutscher Wetterdienst (DWD) WFS warnings, free, no key, public domain

To add a country, add an entry to ``FEEDS`` and a fetch function. Check the
feed's terms and attribution first. Do not add a feed that needs an API key.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

from . import api

DWD_WFS_URL = (
    "https://maps.dwd.de/geoserver/dwd/ows?"
    "version=2.0.0&SERVICE=WFS&outputFormat=application/json&REQUEST=GetFeature"
    "&typeName=dwd:Warnungen_Gemeinden_vereinigt"
    "&LAYERS=dwd:Warnungen_Gemeinden_vereinigt&CRS=CRS:84"
)
DWD_PAGE_URL = "https://www.dwd.de/DE/wetter/warnungen_aktuell/warnanwendung_node.html"
_DWD_TTL = 240.0
_DWD_CACHE: dict = {"time": 0.0, "features": []}
_DWD_LOCK = threading.Lock()

# Feed metadata and fetchers. Fetchers receive the place dict and return raw
# dicts with a "feed" key. Metadata-only entries are handled by api.py.
FEEDS = (
    {"id": "nws", "name": "National Weather Service", "countries": ("US",)},
    {"id": "spc", "name": "Storm Prediction Center", "countries": ("US",)},
    {"id": "eccc", "name": "Environment Canada", "countries": ("CA",)},
    {"id": "dwd", "name": "Deutscher Wetterdienst (DWD)", "countries": ("DE",),
     "fetch": "dwd"},
)
def _country(place: dict) -> str:
    return str((place or {}).get("country_code") or "").upper()


def coverage(place: dict) -> dict:
    """Describe the official local warning coverage for a place."""
    cc = _country(place)
    entries = [feed for feed in FEEDS if cc in feed["countries"]]
    names = [feed["name"] for feed in entries]
    ids = [feed["id"] for feed in entries]
    error = ""
    if cc == "DE" and _DWD_CACHE.get("error"):
        error = "DWD feed is not reachable"
    return {"country_code": cc, "feeds": names, "feed_ids": ids, "official": bool(names),
            "error": error}


def _in_germany_like(place: dict) -> bool:
    if _country(place) == "DE":
        return True
    if _country(place):
        return False
    name = str((place or {}).get("country") or "").lower()
    lat = (place or {}).get("lat")
    lon = (place or {}).get("lon")
    if "german" not in name and "deutschland" not in name:
        return False
    try:
        return 47.0 <= float(lat) <= 55.2 and 5.5 <= float(lon) <= 15.2
    except (TypeError, ValueError):
        return False


def _in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        try:
            xi, yi = float(ring[i][0]), float(ring[i][1])
            xj, yj = float(ring[j][0]), float(ring[j][1])
        except (TypeError, ValueError, IndexError):
            return False
        if ((yi > lat) != (yj > lat)) and (
                lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def point_in_geometry(lat: float, lon: float, geometry: dict | None) -> bool:
    """True when a latitude/longitude point is inside a GeoJSON polygon."""
    if not isinstance(geometry, dict):
        return False
    kind = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if kind == "Polygon":
        polygons = [coords]
    elif kind == "MultiPolygon":
        polygons = coords
    else:
        return False
    for poly in polygons:
        if not poly:
            continue
        # Quick bounding-box rejection before the ring test.
        try:
            xs = [float(p[0]) for p in poly[0]]
            ys = [float(p[1]) for p in poly[0]]
        except (TypeError, ValueError, IndexError):
            continue
        if lon < min(xs) or lon > max(xs) or lat < min(ys) or lat > max(ys):
            continue
        if _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, hole)
                                                  for hole in poly[1:]):
            return True
    return False


def _dwd_features() -> list:
    """Fetch and cache the merged DWD municipality warning layer."""
    now = time.time()
    with _DWD_LOCK:
        cached = _DWD_CACHE.get("features") or []
        if cached and now - float(_DWD_CACHE.get("time") or 0) < _DWD_TTL:
            return cached
    try:
        data = api.get_json(DWD_WFS_URL, timeout=15, retries=0)
        features = data.get("features") or []
    except Exception:
        with _DWD_LOCK:
            _DWD_CACHE["error"] = "unreachable"
        return cached
    with _DWD_LOCK:
        _DWD_CACHE["time"] = time.time()
        _DWD_CACHE["features"] = features
        _DWD_CACHE["error"] = ""
    return features


def _expired(raw: dict) -> bool:
    text = str(raw.get("EXPIRES") or "").strip()
    if not text:
        return False
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return when < datetime.now(timezone.utc)
    except ValueError:
        return False


def fetch_dwd(place: dict) -> list[dict]:
    """Active DWD warnings whose polygons contain the place."""
    if not _in_germany_like(place):
        return []
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for feature in _dwd_features():
        props = feature.get("properties") or {}
        if str(props.get("STATUS") or "Actual").lower() != "actual":
            continue
        if str(props.get("MSGTYPE") or "Alert").lower() not in ("alert", "update"):
            continue
        if _expired(props):
            continue
        if not point_in_geometry(lat, lon, feature.get("geometry")):
            continue
        identifier = str(props.get("IDENTIFIER") or feature.get("id") or "").strip()
        if not identifier or identifier in seen:
            continue
        seen.add(identifier)
        out.append({
            "feed": "dwd",
            "id": f"dwd-{identifier}",
            "event": props.get("EVENT") or "Weather warning",
            "group": props.get("EC_GROUP") or "",
            "severity": props.get("SEVERITY") or "Minor",
            "headline": props.get("HEADLINE") or props.get("EVENT") or "",
            "description": props.get("DESCRIPTION") or "",
            "instruction": props.get("INSTRUCTION") or "",
            "area": "Germany",
            "onset": props.get("ONSET") or props.get("EFFECTIVE") or "",
            "ends": props.get("EXPIRES") or "",
            "link": props.get("WEB") or DWD_PAGE_URL,
            "sender": props.get("SENDERNAME") or "Deutscher Wetterdienst",
        })
    return out


def fetch_for_place(place: dict) -> list[dict]:
    """Run every registered regional feed that covers this country."""
    cc = _country(place)
    out: list[dict] = []
    for feed in FEEDS:
        if not feed.get("fetch") or cc not in feed["countries"]:
            continue
        if feed["id"] == "dwd":
            out.extend(fetch_dwd(place))
    return out
