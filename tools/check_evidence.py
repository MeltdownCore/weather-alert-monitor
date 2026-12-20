"""Offline checks for the storm evidence log. No network, no real user data."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from weather_monitor import config, evidence  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""))
    if not ok:
        failures.append(name)


place = {"name": "Test Town", "admin1": "Region", "country": "Country",
         "country_code": "TT", "lat": 52.52, "lon": 13.405}
key = "52.520,13.405"
key_ok = f"{float(place['lat']):.3f},{float(place['lon']):.3f}"
check("place key matches settings format", key_ok == key, key_ok)

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    with patch.object(config, "DATA_DIR", base), \
         patch.object(config, "DIARY_FILE", base / "weather_diary.json"):
        png = base / "photo.png"
        Image.new("RGB", (8, 8), (200, 30, 30)).save(png)
        bad = base / "photo.exe"
        bad.write_bytes(b"not an image")
        alert = {
            "title": "Flood Warning <script>alert(1)</script>",
            "severity": "severe", "category": "flood", "source": "Test Service",
            "onset": "2026-12-20T10:00", "ends": "2026-12-20T18:00",
            "description": "Water is rising.\nMove to high ground.",
            "instruction": "Avoid low roads.", "link": "https://example.test/alert",
        }
        today = __import__("datetime").datetime.now().date().isoformat()
        diary = {"entries": {f"{key}|{today}": {
            "date": today, "place": key, "tmax": 9.4, "tmin": 3.1,
            "rain": 22.5, "wind": 18.0, "gust": 41.0, "source": "station",
            "station": "Test Station"}}}
        (base / "weather_diary.json").write_text(
            __import__("json").dumps(diary), encoding="utf-8")
        entry = evidence.add_entry(alert, place, "Water at the door.\n<script>bad()</script>\n\nPhoto attached.",
                                   [str(png), str(bad), str(base / "missing.png")])
        check("entry id is short hex", len(entry["id"]) == 12 and all(c in "0123456789abcdef" for c in entry["id"]))
        check("entry saved to index", len(evidence.load_entries()) == 1
              and evidence.load_entries()[0]["id"] == entry["id"])
        check("one valid photo copied", entry["photos"] == [f"01_photo.png"], entry["photos"])
        check("invalid photos reported", len(entry.get("photo_errors") or []) == 2, entry.get("photo_errors"))
        photo_path = base / "evidence" / entry["id"] / "01_photo.png"
        check("photo file exists in evidence folder", photo_path.is_file())
        check("load_entries filters by place", len(evidence.load_entries(key)) == 1
              and len(evidence.load_entries("0.000,0.000")) == 0)
        out = base / "report.html"
        evidence.export_report(entry["id"], str(out))
        html_text = out.read_text(encoding="utf-8")
        check("report writes utf-8 HTML", out.exists() and '<meta charset="utf-8">' in html_text)
        check("report has alert title", "Flood Warning" in html_text)
        check("report embeds photo", "data:image/png;base64," in html_text)
        check("report escapes script tags", "<script>alert(1)</script>" not in html_text
              and "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
              and "<script>bad()</script>" not in html_text)
        check("report includes note and line break", "Water at the door." in html_text
              and "<br>" in html_text and "Photo attached." in html_text)
        check("report includes measured weather", "22.5 mm" in html_text
              and "Test Station" in html_text and "9.4 °C" in html_text)
        all_out = base / "all.html"
        evidence.export_all(place, str(all_out))
        all_text = all_out.read_text(encoding="utf-8")
        check("export_all includes entry", "Flood Warning" in all_text
              and "data:image/png;base64," in all_text)
        check("remove_entry returns true", evidence.remove_entry(entry["id"]) is True)
        check("remove_entry deletes index row and photo", evidence.load_entries() == []
              and not photo_path.exists())
        check("remove_entry missing returns false", evidence.remove_entry(entry["id"]) is False)
        try:
            evidence.export_report("missing", str(out))
            check("missing entry raises", False)
        except FileNotFoundError:
            check("missing entry raises", True)
        try:
            evidence.export_report(entry["id"], str(out))
        except FileNotFoundError:
            pass

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
