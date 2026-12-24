"""Official local warning feeds and country coverage.

The official-feed layer is a small registry. Each entry says which countries it
covers and, when enabled, has a fetch function that returns raw warning dicts.
The app sends every raw warning through ``alerts.build_alerts``.

  US : National Weather Service + Storm Prediction Center (see api.py)
  CA : Environment and Climate Change Canada (see api.py)
  DE : Deutscher Wetterdienst (DWD) WFS warnings, free, no key, public domain
  EU : MeteoAlarm Atom feeds for 38 European countries (Germany uses DWD)
  AU : Bureau of Meteorology state warning RSS feeds

To add a country, add an entry to ``FEEDS`` and a fetch function. Check the
feed's terms and attribution first. Do not add a feed that needs an API key.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from . import api, config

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

# MeteoAlarm country feeds. Germany uses the DWD feed above instead, so the
# same warning is not shown twice.
METEOALARM_SLUGS = {
    "AD": "andorra", "AT": "austria", "BE": "belgium", "BA": "bosnia-herzegovina",
    "BG": "bulgaria", "HR": "croatia", "CY": "cyprus", "CZ": "czechia",
    "DK": "denmark", "EE": "estonia", "FI": "finland", "FR": "france",
    "GR": "greece", "HU": "hungary", "IS": "iceland", "IE": "ireland",
    "IL": "israel", "IT": "italy", "LV": "latvia", "LT": "lithuania",
    "LU": "luxembourg", "MT": "malta", "MD": "moldova", "ME": "montenegro",
    "NL": "netherlands", "NO": "norway", "PL": "poland", "PT": "portugal",
    "MK": "republic-of-north-macedonia", "RO": "romania", "RS": "serbia",
    "SK": "slovakia", "SI": "slovenia", "ES": "spain", "SE": "sweden",
    "CH": "switzerland", "UA": "ukraine", "GB": "united-kingdom",
}
METEOALARM_COUNTRIES = tuple(METEOALARM_SLUGS)
METEOALARM_FEED_URL = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-{slug}"
METEOALARM_PAGE_URL = "https://meteoalarm.org"
_METEOALARM_TTL = 240.0
_METEOALARM_REGION_TTL = 30 * 86400
_METEOALARM_PROJECT = "meteoalarm-pm-group%2Fdocuments"
_METEOALARM_GEOCODE_FALLBACK = (
    "https://gitlab.com/meteoalarm-pm-group/documents/-/raw/master/"
    "MeteoAlarm_Geocodes_2026_11_13.json"
)
_METEOALARM_CACHE: dict[str, dict] = {}
_METEOALARM_REGIONS: dict[str, list] = {}
_METEOALARM_REGION_ERRORS: dict[str, str] = {}
_METEOALARM_ALIASES: dict = {"time": 0.0, "map": {}}
_METEOALARM_LOCK = threading.Lock()

# Australia: one warning RSS feed per state or territory. The ACT shares the
# New South Wales feed. These warnings are state-wide, not point warnings.
BOM_FEEDS = {
    "NSW": ("New South Wales / ACT", "https://www.bom.gov.au/fwo/IDZ00054.warnings_nsw.xml"),
    "VIC": ("Victoria", "https://www.bom.gov.au/fwo/IDZ00059.warnings_vic.xml"),
    "QLD": ("Queensland", "https://www.bom.gov.au/fwo/IDZ00056.warnings_qld.xml"),
    "WA": ("Western Australia", "https://www.bom.gov.au/fwo/IDZ00060.warnings_wa.xml"),
    "SA": ("South Australia", "https://www.bom.gov.au/fwo/IDZ00057.warnings_sa.xml"),
    "TAS": ("Tasmania", "https://www.bom.gov.au/fwo/IDZ00058.warnings_tas.xml"),
    "NT": ("Northern Territory", "https://www.bom.gov.au/fwo/IDZ00055.warnings_nt.xml"),
}
_BOM_TTL = 240.0
_BOM_CACHE: dict[str, dict] = {}
_BOM_LOCK = threading.Lock()

# Feed metadata and fetchers. Fetchers receive the place dict and return raw
# dicts with a "feed" key. Metadata-only entries are handled by api.py.
FEEDS = (
    {"id": "nws", "name": "National Weather Service", "countries": ("US",)},
    {"id": "spc", "name": "Storm Prediction Center", "countries": ("US",)},
    {"id": "eccc", "name": "Environment Canada", "countries": ("CA",)},
    {"id": "dwd", "name": "Deutscher Wetterdienst (DWD)", "countries": ("DE",),
     "fetch": "dwd"},
    {"id": "meteoalarm", "name": "MeteoAlarm (Europe)",
     "countries": METEOALARM_COUNTRIES, "fetch": "meteoalarm"},
    {"id": "bom", "name": "Bureau of Meteorology (Australia)", "countries": ("AU",),
     "fetch": "bom"},
)
def _country(place: dict) -> str:
    return str((place or {}).get("country_code") or "").upper()


def coverage(place: dict) -> dict:
    """Describe the official local warning coverage for a place."""
    cc = _country(place)
    entries = [feed for feed in FEEDS if cc in feed["countries"]]
    names = [feed["name"] for feed in entries]
    ids = [feed["id"] for feed in entries]
    error = _feed_error(place)
    return {"country_code": cc, "feeds": names, "feed_ids": ids, "official": bool(names),
            "error": error}


def _feed_error(place: dict) -> str:
    cc = _country(place)
    if cc == "DE" and _DWD_CACHE.get("error"):
        return "DWD feed is not reachable"
    if cc in METEOALARM_SLUGS and ((_METEOALARM_CACHE.get(cc) or {}).get("error")
                                   or _METEOALARM_REGION_ERRORS.get(cc)):
        return "MeteoAlarm feed is not reachable"
    if cc == "AU":
        state = _bom_state(place)
        if state and (_BOM_CACHE.get(state) or {}).get("error"):
            return "Bureau of Meteorology feed is not reachable"
    return ""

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
        elif feed["id"] == "meteoalarm":
            out.extend(fetch_meteoalarm(place))
        elif feed["id"] == "bom":
            out.extend(fetch_bom(place))
    return out


# ------------------------------------------------------------------ MeteoAlarm
_ATOM = "{http://www.w3.org/2005/Atom}"
_CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"


def _plain(text: str) -> str:
    """Fold case and accents so area names match between languages."""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _meteoalarm_url(prefix: str, fallback: str) -> str:
    """Find the newest MeteoAlarm geocode file; fall back to the known name."""
    override = os.environ.get("WAM_METEOALARM_URL", "").strip()
    if override:
        return override.rstrip("/") + "/" + fallback.rsplit("/", 1)[-1]
    try:
        data = api.get_json(
            f"https://gitlab.com/api/v4/projects/{_METEOALARM_PROJECT}/repository/tree"
            "?per_page=100", timeout=12, retries=0)
        names = [str(item.get("name") or "") for item in data if isinstance(item, dict)]
        wanted = [n for n in names if n.startswith(prefix) and n.endswith(".json" if prefix.endswith("Geocodes_") else ".csv")]
        if wanted:
            return ("https://gitlab.com/meteoalarm-pm-group/documents/-/raw/master/"
                    + max(wanted))
    except Exception:
        pass
    return fallback


def _meteoalarm_aliases() -> dict:
    """Map other region codes (NUTS2, NUTS3, WARNCELL) to the EMMA_ID code."""
    with _METEOALARM_LOCK:
        cached = _METEOALARM_ALIASES.get("map") or {}
        if cached and time.time() - float(_METEOALARM_ALIASES.get("time") or 0) < _METEOALARM_REGION_TTL:
            return cached
    mapping = cached
    try:
        url = _meteoalarm_url(
            "MeteoAlarm_Geocodes-Aliases_",
            "https://gitlab.com/meteoalarm-pm-group/documents/-/raw/master/"
            "MeteoAlarm_Geocodes-Aliases_2026_11_13.csv")
        lines = api.get_text(url, timeout=20, retries=1).splitlines()
        fresh: dict[str, str] = {}
        for line in lines[1:]:
            parts = [p.strip().upper() for p in line.split(",")]
            if len(parts) >= 2 and parts[0] and parts[1]:
                fresh[parts[1]] = parts[0]
        if fresh:
            mapping = fresh
            with _METEOALARM_LOCK:
                _METEOALARM_ALIASES["time"] = time.time()
                _METEOALARM_ALIASES["map"] = mapping
    except Exception:
        pass
    return mapping


def _meteoalarm_regions(cc: str) -> list:
    """Region polygons for one country, cached in the data folder.

    The MeteoAlarm geocode file holds every region (about 31 MB). The first
    lookup for a country keeps only that country, so later lookups are small.
    """
    cc = cc.upper()
    with _METEOALARM_LOCK:
        if cc in _METEOALARM_REGIONS:
            return _METEOALARM_REGIONS[cc]
    path = config.CACHE_DIR / f"meteoalarm_regions_{cc}.json"
    regions: list = []
    try:
        if path.exists() and time.time() - path.stat().st_mtime < _METEOALARM_REGION_TTL:
            regions = json.loads(path.read_text(encoding="utf-8")).get("regions") or []
    except (OSError, ValueError):
        regions = []
    if not regions:
        try:
            raw = api.get_bytes(_meteoalarm_url("MeteoAlarm_Geocodes_", _METEOALARM_GEOCODE_FALLBACK),
                                timeout=120, retries=1)
            data = json.loads(raw.decode("utf-8", "replace"))
            fresh_regions: list = []
            for feature in data.get("features") or []:
                props = feature.get("properties") or {}
                if str(props.get("country") or "").upper() != cc:
                    continue
                geometry = feature.get("geometry")
                code = str(props.get("code") or "").upper()
                if code and isinstance(geometry, dict):
                    fresh_regions.append({"code": code, "name": props.get("name") or "",
                                          "geometry": geometry})
            regions = fresh_regions
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"regions": regions}), encoding="utf-8")
                os.replace(tmp, path)
            except OSError:
                pass
            del data
        except Exception:
            with _METEOALARM_LOCK:
                _METEOALARM_REGION_ERRORS[cc] = "unreachable"
            regions = regions or []
        else:
            with _METEOALARM_LOCK:
                _METEOALARM_REGION_ERRORS.pop(cc, None)
    else:
        with _METEOALARM_LOCK:
            _METEOALARM_REGION_ERRORS.pop(cc, None)
    with _METEOALARM_LOCK:
        _METEOALARM_REGIONS[cc] = regions
    return regions


def _meteoalarm_regions_at(place: dict) -> list[dict]:
    """All EMMA regions whose polygon contains the place.

    Region polygons overlap: Paris, for example, is inside both "Paris et
    Petite Ceinture" (FR067) and "Paris" (FR101). France publishes warnings
    under NUTS3 codes, so the lookup must keep every region it finds.
    """
    cc = _country(place)
    if cc not in METEOALARM_SLUGS:
        return []
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        return []
    hits: list[dict] = []
    try:
        for region in _meteoalarm_regions(cc):
            if point_in_geometry(lat, lon, region.get("geometry")):
                hits.append(region)
    except Exception:
        pass
    return hits


def _meteoalarm_region(place: dict) -> tuple[str, str]:
    """Return (EMMA_ID, area name) for the place, or ('', '') when unknown."""
    hits = _meteoalarm_regions_at(place)
    if hits:
        return hits[0].get("code") or "", hits[0].get("name") or ""
    return "", ""


def _meteoalarm_entries(cc: str) -> list[dict]:
    """Fetch and cache the parsed Atom feed entries for one country."""
    now = time.time()
    with _METEOALARM_LOCK:
        cached = _METEOALARM_CACHE.get(cc) or {}
        if cached.get("entries") is not None and now - float(cached.get("time") or 0) < _METEOALARM_TTL:
            return cached["entries"]
    slug = METEOALARM_SLUGS.get(cc)
    entries: list[dict] = cached.get("entries") or []
    if not slug:
        return entries
    try:
        text = api.get_text(METEOALARM_FEED_URL.format(slug=slug), timeout=20, retries=1)
        root = ET.fromstring(text)
        fresh: list[dict] = []
        for entry in root.findall(_ATOM + "entry"):
            status = (entry.findtext(_CAP + "status") or "Actual").strip().lower()
            msg_type = (entry.findtext(_CAP + "message_type") or "Alert").strip().lower()
            if status != "actual" or msg_type == "cancel":
                continue
            identifier = (entry.findtext(_CAP + "identifier") or "").strip()
            event = (entry.findtext(_CAP + "event") or "Weather warning").strip()
            area = (entry.findtext(_CAP + "areaDesc") or "").strip()
            codes = []
            for geo in entry.findall(_CAP + "geocode"):
                # The cap:geocode wrapper is CAP; valueName and value inherit
                # the default Atom namespace in the MeteoAlarm feeds.
                value = (geo.findtext(_ATOM + "value") or geo.findtext("value") or "").strip().upper()
                if value:
                    codes.append(value)
            if not identifier and not event:
                continue
            link = ""
            fallback_link = ""
            for item in entry.findall(_ATOM + "link"):
                href = item.get("href") or ""
                if "meteoalarm.org" not in href:
                    continue
                if not fallback_link:
                    fallback_link = href
                if item.get("title") and "geocode" in href:
                    link = href
            fresh.append({
                "id": identifier,
                "event": event,
                "area": area,
                "codes": codes,
                "severity": (entry.findtext(_CAP + "severity") or "Moderate").strip(),
                "headline": (entry.findtext(_ATOM + "title") or event).strip(),
                "onset": (entry.findtext(_CAP + "onset") or entry.findtext(_CAP + "effective") or "").strip(),
                "expires": (entry.findtext(_CAP + "expires") or "").strip(),
                "link": link or fallback_link or METEOALARM_PAGE_URL,
            })
        entries = fresh
        with _METEOALARM_LOCK:
            _METEOALARM_CACHE[cc] = {"time": time.time(), "entries": entries, "error": ""}
    except Exception:
        with _METEOALARM_LOCK:
            _METEOALARM_CACHE[cc] = {"time": cached.get("time") or 0, "entries": entries,
                                     "error": "unreachable"}
    return entries


def fetch_meteoalarm(place: dict) -> list[dict]:
    """Active MeteoAlarm warnings for the region that contains the place."""
    cc = _country(place)
    if cc not in METEOALARM_SLUGS:
        return []
    regions = _meteoalarm_regions_at(place)
    region_codes = [r.get("code") or "" for r in regions if r.get("code")]
    aliases = _meteoalarm_aliases() if region_codes else {}
    wanted_codes = set(region_codes)
    wanted_codes.update(alias for alias, emma in aliases.items() if emma in wanted_codes)
    wanted_names = {_plain(r.get("name")) for r in regions} - {""}
    wanted_names.update({_plain((place or {}).get("admin1")),
                         _plain((place or {}).get("name"))} - {""})
    out: list[dict] = []
    seen: set[str] = set()
    for entry in _meteoalarm_entries(cc):
        if _expired({"EXPIRES": entry.get("expires")}):
            continue
        entry_codes = entry.get("codes") or []
        matched_code = next((c for c in entry_codes if c in wanted_codes), "")
        matched = bool(matched_code)
        if not matched and wanted_names:
            matched = _plain(entry.get("area")) in wanted_names
        if not matched:
            continue
        area = entry.get("area") or ""
        identifier = entry.get("id") or ""
        key = f"{identifier}|{matched_code or area}"
        if key in seen:
            continue
        seen.add(key)
        event = entry.get("event") or "Weather warning"
        out.append({
            "feed": "meteoalarm",
            "id": f"meteoalarm-{identifier}-{matched_code or _plain(area)}",
            "event": event,
            "severity": entry.get("severity") or "Moderate",
            "headline": entry.get("headline") or f"{event} - {area}",
            "description": f"{event}. {area}." if area else event,
            "instruction": "",
            "area": area,
            "onset": entry.get("onset") or "",
            "ends": entry.get("expires") or "",
            "link": entry.get("link") or METEOALARM_PAGE_URL,
            "sender": "MeteoAlarm",
        })
    return out


# ------------------------------------------------------------------ Australia BOM
_BOM_ALIASES = {
    "new south wales": "NSW", "nsw": "NSW", "australian capital territory": "NSW",
    "act": "NSW", "victoria": "VIC", "vic": "VIC", "queensland": "QLD", "qld": "QLD",
    "western australia": "WA", "wa": "WA", "south australia": "SA", "sa": "SA",
    "tasmania": "TAS", "tas": "TAS", "northern territory": "NT", "nt": "NT",
}


def _bom_state(place: dict) -> str:
    if _country(place) != "AU":
        return ""
    for field in ("admin1", "name"):
        key = str((place or {}).get(field) or "").strip().lower()
        if key in _BOM_ALIASES:
            return _BOM_ALIASES[key]
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        return ""
    if lon < 129.0:
        return "WA"
    if lat < -39.2:
        return "TAS"
    if lon < 138.0 and lat > -26.0:
        return "NT"
    if lon < 141.0 and lat <= -26.0:
        return "SA"
    if lat > -29.0:
        return "QLD"
    if 148.7 <= lon <= 149.5 and -35.95 <= lat <= -35.1:
        return "NSW"  # Australian Capital Territory uses the NSW feed
    if lat < -33.98 and 140.96 <= lon <= 150.0:
        return "VIC"
    return "NSW"


def _bom_clean_title(title: str) -> str:
    text = re.sub(r"^\d{1,2}/\d{1,2}:\d{2}\s+[A-Za-z]{2,5}\s+", "", str(title or "").strip())
    return re.sub(r"\s*\([A-Z]{2,3}\)\s*$", "", text).strip() or "Weather warning"


def _bom_severity(title: str) -> str:
    text = str(title or "").lower()
    if any(word in text for word in ("catastrophic", "extreme", "emergency", "code red")):
        return "extreme"
    if any(word in text for word in ("severe", "cyclone", "tsunami", "flood warning",
                                      "heatwave", "fire weather", "gale", "storm force",
                                      "damaging", "destructive")):
        return "severe"
    return "moderate"


# The Bureau of Meteorology blocks request agents that do not start with a
# browser-compatible Mozilla prefix and returns HTTP 403.
_BOM_HEADERS = {"User-Agent": f"Mozilla/5.0 WeatherAlertMonitor/{config.VERSION}"}


def _bom_entries(state: str) -> list[dict]:
    now = time.time()
    with _BOM_LOCK:
        cached = _BOM_CACHE.get(state) or {}
        if cached.get("entries") is not None and now - float(cached.get("time") or 0) < _BOM_TTL:
            return cached["entries"]
    entries = cached.get("entries") or []
    feed = BOM_FEEDS.get(state)
    if not feed:
        return entries
    try:
        text = api.get_text(feed[1], timeout=20, retries=1, headers=_BOM_HEADERS)
        root = ET.fromstring(text)
        fresh: list[dict] = []
        for item in root.iter("item"):
            raw_title = (item.findtext("title") or "").strip()
            if not raw_title:
                continue
            title = _bom_clean_title(raw_title)
            link = (item.findtext("link") or "").strip()
            guid = (item.findtext("guid") or link or raw_title).strip()
            published = (item.findtext("pubDate") or "").strip()
            # Use the feed GUID only, so a reissue with a new pubDate keeps
            # the same alert identity and becomes a warning update.
            digest = hashlib.sha1(guid.encode("utf-8")).hexdigest()[:16]
            fresh.append({
                "id": f"bom-{digest}",
                "event": title,
                "severity": _bom_severity(title),
                "headline": f"{title} - {feed[0]}",
                "description": raw_title,
                "link": link or "https://www.bom.gov.au/weather-and-climate/warnings-and-alerts",
                "published": published,
            })
        entries = fresh
        with _BOM_LOCK:
            _BOM_CACHE[state] = {"time": time.time(), "entries": entries, "error": ""}
    except Exception:
        with _BOM_LOCK:
            _BOM_CACHE[state] = {"time": cached.get("time") or 0, "entries": entries,
                                 "error": "unreachable"}
    return entries


def fetch_bom(place: dict) -> list[dict]:
    """Active Bureau of Meteorology warnings for the place's state."""
    state = _bom_state(place)
    feed = BOM_FEEDS.get(state)
    if not feed:
        return []
    out: list[dict] = []
    for entry in _bom_entries(state):
        out.append({
            "feed": "bom",
            "id": entry["id"],
            "event": entry["event"],
            "severity": entry["severity"],
            "headline": entry["headline"],
            "description": entry["description"],
            "instruction": "",
            "area": feed[0],
            "onset": "",
            "ends": "",
            "link": entry["link"],
            "sender": "Bureau of Meteorology",
        })
    return out
