"""Offline checks for the 1.3.0 features. No network and no real toasts.

Run with: python tools/check_130_features.py
"""
from __future__ import annotations

import ast
import hashlib
import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor import alerts, api, autostart, config, i18n, official, theme, updater  # noqa: E402
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.store import JsonCache, Settings  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not ok:
        failures.append(name)


TMP = Path(tempfile.gettempdir()) / "wam_130_check"
TMP.mkdir(parents=True, exist_ok=True)


def new_settings(extra=None):
    data = dict(config.DEFAULT_SETTINGS)
    data.update({"setup_complete": True, "places": [], "last_seen_version": config.VERSION})
    if extra:
        data.update(extra)
    path = TMP / "settings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Settings(path)


# ---------------------------------------------------------------- official DWD
poly = {"type": "Polygon", "coordinates": [[[13.0, 52.3], [13.8, 52.3], [13.8, 52.7],
                                            [13.0, 52.7], [13.0, 52.3]]]}
check("polygon contains Berlin", official.point_in_geometry(52.52, 13.405, poly))
check("polygon rejects a far point", not official.point_in_geometry(48.1, 11.5, poly))
multi = {"type": "MultiPolygon", "coordinates": [poly["coordinates"]]}
check("multipolygon works", official.point_in_geometry(52.52, 13.405, multi))
hole = {"type": "Polygon", "coordinates": [
    [[13.0, 52.3], [13.8, 52.3], [13.8, 52.7], [13.0, 52.7], [13.0, 52.3]],
    [[13.3, 52.45], [13.5, 52.45], [13.5, 52.6], [13.3, 52.6], [13.3, 52.45]],
]}
check("polygon hole is excluded", not official.point_in_geometry(52.52, 13.405, hole))

berlin = {"name": "Berlin", "country_code": "DE", "country": "Germany", "lat": 52.52, "lon": 13.405}
paris = {"name": "Paris", "country_code": "FR", "country": "France", "lat": 48.8566, "lon": 2.3522}
cov = official.coverage(berlin)
check("Germany lists DWD", cov["official"] and any("DWD" in n for n in cov["feeds"]), cov)
check("Germany lists the DWD feed id", cov.get("feed_ids") == ["dwd"], cov)
check("France lists MeteoAlarm", "meteoalarm" in official.coverage(paris).get("feed_ids", []))
tokyo = {"name": "Tokyo", "country_code": "JP", "country": "Japan", "lat": 35.68, "lon": 139.69}
check("Japan has no feed yet", not official.coverage(tokyo)["official"])
check("Japan fetch is empty", official.fetch_for_place(tokyo) == [])

future = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
past = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
features = [
    {"id": "f1", "properties": {
        "IDENTIFIER": "A1", "EVENT": "FROST", "EC_GROUP": "FROST", "SEVERITY": "Minor",
        "STATUS": "Actual", "MSGTYPE": "Alert", "HEADLINE": "Frost expected",
        "DESCRIPTION": "Cold night.", "INSTRUCTION": "Protect plants.\nHandlungsempfehlungen:\nCover them.",
        "ONSET": future, "EXPIRES": future, "WEB": "https://www.dwd.de", "SENDERNAME": "DWD"},
     "geometry": poly},
    {"id": "f2", "properties": {
        "IDENTIFIER": "A2", "EVENT": "WIND", "EC_GROUP": "WIND", "SEVERITY": "Severe",
        "STATUS": "Actual", "MSGTYPE": "Alert", "EXPIRES": past, "ONSET": past},
     "geometry": poly},
    {"id": "f3", "properties": {
        "IDENTIFIER": "A3", "EVENT": "RAIN", "EC_GROUP": "RAIN", "SEVERITY": "Moderate",
        "STATUS": "Actual", "MSGTYPE": "Alert", "EXPIRES": future, "ONSET": future},
     "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}},
]
official._DWD_CACHE.update({"time": 0.0, "features": []})
with patch.object(api, "get_json", return_value={"features": features}):
    got = official.fetch_dwd(berlin)
check("fetch_dwd keeps one active warning in the polygon", len(got) == 1, got)
if got:
    raw = got[0]
    check("DWD raw mapping", raw["feed"] == "dwd" and raw["id"] == "dwd-A1"
          and raw["severity"] == "Minor" and raw["group"] == "FROST", raw)
    alert = alerts.from_dwd(raw)
    check("from_dwd makes an official cold alert",
          alert.category == "cold" and alert.severity == "minor"
          and not alert.derived and alert.source.startswith("Deutscher Wetterdienst"), alert)
    check("from_dwd keeps instruction", "Cover them" in alert.instruction)

with patch.object(api, "get_json", side_effect=api.NetworkError("down")):
    official._DWD_CACHE.update({"time": 0.0, "features": features})
    cached = official.fetch_dwd(berlin)
check("DWD keeps the cache during an outage", len(cached) == 1)
check("DWD outage is visible in coverage", bool(official.coverage(berlin).get("error")))
official._DWD_CACHE["error"] = ""

# build_alerts includes regional and lets official win over a forecast alert.
weather = {"hourly": {"time": ["2026-12-15T10:00"], "precip": [0], "snow": [0], "gust": [0],
                      "feels": [-30], "temp": [-20], "code": [0], "visibility": [9000],
                      "cape": [0]},
           "daily": {"uv_max": [0]}, "current": {"pressure": 1010}}
built = alerts.build_alerts(weather, berlin, settings=new_settings(), regional=got)
check("build_alerts adds the DWD alert", any(a.source.startswith("Deutscher Wetterdienst")
                                             for a in built), [a.title for a in built])
check("official DWD alert wins over forecast cold",
      not any(a.derived and a.category == "cold" for a in built))

# ---------------------------------------------------------------- air rules
zero_air = {"current": {"time": "2026-12-15T10:00", "european_aqi": 0, "us_aqi": 0,
                        "pm2_5": 0, "pm10": 0, "ozone": 0},
            "hourly": {"time": ["2026-12-15T10:00"], "european_aqi": [0], "us_aqi": [0]}}
with patch.object(api, "get_json", return_value=zero_air):
    air = api.fetch_air(52.52, 13.405)
check("all-zero air is unavailable", air and air["unavailable"] is True, air)
check("air has observed_at and source", air and air.get("observed_at") == "2026-12-15T10:00"
      and air.get("source") == "Open-Meteo")
bad_air = {"current": {"us_aqi": 180, "european_aqi": 120}, "unavailable": True}
check("unavailable air makes no health alert", not alerts.derive_health_alerts(bad_air))
stale_air = {"current": {"us_aqi": 180}, "stale": True}
check("stale air makes no health alert", not alerts.derive_health_alerts(stale_air))
good_air = {"current": {"us_aqi": 180, "time": "2026-12-15T10:00"}}
check("valid air still makes an alert", len(alerts.derive_health_alerts(good_air)) == 1)

# ---------------------------------------------------------------- cooldown
settings = new_settings()
now = int(time.time())
minor = Alert(id="a1", title="Wind", category="wind", severity="minor",
              derived=True, extra={"place_key": "berlin"})
severe = Alert(id="a2", title="Storm", category="wind", severity="severe",
               derived=True, extra={"place_key": "berlin"})
settings.set("alert_cooldowns", {"berlin|wind": now})
check("minor repeat is held by cooldown",
      alerts.notification_reason(minor, alerts._decision_state(settings)) == "cooldown")
check("severe repeat bypasses cooldown",
      alerts.notification_reason(severe, alerts._decision_state(settings)) == "sent")
settings.set("alert_cooldowns", {"berlin|rain": now})
check("another category is not held",
      alerts.notification_reason(minor, alerts._decision_state(settings)) == "sent")
settings.set("alert_cooldowns", {"berlin|wind": now - 3600})
check("expired cooldown lets the alert pass",
      alerts.notification_reason(minor, alerts._decision_state(settings)) == "sent")
settings.set("notify_cooldown_minutes", 0)
settings.set("alert_cooldowns", {"berlin|wind": now})
check("cooldown 0 turns the rule off",
      alerts.notification_reason(minor, alerts._decision_state(settings)) == "sent")

# ---------------------------------------------------------------- air cache fallback
air_cache = JsonCache(TMP / "air.json")
air_app = SimpleNamespace(settings=new_settings({"place": berlin, "places": [berlin]}),
                          air_cache=air_cache)
air_app._blank_item = WeatherApp._blank_item
bkey = air_app.settings.place_key(berlin)
air_cache.write({"key": bkey, "saved": time.time() - 600,
                 "air": {"current": {"us_aqi": 140, "european_aqi": 90}, "hourly": {}}})

def fake_fetch_air(lat, lon):
    return {"current": {"us_aqi": 0, "european_aqi": 0}, "unavailable": True}

with patch.object(api, "fetch_weather", return_value={"current": {}, "daily": {}, "hourly": {}}), \
     patch.object(api, "fetch_nws_alerts", return_value=[]), \
     patch.object(api, "fetch_gdacs_alerts", return_value=[]), \
     patch.object(api, "fetch_spc", return_value=None), \
     patch.object(api, "fetch_eccc_alerts", return_value=[]), \
     patch.object(api, "fetch_air", side_effect=fake_fetch_air), \
     patch.object(api, "fetch_marine", return_value=None), \
     patch.object(api, "fetch_confidence", return_value=None), \
     patch.object(official, "fetch_for_place", return_value=[]), \
     patch.object(official, "coverage", return_value=official.coverage(berlin)):
    _key, item, _err = WeatherApp._fetch_place(air_app, berlin, bkey)
check("outage uses the cached air reading", item["air"] and item["air"].get("stale") is True
      and item["air"]["stale_seconds"] >= 500, item["air"])
air_cache.write({"key": "other|place", "saved": time.time(),
                 "air": {"current": {"us_aqi": 10}}})
with patch.object(api, "fetch_weather", return_value={"current": {}, "daily": {}, "hourly": {}}), \
     patch.object(api, "fetch_nws_alerts", return_value=[]), \
     patch.object(api, "fetch_gdacs_alerts", return_value=[]), \
     patch.object(api, "fetch_spc", return_value=None), \
     patch.object(api, "fetch_eccc_alerts", return_value=[]), \
     patch.object(api, "fetch_air", side_effect=fake_fetch_air), \
     patch.object(api, "fetch_marine", return_value=None), \
     patch.object(api, "fetch_confidence", return_value=None), \
     patch.object(official, "fetch_for_place", return_value=[]), \
     patch.object(official, "coverage", return_value=official.coverage(berlin)):
    _key, item, _err = WeatherApp._fetch_place(air_app, berlin, bkey)
check("cache from another place is not reused", item["air"] and item["air"].get("unavailable"),
      item["air"])

# ---------------------------------------------------------------- toast payload and sound
fake = SimpleNamespace(settings=settings)
fake._advice_line = lambda alert: WeatherApp._advice_line(alert)
single = Alert(id="s1", title="Flood warning", category="flood", severity="severe",
               headline="Heavy rain.", place="Berlin",
               instruction="Handlungsempfehlungen:\nMove to high ground.")
title, body, sev = WeatherApp._toast_payload(fake, [single])
check("single toast has title, place and advice",
      "Flood warning" in title and "Berlin" in title and "Move to high ground" in body and sev == "severe",
      (title, body, sev))
group = [single, Alert(id="s2", title="Wind advisory", category="wind", severity="moderate",
                       place="Berlin")]
title, body, _sev = WeatherApp._toast_payload(fake, group)
check("grouped toast counts alerts", title.startswith("2 weather alerts"), title)
check("grouped toast lists each alert", "Flood warning" in body and "Wind advisory" in body, body)
title, _body, _sev = WeatherApp._toast_payload(fake, [single], delayed=True)
check("delayed toast is marked", title.startswith("Delayed: "), title)

for level, alert, want in (("all", minor, True), ("severe", minor, False),
                           ("severe", severe, True), ("extreme", severe, False)):
    settings.set("sound_min_severity", level)
    check(f"sound level {level} for {alert.severity}",
          WeatherApp._sound_allowed(fake, alert) is want)

# ---------------------------------------------------------------- travel date
def fake_app(place, places, weather_by_key, offsets=None, weather=None):
    settings = new_settings({"place": place, "places": places,
                             "place_utc_offsets": offsets or {}})
    app = SimpleNamespace(settings=settings, place_data=weather_by_key,
                          weather=weather if weather is not None else weather_by_key.get(
                              settings.place_key(place), {}).get("weather"))
    return app


target = {"name": "Honolulu", "country_code": "US", "lat": 21.3, "lon": -157.8, "timezone": ""}
other = {"name": "Berlin", "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": ""}
tkey = Settings.place_key(target)
app = fake_app(other, [other, target], {tkey: {"weather": {"utc_offset": -36000}}})
expected = (datetime.now(timezone.utc) - timedelta(hours=10)).date().isoformat()
check("travel uses target weather offset", WeatherApp._place_today(app, tkey) == expected,
      WeatherApp._place_today(app, tkey))
app = fake_app(other, [other, target], {}, offsets={tkey: {"offset": -36000, "saved": int(time.time())}})
check("travel uses cached offset when weather is missing",
      WeatherApp._place_today(app, tkey) == expected)
app = fake_app(other, [other, target], {},
               offsets={tkey: {"offset": -36000, "saved": int(time.time()) - 200 * 86400}})
check("travel ignores an old cached offset",
      WeatherApp._place_today(app, tkey) == datetime.now().date().isoformat())
tz_place = dict(target, timezone="Pacific/Honolulu")
try:
    from zoneinfo import ZoneInfo
    ZoneInfo("Pacific/Honolulu")
    has_tz = True
except Exception:
    has_tz = False
if has_tz:
    app = fake_app(other, [other, tz_place], {tkey: {"weather": {"utc_offset": -36000}}})
    check("travel uses the IANA time zone when tzdata exists",
          WeatherApp._place_today(app, tkey) == datetime.now(ZoneInfo("Pacific/Honolulu")).date().isoformat())
else:
    print("skip travel IANA zone check (no tzdata on this PC)")

# ---------------------------------------------------------------- updater checksum
check("pick_checksum finds SHA256SUMS.txt",
      bool(updater.pick_checksum({"assets": [{"name": "SHA256SUMS.txt"}]})))
parsed = updater.parse_checksums("abc  WeatherAlertMonitor.exe\n" + "0" * 64 + " *WeatherAlertMonitor.exe\n"
                                 + "not a line\n")
check("parse_checksums reads the exe digest", parsed.get("weatheralertmonitor.exe") == "0" * 64, parsed)
try:
    updater.fetch_checksum({"assets": []})
    missing_ok = False
except updater.UpdateError as exc:
    missing_ok = "SHA256SUMS" in str(exc)
check("fetch_checksum refuses a release without a checksum", missing_ok)
real_download = updater.download_asset


def fake_download(asset, dest, progress=None):
    dest = Path(dest)
    # The real downloader creates its folder on a fresh data folder too.
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("f" * 64 + "  WeatherAlertMonitor.exe\n", encoding="utf-8")
    return dest


try:
    updater.download_asset = fake_download
    digest = updater.fetch_checksum({"assets": [{"name": "SHA256SUMS.txt", "url": "x"}]})
    check("fetch_checksum reads the exe digest", digest == "f" * 64, digest)
    check("fetch_checksum removes the temp file",
          not (updater.UPDATE_DIR / "SHA256SUMS.txt").exists())
finally:
    updater.download_asset = real_download

# ---------------------------------------------------------------- autostart XML
xml = autostart._task_xml()
check("autostart task has a logon trigger", "<LogonTrigger>" in xml)
check("autostart task restarts on failure", "<RestartOnFailure>" in xml)
check("autostart task runs with administrator permissions",
      "<RunLevel>HighestAvailable</RunLevel>" in xml and "LeastPrivilege" not in xml)
check("autostart task does not wake the PC", "<WakeToRun>false</WakeToRun>" in xml)
check("autostart XML escapes special characters",
      autostart._xml_escape('a&b<c>"') == "a&amp;b&lt;c&gt;&quot;")

# The frozen build must keep the image decoders the radar and screenshots use.
spec_tree = ast.parse((ROOT / "WeatherAlertMonitor.spec").read_text(encoding="utf-8"))
spec_excludes = set()
for node in spec_tree.body:
    if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "EXCLUDES" for t in node.targets):
        spec_excludes = set(ast.literal_eval(node.value))
for plugin in ("PIL.PngImagePlugin", "PIL.JpegImagePlugin", "PIL.JpegPresets",
               "PIL.ImageSequence", "PIL.ImageStat", "PIL.ImageChops"):
    check(f"build keeps {plugin}", plugin not in spec_excludes)

# ---------------------------------------------------------------- i18n parity
langs = {k: set(v) for k, v in i18n._STRINGS.items()}
all_keys = set().union(*langs.values())
for code, keys in langs.items():
    check(f"i18n {code} has every key", not (all_keys - keys), sorted(all_keys - keys)[:5])
for key in ("alerts.reason_cooldown", "alerts.reason_failed", "alerts.reason_pending",
            "alerts.missed_title", "alerts.delayed", "alerts.coverage_none",
            "health.no_data", "health.stale_air", "settings.sound_level",
            "settings.cooldown", "settings.motion", "mini.checked"):
    for code in langs:
        i18n.set_language(code)
        text = i18n.t(key)
        if not text or text == key:
            check(f"i18n text {code} {key}", False)
            break
    else:
        check(f"i18n text {key}", True)
i18n.set_language("en")

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
