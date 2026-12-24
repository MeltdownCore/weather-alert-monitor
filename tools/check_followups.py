"""Offline checks for the follow-up features. No network and no real toasts.

Covers: eight interface languages, MeteoAlarm and Australia BOM feeds, station
values in the diary, the diagnostics snapshot, the in-app trailer link, the
release workflow and the tray tick fix.

Run with: python tools/check_followups.py
"""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

# The Windows CI console uses cp1252; translated text needs UTF-8 output.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.gettempdir()) / "wam_followups"
if TMP.exists():
    shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir(parents=True)
# Keep checks away from the real app data folder.
os.environ["WAM_DATA_DIR"] = str(TMP / "appdata")
sys.path.insert(0, str(ROOT))

from weather_monitor import (alerts, api, config, diagnostics, diary, i18n, official,  # noqa: E402
                             stations)
from weather_monitor.store import Settings  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""),
          flush=True)
    if not ok:
        failures.append(name)


# ------------------------------------------------------------------ languages
codes = [code for code, _name in i18n.LANGUAGES]
check("eight interface languages", codes == ["en", "es", "de", "fr", "pt", "it", "nl", "pl"], codes)
check("config language codes match", tuple(config.LANGUAGE_CODES) == tuple(codes))
en = i18n._STRINGS["en"]
placeholders = lambda text: set(re.findall(r"\{[a-z_]+\}", text))
for code, _name in i18n.LANGUAGES:
    table = i18n._STRINGS.get(code, {})
    missing = sorted(set(en) - set(table))
    bad = [key for key in en if key in table and
           (not str(table[key]).strip() or table[key] == key
            or placeholders(en[key]) != placeholders(table[key]))]
    check(f"i18n {code} complete and has the right placeholders", not missing and not bad,
          (missing[:3], bad[:3]))
for code in ("pt", "it", "nl", "pl"):
    i18n.set_language(code)
    check(f"{code}: settings title is translated", i18n.t("settings.title") != "Settings",
          i18n.t("settings.title"))
    check(f"{code}: trailer text exists", bool(i18n.t("changelog.trailer"))
          and i18n.t("changelog.trailer") != "changelog.trailer")
i18n.set_language("en")
check("singular alert count", i18n.count_text(1) == "1 alert" and i18n.count_text(3) == "3 alerts",
      (i18n.count_text(1), i18n.count_text(3)))
for code in ("pt", "it", "nl", "pl"):
    i18n.set_language(code)
    one, many = i18n.count_text(1), i18n.count_text(3)
    check(f"{code}: singular alert count differs from plural", one.startswith("1 ") and one != many,
          (one, many))
i18n.set_language("en")
for key in ("settings.diagnostics", "settings.diagnostics_copied", "official.meteoalarm",
            "official.bom", "alerts.diary_source_note", "changelog.trailer",
            "alerts.record_hot", "alerts.open_source"):
    check(f"en text {key}", bool(i18n.t(key)) and i18n.t(key) != key)
check("record labels no longer say forecast", "forecast" not in i18n.t("alerts.record_hot").lower())
check("MeteoAlarm high temperature maps to heat",
      alerts.categorize("High-temperature warning") == "heat", alerts.categorize("High-temperature warning"))
check("MeteoAlarm low temperature maps to cold",
      alerts.categorize("Low-temperature warning") == "cold", alerts.categorize("Low-temperature warning"))
check("avalanche warning maps to snow", alerts.categorize("Avalanche warning") == "snow",
      alerts.categorize("Avalanche warning"))

# ------------------------------------------------------------------ MeteoAlarm
ATOM_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">
  <entry>
    <cap:geocode><valueName>EMMA_ID</valueName><value>IT019</value></cap:geocode>
    <link title="Sardegna" href="https://meteoalarm.org?geocode=EMMA_ID:IT019" hreflang="en"/>
    <cap:areaDesc>Sardegna</cap:areaDesc>
    <cap:event>Yellow Thunderstorm Warning</cap:event>
    <cap:onset>2026-12-20T09:00:00+00:00</cap:onset>
    <cap:expires>2999-01-01T00:00:00+00:00</cap:expires>
    <cap:severity>Moderate</cap:severity>
    <cap:status>Actual</cap:status>
    <cap:message_type>Update</cap:message_type>
    <cap:identifier>IT-1</cap:identifier>
    <title>Yellow Thunderstorm Warning issued for Italy - Sardegna</title>
  </entry>
  <entry>
    <cap:geocode><valueName>EMMA_ID</valueName><value>IT020</value></cap:geocode>
    <link title="Lazio" href="https://meteoalarm.org?geocode=EMMA_ID:IT020"/>
    <cap:areaDesc>Lazio</cap:areaDesc>
    <cap:event>Orange Rain Warning</cap:event>
    <cap:expires>2999-01-01T00:00:00+00:00</cap:expires>
    <cap:severity>Severe</cap:severity>
    <cap:status>Actual</cap:status>
    <cap:identifier>IT-2</cap:identifier>
  </entry>
  <entry>
    <cap:geocode><valueName>EMMA_ID</valueName><value>IT019</value></cap:geocode>
    <cap:areaDesc>Sardegna</cap:areaDesc>
    <cap:event>Old Wind Warning</cap:event>
    <cap:expires>2020-01-01T00:00:00+00:00</cap:expires>
    <cap:severity>Severe</cap:severity>
    <cap:status>Actual</cap:status>
    <cap:identifier>IT-OLD</cap:identifier>
  </entry>
  <entry>
    <cap:geocode><valueName>EMMA_ID</valueName><value>IT019</value></cap:geocode>
    <cap:areaDesc>Sardegna</cap:areaDesc>
    <cap:event>Cancelled Fog Warning</cap:event>
    <cap:expires>2999-01-01T00:00:00+00:00</cap:expires>
    <cap:severity>Minor</cap:severity>
    <cap:status>Actual</cap:status>
    <cap:message_type>Cancel</cap:message_type>
    <cap:identifier>IT-CANCEL</cap:identifier>
  </entry>
</feed>
"""
italy = {"name": "Cagliari", "admin1": "Sardegna", "country_code": "IT", "lat": 39.22, "lon": 9.12}

official._METEOALARM_CACHE.clear()
with patch.object(official, "_meteoalarm_regions_at", lambda place: [{"code": "IT019", "name": "Sardegna"}]), \
     patch.object(official, "_meteoalarm_aliases", lambda: {}), \
     patch.object(official.api, "get_text", lambda url, **kw: ATOM_FEED):
    rows = official.fetch_meteoalarm(italy)
check("MeteoAlarm keeps the matching active warning only", len(rows) == 1 and rows[0]["feed"] == "meteoalarm",
      [r.get("id") for r in rows])
if rows:
    row = rows[0]
    check("MeteoAlarm warning fields", row["event"] == "Yellow Thunderstorm Warning"
          and row["severity"] == "Moderate" and row["area"] == "Sardegna"
          and row["link"].startswith("https://meteoalarm.org"), row)
    built = alerts.build_alerts(None, italy, regional=rows)
    check("MeteoAlarm alert is official", len(built) == 1 and not built[0].derived
          and built[0].source == "MeteoAlarm (Europe)"
          and built[0].category == "thunderstorm" and built[0].severity == "moderate",
          [(a.title, a.category, a.severity) for a in built])

# France publishes NUTS3 codes; the alias table maps them to the EMMA_ID region.
france = {"name": "Paris", "admin1": "Île-de-France", "country_code": "FR", "lat": 48.86, "lon": 2.35}
alias_entry = [{"id": "FR-1", "event": "Orange Rain Warning", "area": "Ile-de-France",
                "codes": ["FR103"], "severity": "Severe", "headline": "Rain", "onset": "",
                "expires": "2999-01-01T00:00:00+00:00", "link": "https://meteoalarm.org"}]
with patch.object(official, "_meteoalarm_regions_at", lambda place: [{"code": "FR064", "name": "Yvelines"}]), \
     patch.object(official, "_meteoalarm_aliases", lambda: {"FR103": "FR064"}), \
     patch.object(official, "_meteoalarm_entries", lambda cc: alias_entry):
    rows_fr = official.fetch_meteoalarm(france)
check("MeteoAlarm alias code matches the region", len(rows_fr) == 1 and rows_fr[0]["event"].startswith("Orange"),
      rows_fr)
# Paris is inside two overlapping polygons; only the second code (FR101) is in the feed.
paris_entry = [dict(alias_entry[0], id="FR-2", codes=["FR101"], area="Paris")]
with patch.object(official, "_meteoalarm_regions_at",
                  lambda place: [{"code": "FR067", "name": "Paris et Petite Ceinture"},
                                 {"code": "FR101", "name": "Paris"}]), \
     patch.object(official, "_meteoalarm_aliases", lambda: {"FR101": "FR101"}), \
     patch.object(official, "_meteoalarm_entries", lambda cc: paris_entry):
    rows_paris = official.fetch_meteoalarm(france)
check("MeteoAlarm matches a nested region code", len(rows_paris) == 1 and rows_paris[0]["area"] == "Paris", rows_paris)

square = {"type": "Polygon", "coordinates": [[[9.0, 39.0], [9.5, 39.0], [9.5, 39.5], [9.0, 39.5], [9.0, 39.0]]]}
with patch.object(official, "_meteoalarm_regions",
                  lambda cc: [{"code": "IT019", "name": "Sardegna", "geometry": square}]):
    check("MeteoAlarm region lookup finds the polygon",
          official._meteoalarm_region(italy) == ("IT019", "Sardegna"))
    check("MeteoAlarm region lookup rejects a far place",
          official._meteoalarm_region({"country_code": "IT", "lat": 45.0, "lon": 12.0}) == ("", ""))

cov_it = official.coverage({"country_code": "IT"})
cov_fr = official.coverage({"country_code": "FR"})
cov_de = official.coverage({"country_code": "DE"})
cov_au = official.coverage({"country_code": "AU"})
cov_us = official.coverage({"country_code": "US"})
check("coverage: Italy uses MeteoAlarm", "meteoalarm" in cov_it["feed_ids"], cov_it)
check("coverage: France uses MeteoAlarm", "meteoalarm" in cov_fr["feed_ids"], cov_fr)
check("coverage: Germany uses DWD only", cov_de["feed_ids"] == ["dwd"], cov_de)
check("coverage: Australia uses BOM", "bom" in cov_au["feed_ids"], cov_au)
check("coverage: US uses NWS and SPC", cov_us["feed_ids"] == ["nws", "spc"], cov_us)
with patch.object(official, "_METEOALARM_CACHE", {"IT": {"time": 1.0, "entries": [], "error": "unreachable"}}):
    check("coverage reports a MeteoAlarm error", "MeteoAlarm" in official.coverage({"country_code": "IT"})["error"])
official._METEOALARM_REGION_ERRORS["IT"] = "unreachable"
try:
    check("coverage reports a MeteoAlarm region error",
          "MeteoAlarm" in official.coverage({"country_code": "IT"})["error"])
finally:
    official._METEOALARM_REGION_ERRORS.pop("IT", None)

# ------------------------------------------------------------------ Australia BOM
BOM_RSS = """<?xml version="1.0" encoding="utf-8" ?>
<rss version="2.0"><channel><title>Warnings</title>
<item><title>19/14:46 EDT Heatwave Warning (NSW)</title>
<link>http://example.test/heat</link><pubDate>Sat, 19 Dec 2026 03:46:25 GMT</pubDate>
<guid>http://example.test/heat</guid></item>
<item><title>19/10:00 EST Severe Thunderstorm Warning (NSW)</title>
<link>http://example.test/storm</link><pubDate>Sat, 19 Dec 2026 00:00:00 GMT</pubDate>
<guid>http://example.test/storm</guid></item>
<item><title>19/09:00 EST Flood Watch (NSW)</title>
<link>http://example.test/flood</link><pubDate>Fri, 18 Dec 2026 22:00:00 GMT</pubDate>
<guid>http://example.test/flood</guid></item>
</channel></rss>
"""
sydney = {"name": "Sydney", "admin1": "New South Wales", "country_code": "AU", "lat": -33.87, "lon": 151.21}
official._BOM_CACHE.pop("NSW", None)
bom_kwargs = {}


def fake_bom_text(url, **kwargs):
    bom_kwargs.update(kwargs)
    return BOM_RSS


with patch.object(official.api, "get_text", fake_bom_text):
    bom_rows = official.fetch_bom(sydney)
check("BOM request uses a browser-compatible agent",
      str((bom_kwargs.get("headers") or {}).get("User-Agent", "")).startswith("Mozilla/5.0 WeatherAlertMonitor/"),
      bom_kwargs.get("headers"))
check("BOM returns the state warnings", len(bom_rows) == 3 and all(r["feed"] == "bom" for r in bom_rows),
      [r.get("event") for r in bom_rows])
if len(bom_rows) >= 3:
    by_event = {r["event"]: r for r in bom_rows}
    check("BOM title prefix and state suffix are removed", "Heatwave Warning" in by_event, list(by_event))
    check("BOM severity: heatwave is severe", by_event.get("Heatwave Warning", {}).get("severity") == "severe")
    check("BOM severity: severe thunderstorm is severe",
          by_event.get("Severe Thunderstorm Warning", {}).get("severity") == "severe")
    check("BOM severity: flood watch is moderate",
          by_event.get("Flood Watch", {}).get("severity") == "moderate")
    bom_alerts = alerts.build_alerts(None, sydney, regional=bom_rows)
    check("BOM alerts are official and categorised",
          len(bom_alerts) == 3 and all(not a.derived and a.source == "Bureau of Meteorology (Australia)"
                                      for a in bom_alerts)
          and {a.category for a in bom_alerts} >= {"heat", "thunderstorm", "flood"},
          [(a.title, a.category, a.severity) for a in bom_alerts])
check("BOM state: Sydney", official._bom_state(sydney) == "NSW")
check("BOM state: Canberra uses the NSW feed",
      official._bom_state({"country_code": "AU", "lat": -35.28, "lon": 149.13}) == "NSW")
check("BOM state: Melbourne is VIC",
      official._bom_state({"country_code": "AU", "lat": -37.81, "lon": 144.96}) == "VIC")
check("BOM state: Brisbane is QLD",
      official._bom_state({"country_code": "AU", "lat": -27.47, "lon": 153.03}) == "QLD")
check("BOM state: Perth is WA",
      official._bom_state({"country_code": "AU", "lat": -31.95, "lon": 115.86}) == "WA")
check("BOM state: Adelaide is SA",
      official._bom_state({"country_code": "AU", "lat": -34.93, "lon": 138.60}) == "SA")
check("BOM state: Darwin is NT",
      official._bom_state({"country_code": "AU", "lat": -12.46, "lon": 130.84}) == "NT")
check("BOM state: Hobart is TAS",
      official._bom_state({"country_code": "AU", "lat": -42.88, "lon": 147.33}) == "TAS")
check("BOM state: Victoria by admin1",
      official._bom_state({"country_code": "AU", "admin1": "Victoria"}) == "VIC")
with patch.object(official, "_BOM_CACHE", {"NSW": {"time": 1.0, "entries": [], "error": "unreachable"}}):
    check("coverage reports a BOM error",
          "Bureau of Meteorology" in official.coverage(sydney)["error"])

# ------------------------------------------------------------------ station data
DAILY_CSV = ("year,month,day,temp,temp_source,tmin,tmin_source,tmax,tmax_source,rhum,rhum_source,"
             "prcp,prcp_source,snwd,snwd_source,wspd,wspd_source,wpgt,wpgt_source\n"
             "2026,12,18,5.0,dwd_daily,2.1,dwd_daily,7.4,dwd_daily,80,dwd_daily,1.2,dwd_daily,"
             "0,dwd_daily,12.0,dwd_daily,30.5,dwd_daily\n")
cache_dir = TMP / "cache"
cache_dir.mkdir(parents=True, exist_ok=True)
station_rows = [{"id": "ST1", "name": "Test Station", "country": "DE", "lat": 52.5, "lon": 13.4,
                 "start": "2000-01-01", "end": "2011-07-31"},
                {"id": "ST2", "name": "Newer Station", "country": "DE", "lat": 54.3, "lon": 13.4,
                 "start": "2000-01-01", "end": "2026-12-31"},
                {"id": "ST3", "name": "Far Station", "country": "DE", "lat": 60.0, "lon": 30.0,
                 "start": "2000-01-01", "end": "2026-12-31"}]
downloads = []


def fake_bytes(url, **kwargs):
    downloads.append(url)
    return gzip.compress(DAILY_CSV.encode("utf-8"))


with patch.object(config, "CACHE_DIR", cache_dir), \
     patch.object(stations, "load_stations", lambda force=False: station_rows), \
     patch.object(stations.api, "get_bytes", fake_bytes):
    obs_status = {}
    observed = stations.fetch_observed_day(52.52, 13.405, "2026-12-18", status=obs_status)
    check("station day returns measured values", bool(observed) and observed["tmin"] == 2.1
          and observed["tmax"] == 7.4 and observed["rain"] == 1.2 and observed["wind"] == 12.0
          and observed["gust"] == 30.5 and observed["station"] == "Test Station", observed)
    check("station pick is the nearest station even with an old inventory end date",
          "ST1" in (observed or {}).get("station_id", ""), observed)
    check("station status marks a good read", obs_status.get("ok") is True, obs_status)
    before = len(downloads)
    again = stations.fetch_observed_day(52.52, 13.405, "2026-12-18")
    check("station file is cached for the day", bool(again) and len(downloads) == before, downloads)
    miss_status = {}
    missing = stations.fetch_observed_day(52.52, 13.405, "2026-12-17", status=miss_status)
    check("station day without a row returns None", missing is None and miss_status.get("ok") is True,
          (missing, miss_status))
    fail_dir = TMP / "cache_fail"
    fail_dir.mkdir(exist_ok=True)
    fail_status = {"ok": True}
    with patch.object(config, "CACHE_DIR", fail_dir), \
         patch.object(stations.api, "get_bytes", side_effect=api.NetworkError("down")):
        failed = stations.fetch_observed_day(52.52, 13.405, "2026-12-18", status=fail_status)
    check("station status marks a network failure", failed is None and fail_status.get("ok") is False,
          (failed, fail_status))

with patch.object(config, "DIARY_FILE", TMP / "diary.json"):
    place = {"name": "Berlin", "lat": 52.52, "lon": 13.405}
    weather = {"daily": {"time": ["2026-12-17"], "tmin": [3.0], "tmax": [8.0],
                         "precip_sum": [0.4], "code": [3]},
               "hourly": {"wind": [10.0, 15.0], "gust": [25.0, 35.0]}}
    check("diary records the forecast day", diary.record_day(weather, place, []))
    first = diary.entries(place, 3)[0]
    check("diary starts as forecast", first.get("source") == "forecast" and first.get("tmax") == 8.0, first)
    changed = diary.apply_observed(place, [{"date": "2026-12-17", "tmin": 2.1, "tmax": 7.4,
                                            "rain": 1.2, "wind": 12.0, "gust": 30.5,
                                            "station": "Test Station"}])
    row = diary.entries(place, 3)[0]
    check("diary replaces the day with station values", changed == 1 and row.get("source") == "station"
          and row.get("tmin") == 2.1 and row.get("tmax") == 7.4 and row.get("rain") == 1.2
          and row.get("gust") == 30.5 and row.get("station") == "Test Station", row)
    check("diary ignores a day without a line",
          diary.apply_observed(place, [{"date": "2026-12-16", "tmin": 1.0, "tmax": 2.0,
                                        "rain": 0.0, "wind": 1.0, "gust": 2.0}]) == 0)
    weather2 = {"daily": {"time": ["2026-12-16"], "tmin": [0.0], "tmax": [6.0],
                          "precip_sum": [0.0], "code": [1]},
                "hourly": {"wind": [8.0], "gust": [20.0]}}
    place2 = {"name": "Bonn", "lat": 50.73, "lon": 7.10}
    diary.record_day(weather2, place2, [])
    diary.apply_observed(place2, [{"date": "2026-12-16", "tmin": None, "tmax": 5.0,
                                   "rain": None, "wind": 3.0, "gust": 9.0,
                                   "station": "Bonn Station"}])
    row2 = diary.entries(place2, 3)[0]
    check("station day stores missing values as empty", row2.get("tmin") is None
          and row2.get("tmax") == 5.0 and row2.get("rain") is None
          and row2.get("source") == "station", row2)
    diary.record_day(weather, place, [])
    row = diary.entries(place, 3)[0]
    check("a new forecast keeps the finished station day", row.get("source") == "station"
          and row.get("tmax") == 7.4, row)
    rec = diary.records(place)
    check("diary records use the station values", rec.get("hottest", {}).get("value") == 7.4
          and rec.get("wettest", {}).get("value") == 1.2, rec)
    csv_path = TMP / "diary.csv"
    diary.export_csv(csv_path, place)
    text = csv_path.read_text(encoding="utf-8-sig")
    header, body = text.splitlines()[0], text.splitlines()[1]
    check("diary CSV has source and station columns", "source" in header and "station" in header, header)
    check("diary CSV marks the station row", ",station,Test Station" in body, body)

# ------------------------------------------------------------------ diagnostics
log_dir = TMP / "logs"
data_dir = TMP / "data"
data_dir.mkdir(parents=True, exist_ok=True)
with patch.object(config, "LOG_DIR", log_dir), patch.object(config, "DATA_DIR", data_dir):
    diagnostics.clear()
    diagnostics.log("unit_event", count=2, note="hello")
    diagnostics.log("second_event")
    lines = diagnostics.recent(10)
    check("diagnostics log writes JSON lines", len(lines) == 2
          and json.loads(lines[0]).get("event") == "unit_event"
          and json.loads(lines[0]).get("count") == 2, lines[:2])
    check("diagnostics log skips empty fields", "count" not in json.loads(lines[1])
          and json.loads(lines[0]).get("note") == "hello", lines[1])
    settings = Settings(TMP / "diag_settings.json")
    settings.set_place({"name": "Secret Town", "admin1": "Hidden", "country": "Germany",
                        "country_code": "DE", "lat": 12.345, "lon": 67.89})
    settings.set("language", "pl")
    text = diagnostics.snapshot(settings=settings)
    check("diagnostics snapshot has version and runtime", config.VERSION in text
          and "Runtime:" in text and "Data folder:" in text)
    check("diagnostics snapshot counts places and countries", "Places: 1" in text
          and "countries: DE" in text, [l for l in text.splitlines() if l.startswith("Places")])
    check("diagnostics snapshot hides names and coordinates", "Secret Town" not in text
          and "12.345" not in text and "Hidden" not in text)
    check("diagnostics snapshot includes recent log", "unit_event" in text and "second_event" in text)
    check("diagnostics snapshot includes settings summary", "language=pl" in text)

    class FakeClip:
        def __init__(self, fail=False):
            self.text = ""
            self.fail = fail
        def clipboard_clear(self):
            self.text = ""
        def clipboard_append(self, value):
            if self.fail:
                raise RuntimeError("no clipboard")
            self.text = value
        def update_idletasks(self):
            pass

    clip = FakeClip()
    check("diagnostics copy puts the snapshot on the clipboard",
          diagnostics.copy_snapshot(clip, settings=settings) and "Weather Alert Monitor diagnostics" in clip.text)
    check("diagnostics copy reports a clipboard error", diagnostics.copy_snapshot(FakeClip(fail=True), settings=settings) is False)

# ------------------------------------------------------------------ UI: trailer, diagnostics button, languages, tick
try:
    import tkinter as tk  # noqa: F401
    from weather_monitor.app import WeatherApp
    from weather_monitor.ui.close_dialog import CloseDialog  # noqa: F401
except Exception as exc:  # pragma: no cover - only when Tk is missing
    check("Tk is available", False, repr(exc))
else:
    ui_dir = TMP / "ui"
    ui_dir.mkdir(exist_ok=True)
    settings_path = ui_dir / "settings.json"
    settings_path.write_text(json.dumps({
        "setup_complete": True, "last_seen_version": config.VERSION,
        "place": {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
                  "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "Europe/Berlin"},
        "updates": {"check": False},
    }), encoding="utf-8")

    class FakeTray:
        def __init__(self, *args, **kwargs):
            import queue
            self.commands = queue.Queue()
            self.tooltip = ""
            self.started = False
            self.hwnd = 1
        def start(self):
            self.started = True
        def set_tooltip(self, text):
            self.tooltip = text
        def stop(self):
            pass

    app = None
    try:
        with patch.object(config, "LOG_DIR", log_dir), patch.object(config, "DATA_DIR", data_dir), \
             patch("weather_monitor.app.tray.TrayIcon", FakeTray):
            app = WeatherApp(settings_path=settings_path, demo=True)
            app.paused = True
            for _ in range(10):
                app.update_idletasks()
                app.update()
            app.go_to("changelog")
            app.update_idletasks()
            page = app.pages.get("changelog")
            check("What's new page has a trailer link", page is not None
                  and hasattr(page, "trailer_link")
                  and i18n.t("changelog.trailer") in str(page.trailer_link.cget("text")),)
            app.go_to("settings")
            app.update_idletasks()
            sp = app.pages.get("settings")
            check("Settings has the Copy diagnostics button", sp is not None
                  and hasattr(sp, "diagnostics_btn")
                  and sp.diagnostics_btn.text == i18n.t("settings.diagnostics"),
                  getattr(getattr(sp, "diagnostics_btn", None), "text", ""))
            check("Settings language menu lists eight languages",
                  len(getattr(sp, "language_names", {})) == 8 and "Polski" in sp.language_names
                  and "Nederlands" in sp.language_names)
            place_key = app.settings.place_key(app.settings.place)
            app._on_observed({"ok": False, "key": place_key, "today": "2026-12-19", "changed": 0})
            done = app.settings.get("diary_observed", {}) or {}
            check("failed station lookup is not marked done", place_key not in done, done)
            app._on_observed({"ok": True, "key": place_key, "today": "2026-12-19", "changed": 0})
            done = app.settings.get("diary_observed", {}) or {}
            check("station lookup saves the day on the UI thread",
                  (done.get(place_key) or {}).get("day") == "2026-12-19", done)
            # The next tick is scheduled before the tick work runs.
            seen = {}
            original_poll = app._poll_tray

            def spy_poll():
                seen["job"] = app._tick_job
                return original_poll()

            app._poll_tray = spy_poll
            app._tick()
            app._poll_tray = original_poll
            check("tray tick keeps a scheduled job during the tick", seen.get("job") is not None, seen)
            if app._tick_job:
                try:
                    app.after_cancel(app._tick_job)
                except Exception:
                    pass
            app.paused = False
    except Exception as exc:
        failures.append(f"UI check: {exc}")
        print("FAIL UI check:", repr(exc))
    finally:
        if app is not None:
            try:
                app._closing = True
                app.on_close()
            except Exception:
                pass

# ------------------------------------------------------------------ workflow and build files
sys.path.insert(0, str(ROOT / "tools"))
import write_release_notes  # noqa: E402

release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
check("release workflow builds on version tags", "tags:" in release and "\"v*\"" in release)
check("release workflow publishes exe and checksums",
      "WeatherAlertMonitor.exe" in release and "SHA256SUMS.txt" in release
      and "gh release create" in release and "contents: write" in release)
notes_source = (ROOT / "tools" / "write_release_notes.py").read_text(encoding="utf-8")
check("release workflow adds the trailer and checks the tag",
      write_release_notes.TRAILER_URL in notes_source and "CHANGELOG.md" in notes_source
      and "VERSION" in release and "tools/write_release_notes.py" in release)
check("release workflow runs the follow-up checks", "tools/check_followups.py" in release)
check("release workflow checks the built exe version and checksum",
      "VersionInfo.FileVersion" in release and "Get-FileHash" in release
      and "Compress-Archive" in release)
check("release workflow checks the update helper on the built exe",
      "tools/check_update_install.py" in release)
check("release workflow attaches the license and screenshots",
      "LICENCE.txt" in release and "screenshots.zip" in release)
check("release workflow runs the admin start, regression and dev copy checks",
      all(name in release for name in ("tools/check_133_admin_start.py",
                                       "tools/check_125_fixes.py",
                                       "tools/check_dev_copy.py")))
check("release workflow builds notes with the notes script",
      "tools/write_release_notes.py" in release and "--notes-file release-notes.md" in release)
check("release workflow uses the plain version in the release title",
      '--title "Weather Alert Monitor ${tag}"' in release)
workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
check("checks workflow runs the follow-up checks", "check_followups.py" in workflow)

changelog_text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
check("changelog has the release section", f"## {config.VERSION} - " in changelog_text)
check("package version matches config",
      f'__version__ = "{config.VERSION}"' in
      (ROOT / "weather_monitor" / "__init__.py").read_text(encoding="utf-8"))
version_parts = tuple(int(part) for part in config.VERSION.split(".")) + (0,)
version_info = (ROOT / "build" / "version_info.txt").read_text(encoding="utf-8")
check("build version info matches config",
      f"filevers={version_parts}" in version_info
      and f"prodvers={version_parts}" in version_info
      and f"'{config.VERSION}.0'" in version_info, version_parts)
notes = write_release_notes.build_notes(config.VERSION, changelog_text, 1234567, "a" * 64)
check("release notes have the trailer, hash and assets",
      write_release_notes.TRAILER_URL in notes and "a" * 64 in notes
      and "1,234,567 bytes" in notes and "`LICENCE.txt`" in notes
      and f"`WeatherAlertMonitor-{config.VERSION}-screenshots.zip`" in notes)
check("release notes put the heading after a blank line",
      f"></p>\n\n## What is new in {config.VERSION}\n" in notes)
check("release notes use top-level install and license headings",
      "\n## Install\n" in notes and "\n## License\n" in notes
      and "### Install" not in notes and "### License" not in notes)
check("release notes do not include older versions", "## 1.3.3" not in notes
      and "See CHANGELOG.md for the changes" not in notes)
for spec_name in ("WeatherAlertMonitor.spec", "WeatherAlertMonitorDev.spec"):
    spec_text = (ROOT / spec_name).read_text(encoding="utf-8")
    check(f"{spec_name} keeps XML and gzip support",
          '"xml"' not in spec_text and '"gzip"' not in spec_text
          and '"_elementtree"' not in spec_text and '"pyexpat"' not in spec_text)
preview = ROOT / "docs" / "social-preview.png"
check("social preview image exists", preview.exists() and preview.stat().st_size > 10000)
check("trailer URL is the published video", config.TRAILER_URL == "https://youtu.be/ok2LnOS86Jk")
changelog_view = (ROOT / "weather_monitor" / "ui" / "changelog_view.py").read_text(encoding="utf-8")
check("What's new page opens the trailer URL", "config.TRAILER_URL" in changelog_view
      and "webbrowser.open" in changelog_view)

# ------------------------------------------------------------------ 1.5.2 fixes
for spec_name in ("WeatherAlertMonitor.spec", "WeatherAlertMonitorDev.spec"):
    spec_text = (ROOT / spec_name).read_text(encoding="utf-8")
    check(f"{spec_name} turns UPX compression off",
          "upx=False" in spec_text and "upx=True" not in spec_text)
for script_name in ("build.ps1", "build_dev.ps1"):
    script_text = (ROOT / script_name).read_text(encoding="utf-8")
    check(f"{script_name} does not pass UPX to PyInstaller",
          "--upx-dir" not in script_text and "upx.exe" not in script_text
          and "upx=True" not in script_text)
toast_source = (ROOT / "weather_monitor" / "toasts.py").read_text(encoding="utf-8")
check("toast PowerShell uses plain command text",
      "EncodedCommand" not in toast_source and "import base64" not in toast_source
      and "-ExecutionPolicy" not in toast_source and "-WindowStyle" not in toast_source)

from weather_monitor.ui import scene as scene_mod  # noqa: E402


class FakeSceneCanvas:
    def __init__(self):
        self.items = []

    def delete(self, tags):
        self.items = [item for item in self.items if tags not in item[1]]

    def _add(self, args, kwargs):
        self.items.append(((args, kwargs.get("fill")), kwargs.get("tags")))

    def create_oval(self, *args, **kwargs):
        self._add(args, kwargs)

    def create_line(self, *args, **kwargs):
        self._add(args, kwargs)

    def create_rectangle(self, *args, **kwargs):
        self._add(args, kwargs)

    def create_polygon(self, *args, **kwargs):
        self._add(args, kwargs)


def scene_items(kind, is_day, frames=1):
    canvas = FakeSceneCanvas()
    state = scene_mod.SceneState()
    for _ in range(frames):
        scene_mod.draw_scene(canvas, 0, 0, 290, 216, kind, is_day, state, 0.04,
                             tags="scene")
    return canvas.items


scene_scale = min(1.15, 216 / 150.0)
scene_left = 290 * 0.5 - 54 * scene_scale
scene_right = 290 * 0.5 + 54 * scene_scale
scene_base = 216 * 0.54 + 22 * scene_scale
for kind, drop_fill, cloud_fills, label, day in (
        ("rain", "#6FB6F2", {"#8FA2C4", "#71839F"}, "rain", False),
        ("snow", "#EAF2FF", {"#D7E1F2", "#AFC0DA"}, "snow", True)):
    def drop_points(items, kind=kind, fill=drop_fill):
        points = []
        for (args, item_fill), _tags in items:
            if item_fill != fill:
                continue
            if kind == "snow":
                r = (args[2] - args[0]) / 2
                points.append(((args[0] + args[2]) / 2, args[1] + r))
            else:
                points.append((args[0], args[1]))
        return points

    items = scene_items(kind, day)
    drop_indexes = [i for i, ((_args, fill), _tags) in enumerate(items) if fill == drop_fill]
    cloud_indexes = [i for i, ((_args, fill), _tags) in enumerate(items) if fill in cloud_fills]
    points = drop_points(items)
    check(f"{label} is drawn behind the cloud",
          bool(drop_indexes) and bool(cloud_indexes)
          and max(drop_indexes) < min(cloud_indexes))
    check(f"{label} starts under the cloud base",
          bool(points) and all(y >= scene_base - 0.01 for _x, y in points),
          (min(y for _x, y in points), scene_base) if points else None)
    check(f"{label} stays within the cloud width",
          bool(points) and all(scene_left <= x <= scene_right for x, _y in points))
    points = drop_points(scene_items(kind, day, frames=40), kind, drop_fill)
    check(f"{label} stays under the cloud after many frames",
          bool(points) and all(y >= scene_base - 0.01 for _x, y in points)
          and all(scene_left <= x <= scene_right for x, _y in points),
          (min(y for _x, y in points), scene_base) if points else None)

# ------------------------------------------------------------------ 1.5.3 fixes
from weather_monitor import theme as theme_mod  # noqa: E402
from weather_monitor.ui.scene import draw_weather_icon  # noqa: E402

check("thunderstorm codes 95, 96 and 99 map to storm and hail",
      theme_mod.condition_kind(95) == "storm" and theme_mod.condition_kind(96) == "hail"
      and theme_mod.condition_kind(99) == "hail" and theme_mod.condition_kind(80) == "showers",
      [theme_mod.condition_kind(c) for c in (95, 96, 99, 80)])


def bolt_points(items):
    """Bolt polygon index and points (the scene passes one point tuple)."""
    for index, ((args, _fill), _tags) in enumerate(items):
        if len(args) == 1 and isinstance(args[0], (tuple, list)):
            coords = args[0]
            return index, list(zip(coords[0::2], coords[1::2]))
    return None, []


for kind, bolt_label in (("storm", "storm lightning"), ("hail", "hail lightning")):
    canvas = FakeSceneCanvas()
    state = scene_mod.SceneState()
    state.flash = 1.0
    scene_mod.draw_scene(canvas, 0, 0, 290, 216, kind, False, state, 0.04, tags="scene")
    items = canvas.items
    bolt_index, points = bolt_points(items)
    cloud_indexes = [i for i, ((_args, fill), _tags) in enumerate(items)
                     if fill in {"#8FA2C4", "#71839F"}]
    check(f"{bolt_label} is drawn behind the cloud",
          bolt_index is not None and bool(cloud_indexes) and bolt_index < min(cloud_indexes))
    check(f"{bolt_label} starts behind the cloud and ends below it",
          bool(points) and min(y for _x, y in points) < scene_base
          and max(y for _x, y in points) > scene_base + 10,
          (min(y for _x, y in points), max(y for _x, y in points), scene_base) if points else None)
    check(f"{bolt_label} stays within the cloud width and the picture",
          bool(points) and all(scene_left <= x <= scene_right for x, _y in points)
          and 0 <= min(y for _x, y in points) and max(y for _x, y in points) <= 216,
          (min(x for x, _y in points), max(x for x, _y in points)) if points else None)
    # The main cloud rectangle always covers this core at every drift and bob
    # phase, so the bolt cannot show through the gap between the two clouds.
    scene_cx, scene_cy = 290 * 0.5, 216 * 0.54
    check(f"{bolt_label} top stays in the cloud core covered at every drift phase",
          bool(points) and all(scene_cx - 38 * scene_scale <= x <= scene_cx + 6 * scene_scale
                               for x, _y in points)
          and scene_cy + 2.6 * scene_scale <= min(y for _x, y in points)
          <= scene_cy + 13.4 * scene_scale,
          (min(x for x, _y in points), max(x for x, _y in points)) if points else None)


def filled_points(items, fill, oval=False):
    points = []
    for (args, item_fill), _tags in items:
        if item_fill != fill:
            continue
        if oval:
            points.append(((args[0] + args[2]) / 2, (args[1] + args[3]) / 2))
        else:
            points.append((args[0], args[1]))
    return points


hail_items = scene_items("hail", True)
hail_cloud_indexes = [i for i, ((_args, fill), _tags) in enumerate(hail_items)
                      if fill in {"#D7E1F2", "#AFC0DA"}]
stone_indexes = [i for i, ((_args, fill), _tags) in enumerate(hail_items) if fill == "#F2F9FF"]
streak_indexes = [i for i, ((_args, fill), _tags) in enumerate(hail_items) if fill == "#6FB6F2"]
check("hail draws ice stones and rain behind the cloud",
      bool(stone_indexes) and bool(streak_indexes) and bool(hail_cloud_indexes)
      and max(stone_indexes + streak_indexes) < min(hail_cloud_indexes))
for label, fill, oval in (("hail stones", "#F2F9FF", True), ("hail rain", "#6FB6F2", False)):
    points = filled_points(hail_items, fill, oval)
    check(f"{label} start under the cloud base",
          bool(points) and all(y >= scene_base - 0.01 for _x, y in points),
          min((y for _x, y in points), default=None))
    check(f"{label} stay within the cloud width",
          bool(points) and all(scene_left <= x <= scene_right for x, _y in points))
    points = filled_points(scene_items("hail", True, frames=40), fill, oval)
    check(f"{label} stay under the cloud after many frames",
          bool(points) and all(y >= scene_base - 0.01 for _x, y in points)
          and all(scene_left <= x <= scene_right for x, _y in points),
          min((y for _x, y in points), default=None))

for icon_kind in ("storm", "hail"):
    icon_canvas = FakeSceneCanvas()
    draw_weather_icon(icon_canvas, icon_kind, 50, 50, 32, is_day=True, tags="icon")
    icon_items = icon_canvas.items
    icon_bolt = next((i for i, ((_args, fill), _tags) in enumerate(icon_items)
                      if fill == "#FFC857"), None)
    icon_puffs = [i for i, ((_args, fill), _tags) in enumerate(icon_items)
                  if fill in {"#D7E1F2", "#B4C3DD"}]
    check(f"{icon_kind} weather icon keeps the bolt behind the cloud",
          icon_bolt is not None and bool(icon_puffs) and icon_bolt < min(icon_puffs))
    if icon_kind == "hail":
        icon_stones = [i for i, ((_args, fill), _tags) in enumerate(icon_items)
                       if fill == "#F2F9FF"]
        check("hail weather icon adds ice stones below the cloud",
              bool(icon_stones) and bool(icon_puffs) and min(icon_stones) > max(icon_puffs))

from weather_monitor.mini import MiniWindow  # noqa: E402

theme_mod.apply("paper")
check("mini art uses the light palette on the Paper card", MiniWindow._light_card())
theme_mod.apply("graphite")
check("mini art uses the dark palette on the Graphite card", not MiniWindow._light_card())
theme_mod.apply("custom", {"bg": "#0A0C10", "card": "#F4F1E8", "accent": "#4DA3FF",
                            "accent2": "#8B7CFF", "text": "#121722", "muted": "#5C6679"})
check("mini art follows a light card on a custom dark window",
      MiniWindow._light_card() and not theme_mod.IS_LIGHT)
theme_mod.apply("paper")
for status_label, status_color in (("ok", theme_mod.OK),
                                   ("moderate", theme_mod.SEVERITY_COLOR["moderate"]),
                                   ("severe", theme_mod.SEVERITY_COLOR["severe"])):
    for tint in (0.82, 0.84):
        tint_bg = theme_mod.mix(status_color, theme_mod.CARD, tint)
        tint_fg = MiniWindow._readable(status_color, tint_bg)
        check(f"mini {status_label} text has contrast on the Paper theme ({tint})",
              theme_mod.contrast(tint_fg, tint_bg) >= 4.5,
              (tint_fg, tint_bg, round(theme_mod.contrast(tint_fg, tint_bg), 2)))
theme_mod.apply("graphite")

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
