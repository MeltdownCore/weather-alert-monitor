"""Storm evidence log: notes, photos and portable HTML reports.

All data stays in the local app data folder. The evidence index is
``<DATA_DIR>/evidence.json`` and copied photos live under
``<DATA_DIR>/evidence/<entry_id>/``.
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import config

ALLOWED_PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_PHOTOS = 12


def _data_dir() -> Path:
    return Path(config.DATA_DIR)


def _index_path() -> Path:
    return _data_dir() / "evidence.json"


def _evidence_dir() -> Path:
    return _data_dir() / "evidence"


def _place_key(place: dict | None) -> str:
    try:
        return f"{float(place['lat']):.3f},{float(place['lon']):.3f}"
    except (KeyError, TypeError, ValueError):
        return ""


def _load() -> list[dict]:
    try:
        raw = json.loads(_index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [row for row in raw if isinstance(row, dict)]


def _save(entries: list[dict]) -> None:
    index = _index_path()
    index.parent.mkdir(parents=True, exist_ok=True)
    tmp = index.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, index)


def load_entries(place_key: str | None = None) -> list[dict]:
    """Return saved evidence entries, newest first."""
    rows = _load()
    if place_key:
        rows = [row for row in rows if row.get("place_key") == place_key]
    rows.sort(key=lambda row: float(row.get("created") or 0), reverse=True)
    return rows


def _alert_value(alert, key: str, default: str = "") -> str:
    if isinstance(alert, dict):
        value = alert.get(key, default)
    else:
        value = getattr(alert, key, default)
    if value is None:
        return ""
    return str(value)


def _safe_name(name: str, fallback: str = "photo") -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    return stem[:80] or fallback


def _copy_photos(entry_id: str, photo_paths: list[str] | None) -> tuple[list[str], list[str]]:
    copied: list[str] = []
    errors: list[str] = []
    if not photo_paths:
        return copied, errors
    folder = _evidence_dir() / entry_id
    folder.mkdir(parents=True, exist_ok=True)
    seen = 0
    for raw in photo_paths:
        if seen >= MAX_PHOTOS:
            errors.append(f"{os.path.basename(str(raw))}: more than {MAX_PHOTOS} photos")
            continue
        try:
            src = Path(raw).expanduser()
            if not src.is_file():
                errors.append(f"{os.path.basename(str(raw))}: file not found")
                continue
            if src.suffix.lower() not in ALLOWED_PHOTO_EXTS:
                errors.append(f"{src.name}: unsupported file type")
                continue
            if src.stat().st_size > MAX_PHOTO_BYTES:
                errors.append(f"{src.name}: larger than 15 MB")
                continue
            dest_name = f"{seen + 1:02d}_{_safe_name(src.name)}"
            dest = folder / dest_name
            if dest.resolve().parent != folder.resolve():
                errors.append(f"{src.name}: invalid name")
                continue
            shutil.copyfile(src, dest)
            copied.append(dest_name)
            seen += 1
        except OSError as exc:
            errors.append(f"{os.path.basename(str(raw))}: {exc}")
    return copied, errors


def add_entry(alert, place: dict, note: str, photo_paths: list[str] | None = None,
              title: str | None = None) -> dict:
    """Save an evidence entry, copy valid photos, and return the new entry."""
    place = place or {}
    entry_id = uuid.uuid4().hex[:12]
    photos, photo_errors = _copy_photos(entry_id, photo_paths)
    created = time.time()
    entry = {
        "id": entry_id,
        "created": created,
        "date": datetime.fromtimestamp(created).date().isoformat(),
        "place_key": _place_key(place),
        "place_name": str(place.get("name") or ""),
        "place_admin": str(place.get("admin1") or ""),
        "place_country": str(place.get("country") or ""),
        "title": str(title or _alert_value(alert, "title") or "Storm evidence"),
        "severity": _alert_value(alert, "severity"),
        "category": _alert_value(alert, "category"),
        "source": _alert_value(alert, "source"),
        "onset": _alert_value(alert, "onset"),
        "ends": _alert_value(alert, "ends"),
        "headline": _alert_value(alert, "headline"),
        "description": _alert_value(alert, "description"),
        "instruction": _alert_value(alert, "instruction"),
        "link": _alert_value(alert, "link"),
        "note": str(note or ""),
        "photos": photos,
        "photo_errors": photo_errors,
    }
    entries = _load()
    entries.insert(0, entry)
    _save(entries)
    return entry


def remove_entry(entry_id: str) -> bool:
    """Delete one entry and its copied photos. Return True when it existed."""
    entries = _load()
    kept = [row for row in entries if str(row.get("id") or "") != str(entry_id)]
    if len(kept) == len(entries):
        return False
    _save(kept)
    folder = _evidence_dir() / str(entry_id)
    try:
        if folder.exists() and folder.resolve().parent == _evidence_dir().resolve():
            shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass
    return True


def _diary_row(place_key: str, date: str) -> dict | None:
    if not place_key or not date:
        return None
    try:
        raw = json.loads(Path(config.DIARY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return None
    row = entries.get(f"{place_key}|{date}")
    if not isinstance(row, dict):
        return None
    keys = ("tmax", "tmin", "rain", "wind", "gust", "source", "station")
    return {key: row.get(key) for key in keys if key in row}


def _photo_data_uri(entry_id: str, filename: str) -> str | None:
    ext = Path(filename).suffix.lower()
    mimes = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
             ".gif": "image/gif", ".webp": "image/webp"}
    mime = mimes.get(ext)
    if not mime:
        return None
    folder = _evidence_dir() / str(entry_id)
    path = folder / Path(filename).name
    try:
        if path.resolve().parent != folder.resolve() or not path.is_file():
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_PHOTO_BYTES:
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _fmt_value(value) -> str:
    if value is None or value == "":
        return "&mdash;"
    if isinstance(value, float):
        return html.escape(f"{value:.1f}")
    return html.escape(str(value))


def _entry_html(entry: dict, include_photos: bool = True) -> str:
    esc = html.escape
    place_bits = [entry.get("place_name"), entry.get("place_admin"), entry.get("place_country")]
    place_text = ", ".join(str(bit) for bit in place_bits if bit)
    measured = _diary_row(str(entry.get("place_key") or ""), str(entry.get("date") or ""))
    parts = [f"<section class=\"entry\">",
             f"<h2>{esc(str(entry.get('title') or 'Storm evidence'))}</h2>",
             f"<p class=\"meta\"><strong>Date:</strong> {esc(str(entry.get('date') or ''))}"]
    if place_text:
        parts.append(f" &middot; <strong>Place:</strong> {esc(place_text)}")
    parts.append("</p>")
    meta = []
    for label, key in (("Severity", "severity"), ("Category", "category"),
                       ("Source", "source"), ("Onset", "onset"), ("Ends", "ends")):
        value = entry.get(key)
        if value:
            meta.append(f"<tr><th>{esc(label)}</th><td>{esc(str(value))}</td></tr>")
    if meta:
        parts.append("<table class=\"facts\">" + "".join(meta) + "</table>")
    if entry.get("headline"):
        parts.append(f"<p><strong>Headline:</strong> {esc(str(entry['headline']))}</p>")
    if entry.get("description"):
        parts.append("<h3>Alert text</h3>")
        parts.append(f"<p class=\"pre\">{esc(str(entry['description']))}</p>")
    if entry.get("instruction"):
        parts.append("<h3>What to do</h3>")
        parts.append(f"<p class=\"pre\">{esc(str(entry['instruction']))}</p>")
    if entry.get("link"):
        link = str(entry["link"])
        safe_link = esc(link)
        if link.lower().startswith(("http://", "https://")):
            parts.append(f"<p><strong>Source link:</strong> <a href=\"{safe_link}\">{safe_link}</a></p>")
        else:
            parts.append(f"<p><strong>Source link:</strong> {safe_link}</p>")
    if entry.get("note"):
        parts.append("<h3>My notes</h3>")
        safe_note = esc(str(entry["note"])).replace("\r\n", "\n").replace("\r", "\n")
        paras = "".join(f"<p class=\"pre\">{p_html}</p>"
                        for p_html in (esc(block).replace("\n", "<br>")
                                       for block in safe_note.split("\n\n")))
        parts.append(paras)
    if measured:
        labels = (("tmax", "High"), ("tmin", "Low"), ("rain", "Rain"),
                  ("wind", "Wind"), ("gust", "Gust"), ("source", "Source"),
                  ("station", "Station"))
        cells = []
        for key, label in labels:
            if measured.get(key) in (None, ""):
                continue
            value = measured.get(key)
            if key in ("tmax", "tmin") and isinstance(value, (int, float)):
                value = f"{value} °C"
            elif key == "rain" and isinstance(value, (int, float)):
                value = f"{value} mm"
            elif key in ("wind", "gust") and isinstance(value, (int, float)):
                value = f"{value} km/h"
            cells.append(f"<tr><th>{esc(label)}</th><td>{_fmt_value(value)}</td></tr>")
        if cells:
            parts.append("<h3>Measured weather</h3>")
            parts.append("<table class=\"facts\">" + "".join(cells) + "</table>")
    if include_photos and entry.get("photos"):
        images = []
        for filename in entry.get("photos") or []:
            uri = _photo_data_uri(str(entry.get("id") or ""), str(filename))
            if uri:
                images.append(f"<figure><img src=\"{uri}\" alt=\"{esc(str(filename))}\">"
                              f"<figcaption>{esc(str(filename))}</figcaption></figure>")
        if images:
            parts.append("<h3>Photos</h3><div class=\"photos\">" + "".join(images) + "</div>")
    errors = entry.get("photo_errors") or []
    if errors:
        parts.append("<p class=\"small\"><strong>Photo notes:</strong> "
                     + esc("; ".join(str(item) for item in errors)) + "</p>")
    parts.append("</section>")
    return "".join(parts)


def _page(title: str, body: str) -> str:
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{html.escape(title)}</title>\n"
            "<style>"
            "body{font-family:Segoe UI,Arial,sans-serif;background:#f4f6f9;color:#18202b;"
            "margin:0;padding:28px;line-height:1.5}"
            "main{max-width:900px;margin:0 auto;background:#fff;padding:28px 34px;"
            "border-radius:10px;box-shadow:0 2px 12px rgba(0,0,0,.08)}"
            "h1{font-size:26px;margin:0 0 4px}h2{font-size:21px;margin:22px 0 6px}"
            "h3{font-size:15px;margin:16px 0 4px;text-transform:uppercase;letter-spacing:.04em;"
            "color:#45556b}.meta{color:#45556b}.entry{border-top:1px solid #d8dee8;padding-top:12px;"
            "margin-top:18px}.entry:first-of-type{border-top:0}"
            "table.facts{border-collapse:collapse;margin:8px 0}"
            "table.facts th{text-align:left;color:#45556b;font-weight:600;padding:2px 16px 2px 0}"
            "table.facts td{padding:2px 0}.pre{white-space:normal}.small{font-size:12px;color:#66758a}"
            ".photos{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px}"
            ".photos figure{margin:0;max-width:420px}.photos img{max-width:100%;height:auto;"
            "border-radius:6px;border:1px solid #d8dee8}"
            "figcaption{font-size:11px;color:#66758a;word-break:break-all}"
            "</style>\n</head>\n<body><main>\n" + body + "\n</main></body>\n</html>\n")


def _write_report(title: str, body: str, out_path: str) -> str:
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_page(title, body), encoding="utf-8")
    return str(target)


def export_report(entry_id: str, out_path: str) -> str:
    """Write one entry as a self-contained HTML report. Return out_path."""
    entry = next((row for row in _load() if str(row.get("id") or "") == str(entry_id)), None)
    if entry is None:
        raise FileNotFoundError(f"Evidence entry not found: {entry_id}")
    title = f"Storm evidence - {entry.get('title') or 'report'}"
    header = ("<h1>Storm evidence report</h1>"
              f"<p class=\"meta\">Generated {html.escape(datetime.now().strftime('%Y-%m-%d %H:%M'))}"
              " &middot; Weather Alert Monitor</p>")
    return _write_report(title, header + _entry_html(entry, include_photos=True), out_path)


def export_all(place: dict | None, out_path: str) -> str:
    """Write every entry (or every entry for one place) as one HTML report."""
    key = _place_key(place) if place else ""
    rows = load_entries(key or None)
    where = ""
    if place:
        where = ", ".join(str(bit) for bit in (place.get("name"), place.get("admin1"),
                                               place.get("country")) if bit)
    title = "Storm evidence report" + (f" - {where}" if where else "")
    header = ("<h1>Storm evidence report</h1>"
              f"<p class=\"meta\">Generated {html.escape(datetime.now().strftime('%Y-%m-%d %H:%M'))}"
              + (f" &middot; {html.escape(where)}" if where else "")
              + " &middot; Weather Alert Monitor</p>")
    body = "".join(_entry_html(row, include_photos=True) for row in rows)
    if not rows:
        body += "<p>No evidence entries saved yet.</p>"
    return _write_report(title, header + body, out_path)
