"""NOAA Space Weather Prediction Center (SWPC) space weather and aurora.

All feeds are public domain and need no key:

* planetary Kp index: https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json
* space weather alerts: https://services.swpc.noaa.gov/products/alerts.json
* aurora forecast grid: https://services.swpc.noaa.gov/json/ovation_aurora_latest.json

Kp and alerts are cached globally for 10 minutes and the aurora grid for
15 minutes, so refreshes do not hammer the service. The aurora grid is only
downloaded when a storm is active or the place is at a high enough latitude.
"""
from __future__ import annotations

import math
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from . import api

SOURCE = "NOAA SWPC"
KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
ALERTS_URL = "https://services.swpc.noaa.gov/products/alerts.json"
AURORA_URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"

_KP_TTL = 600.0
_AURORA_TTL = 900.0
_LOCK = threading.Lock()
_KP_CACHE: tuple[float, dict | None] | None = None
_ALERTS_CACHE: tuple[float, list[dict]] | None = None
_AURORA_CACHE: tuple[float, dict | None] | None = None
_KEYWORDS = ("WARNING", "WATCH", "ALERT", "GEOMAGNETIC STORM",
             "SOLAR RADIATION STORM", "RADIO BLACKOUT")


def clear_cache() -> None:
    """Forget cached SWPC results (used by tests)."""
    global _KP_CACHE, _ALERTS_CACHE, _AURORA_CACHE
    with _LOCK:
        _KP_CACHE = None
        _ALERTS_CACHE = None
        _AURORA_CACHE = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def _iso(stamp: datetime | None) -> str:
    if stamp is None:
        return ""
    return stamp.replace(microsecond=0).isoformat()


def _parse_kp(payload) -> dict | None:
    """Accept both SWPC object lists and older header + row arrays."""
    rows = payload if isinstance(payload, list) else []
    if not rows:
        return None
    parsed = []
    if isinstance(rows[0], dict):
        for row in rows:
            if not isinstance(row, dict):
                continue
            kp = row.get("Kp", row.get("kp"))
            if not isinstance(kp, (int, float)):
                try:
                    kp = float(kp)
                except (TypeError, ValueError):
                    continue
            stamp = _parse_time(row.get("time_tag") or row.get("time"))
            parsed.append({
                "kp": float(kp),
                "time_tag": str(row.get("time_tag") or row.get("time") or ""),
                "time": stamp,
                "a_running": row.get("a_running"),
                "station_count": row.get("station_count"),
            })
    elif isinstance(rows[0], (list, tuple)):
        header = [str(cell).strip().lower() for cell in rows[0]]
        time_idx = header.index("time_tag") if "time_tag" in header else 0
        kp_idx = header.index("kp") if "kp" in header else 1
        for row in rows[1:]:
            if not isinstance(row, (list, tuple)) or len(row) <= max(time_idx, kp_idx):
                continue
            try:
                kp = float(row[kp_idx])
            except (TypeError, ValueError):
                continue
            raw_time = str(row[time_idx] or "")
            parsed.append({"kp": kp, "time_tag": raw_time, "time": _parse_time(raw_time),
                           "a_running": None, "station_count": None})
    if not parsed:
        return None
    # Keep file order (oldest to newest) but choose the row with the latest time.
    latest = parsed[-1]
    timed = [row for row in parsed if row["time"]]
    if timed:
        latest = max(timed, key=lambda row: row["time"])
    return latest


def _kp_level(kp: float | None) -> str:
    if not isinstance(kp, (int, float)):
        return "unknown"
    if kp < 4:
        return "quiet"
    if kp < 5:
        return "active"
    if kp < 6:
        return "storm"
    if kp < 7:
        return "moderate_storm"
    if kp < 8:
        return "strong_storm"
    if kp < 9:
        return "severe_storm"
    return "extreme_storm"


def _g_scale(kp: float | None) -> str:
    if not isinstance(kp, (int, float)) or kp < 5:
        return "G0"
    if kp < 6:
        return "G1"
    if kp < 7:
        return "G2"
    if kp < 8:
        return "G3"
    if kp < 9:
        return "G4"
    return "G5"


def _guess_severity(message: str) -> str:
    up = (message or "").upper()
    if re.search(r"\b[GRS][45]\b", up):
        return "extreme"
    if re.search(r"\b[GRS]3\b", up) or "WARNING" in up:
        return "severe"
    if re.search(r"\b[GRS][12]\b", up) or "WATCH" in up:
        return "moderate"
    return "minor"


def _headline(message: str, code: str = "") -> str:
    lines = [line.strip() for line in str(message or "").replace("\r\n", "\n").split("\n")]
    for line in lines:
        if not line:
            continue
        low = line.lower()
        if low.startswith(("space weather message code", "serial number", "issue time")):
            continue
        if any(word in line.upper() for word in _KEYWORDS):
            return line[:200]
    for line in lines:
        if line and not line.lower().startswith(("space weather message code",
                                                  "serial number", "issue time")):
            return line[:200]
    return code or "Space weather message"


def _parse_alerts(payload, now: datetime | None = None) -> list[dict]:
    now = now or _utcnow()
    cutoff = now - timedelta(hours=48)
    out = []
    rows = payload if isinstance(payload, list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        message = str(row.get("message") or "")
        if not message:
            continue
        up = message.upper()
        if not any(word in up for word in _KEYWORDS):
            continue
        issued = _parse_time(row.get("issue_datetime"))
        if issued is not None and issued < cutoff:
            continue
        if issued is None or issued > now + timedelta(hours=1):
            continue
        code = str(row.get("product_id") or "")
        out.append({
            "headline": _headline(message, code),
            "code": code,
            "issued": _iso(issued),
            "issued_ms": int(issued.timestamp() * 1000),
            "severity_guess": _guess_severity(message),
        })
    out.sort(key=lambda item: item["issued_ms"], reverse=True)
    return out[:5]


def _fetch_kp() -> tuple[dict | None, str]:
    global _KP_CACHE
    with _LOCK:
        hit = _KP_CACHE
    if hit and time.time() - hit[0] < _KP_TTL:
        return (dict(hit[1]) if hit[1] else None), ""
    try:
        payload = api.get_json(KP_URL, timeout=12, retries=1)
        parsed = _parse_kp(payload)
        if parsed is None:
            raise ValueError("No Kp rows in response")
        stamp = _parse_time(parsed.get("time_tag")) or _utcnow()
        result = {
            "kp": round(float(parsed["kp"]), 2),
            "time_tag": parsed.get("time_tag") or "",
            "time": _iso(stamp),
            "a_running": parsed.get("a_running"),
            "station_count": parsed.get("station_count"),
            "observed_ms": int(stamp.timestamp() * 1000),
        }
        with _LOCK:
            _KP_CACHE = (time.time(), dict(result))
        return result, ""
    except Exception as exc:  # noqa: BLE001
        return None, str(exc) or exc.__class__.__name__


def _fetch_alerts() -> tuple[list[dict], str]:
    global _ALERTS_CACHE
    with _LOCK:
        hit = _ALERTS_CACHE
    if hit and time.time() - hit[0] < _KP_TTL:
        return [dict(item) for item in hit[1]], ""
    try:
        payload = api.get_json(ALERTS_URL, timeout=12, retries=1)
        if not isinstance(payload, list):
            raise ValueError("Unexpected alerts response")
        result = _parse_alerts(payload)
        with _LOCK:
            _ALERTS_CACHE = (time.time(), [dict(item) for item in result])
        return result, ""
    except Exception as exc:  # noqa: BLE001
        return [], str(exc) or exc.__class__.__name__


def _aurora_at(payload: dict, lat: float, lon: float) -> tuple[float, str]:
    coords = payload.get("coordinates") if isinstance(payload, dict) else None
    best = 0.0
    lat_span = 1.5
    lon_span = 1.5 / max(0.25, math.cos(math.radians(max(-80.0, min(80.0, lat)))))
    lon_span = min(6.0, max(1.5, lon_span))
    if isinstance(coords, list):
        for row in coords:
            if not isinstance(row, (list, tuple)) or len(row) < 3:
                continue
            try:
                p_lon, p_lat, value = float(row[0]), float(row[1]), float(row[2])
            except (TypeError, ValueError):
                continue
            if abs(p_lat - lat) > lat_span:
                continue
            dlon = abs(((p_lon - lon + 180.0) % 360.0) - 180.0)
            if dlon > lon_span:
                continue
            if value > best:
                best = value
    stamp = str(payload.get("Observation Time") or payload.get("Forecast Time") or "")
    return round(max(0.0, min(100.0, best)), 0), stamp


def _fetch_aurora(lat: float, lon: float) -> tuple[float | None, str, str]:
    global _AURORA_CACHE
    with _LOCK:
        hit = _AURORA_CACHE
    payload = None
    err = ""
    if hit and time.time() - hit[0] < _AURORA_TTL:
        payload = hit[1]
    else:
        try:
            raw = api.get_json(AURORA_URL, timeout=15, retries=0)
            if not isinstance(raw, dict) or not raw.get("coordinates"):
                raise ValueError("Unexpected aurora response")
            payload = raw
            with _LOCK:
                _AURORA_CACHE = (time.time(), payload)
        except Exception as exc:  # noqa: BLE001
            return None, "", str(exc) or exc.__class__.__name__
    if not isinstance(payload, dict):
        return None, "", err
    value, stamp = _aurora_at(payload, lat, lon)
    return value, stamp, err


def fetch_space(lat: float, lon: float) -> dict:
    """Fetch Kp, recent SWPC alerts and local aurora chance. Never raises."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {
            "available": False, "kp": None, "kp_time": "", "kp_level": "unknown",
            "g_scale": "G0", "alerts": [], "aurora_pct": None, "aurora_time": "",
            "place_lat": None, "place_lon": None, "error": "Bad coordinates",
            "source": SOURCE,
        }
    kp_data, kp_error = _fetch_kp()
    alerts, alerts_error = _fetch_alerts()
    errors = [e for e in (kp_error, alerts_error) if e]
    available = kp_data is not None or bool(alerts)
    kp = kp_data.get("kp") if kp_data else None
    kp_time = (kp_data or {}).get("time") or ""
    aurora_pct = 0.0
    aurora_time = ""
    aurora_error = ""
    # The aurora oval reaches lower latitudes during storms. Skip the large
    # grid for quiet low-latitude places where it cannot add useful data.
    want_aurora = (-60.0 <= lat <= 75.0) and (
        (isinstance(kp, (int, float)) and kp >= 4.0) or abs(lat) >= 50.0)
    if available and want_aurora:
        value, stamp, aurora_error = _fetch_aurora(lat, lon)
        if value is not None:
            aurora_pct = value
            aurora_time = stamp
        else:
            aurora_pct = None
    all_errors = []
    for item in errors + ([aurora_error] if aurora_error else []):
        if item and item not in all_errors:
            all_errors.append(item)
    error_text = "; ".join(all_errors)
    return {
        "available": bool(available),
        "kp": kp,
        "kp_time": kp_time,
        "kp_level": _kp_level(kp),
        "g_scale": _g_scale(kp),
        "alerts": alerts,
        "aurora_pct": aurora_pct,
        "aurora_time": aurora_time,
        "place_lat": lat,
        "place_lon": lon,
        "error": error_text,
        "source": SOURCE,
    }


def derive_alerts(data: dict | None, place: dict | None = None) -> list[dict]:
    """Plain alert dictionaries for geomagnetic storms and aurora."""
    if not isinstance(data, dict) or not data.get("available"):
        return []
    out: list[dict] = []
    kp = data.get("kp")
    kp_time = data.get("kp_time") or ""
    if isinstance(kp, (int, float)):
        g_scale = data.get("g_scale") or _g_scale(kp)
        if kp >= 7:
            out.append({
                "category": "space", "severity": "extreme",
                "title": "Severe geomagnetic storm",
                "headline": f"Kp index {kp:.1f} ({g_scale})",
                "description": ("A strong geomagnetic storm is active. Aurora can reach "
                                "low latitudes. GPS, high-frequency radio and power grids "
                                "may have problems at high latitudes."),
                "instruction": ("Expect possible GPS and radio problems. Follow local "
                                "power and aviation advice and protect sensitive electronics."),
                "onset": kp_time, "ends": "", "key": "geomagnetic",
                "source": SOURCE, "kp": kp, "g_scale": g_scale,
            })
        elif kp >= 5:
            out.append({
                "category": "space", "severity": "severe",
                "title": "Geomagnetic storm",
                "headline": f"Kp index {kp:.1f} ({g_scale})",
                "description": ("A geomagnetic storm is active. Aurora is possible at "
                                "high latitudes. GPS and radio signals can be less stable."),
                "instruction": ("Expect possible GPS and radio problems at high latitudes "
                                "and follow local power advice."),
                "onset": kp_time, "ends": "", "key": "geomagnetic",
                "source": SOURCE, "kp": kp, "g_scale": g_scale,
            })
        elif kp >= 4:
            out.append({
                "category": "space", "severity": "moderate",
                "title": "Active space weather",
                "headline": f"Kp index {kp:.1f} ({g_scale})",
                "description": ("Space weather is active. High-latitude aurora is possible "
                                "and weak geomagnetic effects can occur."),
                "instruction": ("Aurora watchers should look for clear dark sky. No "
                                "special action is needed for most people."),
                "onset": kp_time, "ends": "", "key": "geomagnetic",
                "source": SOURCE, "kp": kp, "g_scale": g_scale,
            })
    aurora = data.get("aurora_pct")
    if (isinstance(kp, (int, float)) and kp >= 5
            and isinstance(aurora, (int, float)) and aurora >= 10):
        severe = aurora >= 30
        out.append({
            "category": "space", "severity": "severe" if severe else "moderate",
            "title": "Aurora possible",
            "headline": f"Aurora chance {aurora:.0f}% near the place",
            "description": ("During the current geomagnetic storm the NOAA aurora model "
                            "shows a chance to see aurora from this area."),
            "instruction": ("Look for clear, dark sky away from city lights. Check the "
                            "night cloud forecast before you go out."),
            "onset": data.get("aurora_time") or kp_time, "ends": "", "key": "aurora",
            "source": SOURCE, "kp": kp, "aurora_pct": aurora,
        })
    seen = set()
    used_titles = {str(item.get("title") or "") for item in out}
    for index, item in enumerate((data.get("alerts") or [])[:3]):
        if not isinstance(item, dict):
            continue
        headline = str(item.get("headline") or "").strip()
        if not headline:
            continue
        code = str(item.get("code") or "")
        issued = str(item.get("issued") or "")
        signature = (code, issued, headline)
        if signature in seen:
            continue
        seen.add(signature)
        severity = str(item.get("severity_guess") or "moderate").lower()
        if severity not in ("minor", "moderate", "severe", "extreme"):
            severity = "moderate"
        title = f"Space weather: {headline[:72]}"
        if title in used_titles:
            suffix = code or str(index + 1)
            title = f"{title[:68]} ({suffix})"
            count = 2
            while title in used_titles:
                title = f"Space weather: {headline[:56]} ({suffix}-{count})"
                count += 1
        used_titles.add(title)
        out.append({
            "category": "space", "severity": severity,
            "title": title,
            "headline": headline[:200],
            "description": (f"NOAA SWPC reports: {headline[:300]}. Radio, GPS and "
                            "aurora conditions can change during this event."),
            "instruction": ("Follow NOAA SWPC updates. GPS and high-frequency radio can "
                            "be less reliable during space weather events."),
            "onset": issued, "ends": "", "key": f"advisory-{code or index}",
            "source": SOURCE, "code": code, "advisory": True,
        })
    return out
