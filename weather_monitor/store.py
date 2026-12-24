"""JSON settings store with atomic writes and a small cache helper."""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path

from . import config


def _merge(defaults: dict, incoming: dict) -> dict:
    out = copy.deepcopy(defaults)
    for key, value in (incoming or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.SETTINGS_FILE)
        self.data = copy.deepcopy(config.DEFAULT_SETTINGS)
        self._lock = threading.RLock()
        self._dirty = False
        self.load()

    # ------------------------------------------------------------ persistence
    def load(self) -> None:
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data = _merge(config.DEFAULT_SETTINGS, raw)
        except (OSError, ValueError):
            self.data = copy.deepcopy(config.DEFAULT_SETTINGS)

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
                self._dirty = False
            except OSError:
                pass

    def touch(self) -> None:
        self._dirty = True

    # ------------------------------------------------------------ access
    def get(self, dotted: str, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value) -> None:
        with self._lock:
            parts = dotted.split(".")
            node = self.data
            for part in parts[:-1]:
                if not isinstance(node.get(part), dict):
                    node[part] = {}
                node = node[part]
            node[parts[-1]] = value
            self._dirty = True

    # convenience ------------------------------------------------------
    @property
    def place(self) -> dict:
        return dict(self.get("place", {}) or {})

    @staticmethod
    def place_key(place: dict) -> str:
        try:
            return f"{float(place['lat']):.3f},{float(place['lon']):.3f}"
        except (KeyError, TypeError, ValueError):
            return ""

    @property
    def places(self) -> list[dict]:
        """Every watched place, active place first."""
        out, seen = [], set()
        raw = self.get("places", []) or []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict) or item.get("lat") is None:
                    continue
                key = self.place_key(item)
                if not key or key in seen:
                    continue
                seen.add(key)
                out.append(dict(item))
        active = self.place
        if active.get("lat") is not None:
            key = self.place_key(active)
            if key and key not in seen:
                out.insert(0, active)
        return out[:8]

    def set_place(self, place: dict) -> None:
        entry = {
            "name": place.get("name", ""),
            "admin1": place.get("admin1", "") or "",
            "country": place.get("country", "") or "",
            "country_code": (place.get("country_code", "") or "").upper(),
            "lat": round(float(place["lat"]), 4),
            "lon": round(float(place["lon"]), 4),
            "timezone": place.get("timezone", "auto") or "auto",
        }
        key = self.place_key(entry)
        others = [p for p in self.places if self.place_key(p) != key]
        self.set("places", ([entry] + others)[:8])
        self.set("place", entry)

    def select_place(self, key: str) -> bool:
        for place in self.places:
            if self.place_key(place) == key:
                self.set("place", place)
                return True
        return False

    def remove_place(self, key: str) -> None:
        remaining = [p for p in self.places if self.place_key(p) != key]
        self.set("places", remaining)
        if self.place_key(self.place) == key:
            self.set("place", remaining[0] if remaining else {
                "name": "", "admin1": "", "country": "", "country_code": "",
                "lat": None, "lon": None, "timezone": "auto",
            })

    def watch_places(self) -> list[dict]:
        """The active place first, then the other places to watch."""
        active = self.place
        active_key = self.place_key(active)
        others = [p for p in self.places if self.place_key(p) != active_key]
        out = ([active] if active_key else []) + others
        return out[:8]

    def has_place(self) -> bool:
        p = self.get("place", {})
        return isinstance(p, dict) and p.get("lat") is not None and p.get("lon") is not None

    def temp_unit(self) -> str:
        return self.get("units.temp", "c")

    def wind_unit(self) -> str:
        return self.get("units.wind", "kmh")

    def pressure_unit(self) -> str:
        return self.get("units.pressure", "hpa")

    def refresh_seconds(self) -> int:
        try:
            minutes = int(self.get("refresh_minutes", config.DEFAULT_REFRESH))
        except (TypeError, ValueError):
            minutes = config.DEFAULT_REFRESH
        return max(1, min(180, minutes)) * 60

    # alert bookkeeping ------------------------------------------------
    def mark_seen(self, alert_id: str) -> None:
        seen = self.get("seen_alerts", {}) or {}
        seen[alert_id] = int(time.time())
        cutoff = time.time() - 7 * 86400
        self.set("seen_alerts", {k: v for k, v in seen.items() if isinstance(v, (int, float)) and v >= cutoff})

    def was_seen(self, alert_id: str) -> bool:
        return alert_id in (self.get("seen_alerts", {}) or {})

    # acknowledgement bookkeeping -------------------------------------
    def mark_acknowledged(self, alert_id: str) -> None:
        acked = dict(self.get("acknowledged_alerts", {}) or {})
        acked[alert_id] = int(time.time())
        cutoff = time.time() - 7 * 86400
        self.set("acknowledged_alerts",
                 {k: v for k, v in acked.items()
                  if isinstance(v, (int, float)) and v >= cutoff})

    def was_acknowledged(self, alert_id: str) -> bool:
        acked = self.get("acknowledged_alerts", {}) or {}
        value = acked.get(alert_id)
        if not isinstance(value, (int, float)):
            return False
        return value >= time.time() - 7 * 86400


class JsonCache:
    """Tiny TTL cache backed by a JSON file."""

    def __init__(self, path: Path, ttl: float = 300):
        self.path = Path(path)
        self.ttl = ttl

    def read(self, allow_expired: bool = True):
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        age = time.time() - float(payload.get("_saved", 0))
        if not allow_expired and age > self.ttl:
            return None
        return payload.get("data")

    def write(self, data) -> None:
        try:
            self.path.write_text(
                json.dumps({"_saved": time.time(), "data": data}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass


# ------------------------------------------------------------------ history
_history_lock = threading.Lock()


def load_history(limit: int | None = None) -> list[dict]:
    try:
        raw = json.loads(config.ALERT_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    rows = [row for row in raw if isinstance(row, dict)]
    return rows[-limit:] if limit else rows


def append_history(entries: list[dict], limit: int = 400) -> None:
    if not entries:
        return
    with _history_lock:
        rows = load_history()
        known = {(r.get("id"), r.get("t")) for r in rows}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key = (entry.get("id"), entry.get("t"))
            if key not in known:
                rows.append(entry)
                known.add(key)
        rows = rows[-limit:]
        tmp = config.ALERT_LOG.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, config.ALERT_LOG)
        except OSError:
            pass


def clear_history() -> None:
    with _history_lock:
        try:
            config.ALERT_LOG.unlink(missing_ok=True)
        except OSError:
            pass


# ------------------------------------------------------------------ notification decisions
_notify_lock = threading.Lock()


def load_notification_log(limit: int = 20) -> list[dict]:
    try:
        raw = json.loads(config.NOTIFY_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    rows = [row for row in raw if isinstance(row, dict)]
    rows.sort(key=lambda row: float(row.get("t") or 0), reverse=True)
    return rows[:limit]


def append_notification_log(entries: list[dict], limit: int = 100) -> None:
    """Keep the latest decision for each alert, so it survives an all-clear."""
    if not entries:
        return
    with _notify_lock:
        rows = load_notification_log(limit=1000)
        by_id = {str(row.get("id") or ""): row for row in rows}
        for entry in entries:
            if isinstance(entry, dict) and entry.get("id"):
                by_id[str(entry["id"])] = entry
        merged = sorted(by_id.values(), key=lambda row: float(row.get("t") or 0),
                        reverse=True)[:limit]
        tmp = config.NOTIFY_LOG.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(merged, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, config.NOTIFY_LOG)
        except OSError:
            pass


def clear_notification_log() -> None:
    with _notify_lock:
        try:
            config.NOTIFY_LOG.unlink(missing_ok=True)
        except OSError:
            pass
