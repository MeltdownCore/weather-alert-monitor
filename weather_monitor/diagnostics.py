"""Local diagnostics: a small log file and a privacy-safe snapshot to copy.

The log stays in the app data folder (logs/diagnostics.log). The snapshot has
no place names, no coordinates and no settings that could identify the user.
It helps a bug report show the app version, the last errors and the feeds.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config

_LOCK = threading.Lock()
_MAX_BYTES = 200_000
_KEEP_LINES = 300


def log_path() -> Path:
    return config.LOG_DIR / "diagnostics.log"


def log(event: str, **fields) -> None:
    """Append one JSON line. Never raises."""
    line = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": str(event)}
    for key, value in fields.items():
        if value is None or value == "":
            continue
        if isinstance(value, (int, float, bool)):
            line[key] = value
        else:
            line[key] = str(value)[:300]
    try:
        with _LOCK:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if path.exists() and path.stat().st_size > _MAX_BYTES:
                    tail = path.read_text(encoding="utf-8", errors="replace").splitlines()[-_KEEP_LINES:]
                    path.write_text("\n".join(tail) + "\n", encoding="utf-8")
            except OSError:
                pass
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass


def recent(limit: int = 60) -> list[str]:
    try:
        lines = log_path().read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-max(1, limit):]
    except OSError:
        return []


def clear() -> None:
    with _LOCK:
        try:
            log_path().unlink(missing_ok=True)
        except OSError:
            pass


def _display_path(path) -> str:
    """Show a path without the user name where possible."""
    text = str(path)
    local = os.environ.get("LOCALAPPDATA", "")
    if local and text.lower().startswith(local.lower()):
        return "%LOCALAPPDATA%" + text[len(local):]
    try:
        home = str(Path.home())
    except Exception:
        home = ""
    if home and text.lower().startswith(home.lower()):
        return "~" + text[len(home):]
    return text


def _coverage_text(cov: dict | None) -> str:
    cov = cov or {}
    feeds = cov.get("feeds") or []
    ids = cov.get("feed_ids") or []
    parts = []
    for idx, name in enumerate(feeds):
        fid = ids[idx] if idx < len(ids) else ""
        parts.append(f"{name} [{fid}]" if fid else str(name))
    text = ", ".join(parts) if parts else "none"
    if cov.get("error"):
        text += f" (error: {cov.get('error')})"
    return text


def snapshot(app=None, settings=None, extra: str = "") -> str:
    """Plain-text report for the clipboard. Contains no personal values."""
    settings = settings or (getattr(app, "settings", None) if app is not None else None)
    lines = [
        "Weather Alert Monitor diagnostics",
        f"App version: {config.VERSION} (built {config.BUILD_DATE})",
        f"Runtime: {'frozen exe' if config.is_frozen() else 'source'}, "
        f"Python {sys.version.split()[0]}, {platform.platform()}",
        f"Local time: {datetime.now(timezone.utc).isoformat(timespec='seconds')} (UTC)",
        f"Data folder: {_display_path(config.DATA_DIR)}",
    ]
    if settings is not None:
        try:
            places = settings.places
            countries = sorted({str(p.get("country_code") or "").upper() for p in places} - {""})
            lines.append(f"Places: {len(places)}" + (f" (countries: {', '.join(countries)})" if countries else ""))
            lines.append(
                f"Settings: language={settings.get('language', 'en')}, "
                f"refresh={settings.get('refresh_minutes', 5)} min, "
                f"notifications={'on' if settings.get('notifications', True) else 'off'}, "
                f"theme={settings.get('theme', 'graphite')}")
            offsets = settings.get("place_utc_offsets", {}) or {}
            lines.append(f"Cached place offsets: {len(offsets)}")
        except Exception as exc:
            lines.append(f"Settings: could not read ({exc})")
    if app is not None:
        try:
            lines.append(f"Status: {getattr(app, 'status', '?')}, busy={bool(getattr(app, 'busy', False))}, "
                         f"paused={bool(getattr(app, 'paused', False))}")
            error = getattr(app, "error_text", "") or ""
            if error:
                lines.append(f"Last error: {error[:200]}")
            lines.append(f"Active alerts: {len(getattr(app, 'alerts', []) or [])}")
            cov = getattr(app, "official_coverage", None)
            if cov:
                lines.append(f"Official feeds: {_coverage_text(cov)}")
            last = float(getattr(app, "last_check_at", 0) or 0)
            if last:
                lines.append(f"Last check: {datetime.fromtimestamp(last).isoformat(timespec='seconds')}")
            weather = getattr(app, "weather", None)
            lines.append(f"Weather data loaded: {'yes' if weather else 'no'}")
        except Exception as exc:
            lines.append(f"App state: could not read ({exc})")
    try:
        from . import store
        failed = [row for row in store.load_notification_log(100)
                  if str(row.get("reason") or "") in ("failed", "pending")]
        if failed:
            last = failed[0]
            lines.append(f"Last failed toast: {str(last.get('error') or '')[:160]}")
        rows = store.load_history()
        lines.append(f"Alert history rows: {len(rows)}")
    except Exception:
        pass
    if extra:
        lines.append("")
        lines.append(str(extra).strip())
    log_lines = recent(40)
    lines.append("")
    lines.append(f"Log file: {_display_path(log_path())}")
    lines.extend(log_lines if log_lines else ["(no log lines yet)"])
    return "\n".join(lines)


def copy_snapshot(root, app=None, extra: str = "", settings=None) -> bool:
    """Put the snapshot on the Tk clipboard. Returns True on success."""
    try:
        text = snapshot(app=app, settings=settings, extra=extra)
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update_idletasks()
        return True
    except Exception:
        return False
