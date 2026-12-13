"""Checks for version 1.2: places, health data, tones, filters and history."""
import json
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, ".")

from weather_monitor import alerts, api, config, i18n, sounds, theme, updater
from weather_monitor.store import Settings, append_history, load_history

FAILS = []


def check(name, ok, detail=""):
    print(("OK   " if ok else "FAIL ") + name + ((" -> " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


# 1. every language has every key
keys = i18n.keys()
for code, name in i18n.LANGUAGES:
    i18n.set_language(code)
    missing = [key for key in keys if not i18n.t(key)]
    check(f"language {code} ({name})", not missing, missing[:4])
i18n.set_language("en")
check("language fallback", i18n.t("nav.dashboard") == "Dashboard")

# 2. font scale and contrast theme
theme.set_font_scale(1.5)
big = theme.font(10)[1]
theme.set_font_scale(1.0)
normal = theme.font(10)[1]
check("font scale 150%", big > normal and big == 15, (normal, big))
check("contrast theme", theme.apply("contrast") == "contrast" and theme.ACCENT.upper() == "#FFD400")
theme.apply("graphite")

# 3. places
tmp = pathlib.Path(tempfile.gettempdir()) / "wam_check_v12"
tmp.mkdir(exist_ok=True)
sp = tmp / "settings.json"
sp.unlink(missing_ok=True)
settings = Settings(sp)
settings.set_place({"name": "Berlin", "country": "Germany", "country_code": "DE",
                    "lat": 52.52, "lon": 13.405})
settings.set_place({"name": "Paris", "country": "France", "country_code": "FR",
                    "lat": 48.8566, "lon": 2.3522})
check("two places", len(settings.places) == 2, [p["name"] for p in settings.places])
check("active place is Paris", settings.place["name"] == "Paris", settings.place.get("name"))
check("watch order", settings.watch_places()[0]["name"] == "Paris")
settings.select_place(settings.place_key(settings.places[1]))
check("select place", settings.place["name"] == "Berlin", settings.place.get("name"))
settings.remove_place(settings.place_key(settings.place))
check("remove place", len(settings.places) == 1 and settings.place["name"] == "Paris",
      (len(settings.places), settings.place.get("name")))

# 4. manual tone
settings.set("tone_override", "JP")
path = sounds.resolve_sound("tornado", settings)
check("tone override Japan", path is not None and path.name.startswith("emergency_JP_"),
      path.name if path else None)
check("tone label", "chime" in sounds.tone_style("JP"), sounds.tone_style("JP"))
settings.set("tone_override", "")
path = sounds.resolve_sound("tornado", settings)
check("tone back to France", path is not None and path.name.startswith("emergency_FR_"),
      path.name if path else None)
settings.set("sound_enabled", True)

# 5. notification filters
base = dict(tornado="tornado", heat="heat")
a = alerts.Alert(id="t1", title="Tornado Warning", category="tornado", severity="extreme",
                 source="NWS", sound="tornado")
b = alerts.Alert(id="h1", title="Heat Advisory", category="heat", severity="moderate",
                 source="Forecast analysis", derived=True)
settings.set("notify_types", {**{k: True for k in config.NOTIFY_CATEGORIES}, "heat": False})
settings.set("snooze_until", 0)
settings.set("quiet_hours", {"enabled": False})
settings.set("seen_alerts", {})
fresh = alerts.filter_for_notifications([a, b], settings)
check("per-type filter", [x.category for x in fresh] == ["tornado"],
      [x.category for x in fresh])
settings.set("notify_types", {k: True for k in config.NOTIFY_CATEGORIES})
settings.set("snooze_until", time.time() + 60)
check("snooze filter", alerts.filter_for_notifications([a, b], settings) == [])
settings.set("snooze_until", 0)
settings.set("quiet_hours", {"enabled": True, "start": "00:00", "end": "23:59",
                             "allow_extreme": True})
fresh = alerts.filter_for_notifications([a, b], settings)
check("quiet hours keep extreme", [x.severity for x in fresh] == ["extreme"],
      [x.severity for x in fresh])
settings.set("quiet_hours", {"enabled": False})

# 6. history
old_log = config.ALERT_LOG
config.ALERT_LOG = tmp / "history.json"
config.ALERT_LOG.unlink(missing_ok=True)
append_history([{"t": int(time.time()), "id": "x", "title": "Tornado",
                 "severity": "extreme", "source": "NWS", "place": "Paris"}])
append_history([{"t": int(time.time()), "id": "x", "title": "Tornado",
                 "severity": "extreme", "source": "NWS", "place": "Paris"}])
rows = load_history()
check("history de-duplicates", len(rows) == 1, len(rows))
config.ALERT_LOG = old_log

# 7. update version compare
check("version newer", updater.is_newer("v1.2.1", "1.2.0"))
check("version same", not updater.is_newer("v1.2.0", "1.2.0"))
check("version parse", updater.parse_version("v2.0.1") == (2, 0, 1))

# 8. SPC/ECCC conversion
spc = alerts.from_spc({"label": "SLGT", "name": "Slight Risk", "valid": "2026-12-13T20:00:00+00:00",
                       "expire": "2026-12-14T12:00:00+00:00"})
check("SPC alert", spc.category == "thunderstorm" and spc.severity == "severe",
      (spc.category, spc.severity))
eccc = alerts.from_eccc({"alert_name_en": "wind warning", "alert_type": "warning",
                         "alert_text_en": "Strong winds.", "risk_colour_en": "orange",
                         "feature_name_en": "St. John's", "province": "NL",
                         "publication_datetime": "2026-12-13T19:00:00Z",
                         "expiration_datetime": "2026-12-14T01:00:00Z",
                         "alert_code": "WDW", "feature_id": "f1", "status_en": "continued"})
check("ECCC alert", eccc.category == "wind" and eccc.severity == "severe"
      and eccc.source == "Environment Canada", (eccc.category, eccc.severity))

# 9. weather extras
weather = api.fetch_weather(52.52, 13.405)
check("minutely rain data", len((weather.get("minutely") or {}).get("precip") or []) >= 4,
      len((weather.get("minutely") or {}).get("precip") or []))
check("weather has yesterday", "yesterday_temp" in (weather.get("current") or {}))

# 10. air and sea
air = api.fetch_air(52.52, 13.405)
check("air quality", bool(air and air.get("current", {}).get("european_aqi") is not None),
      (air or {}).get("current", {}).get("european_aqi"))
marine = api.fetch_marine(54.5, 10.5)
check("marine data", bool(marine and marine.get("current", {}).get("wave_height") is not None),
      (marine or {}).get("current", {}).get("wave_height"))

# 11. official extras (allow empty results, check the call does not fail)
spc_live = api.fetch_spc(35.4, -97.5)
check("SPC outlook call", spc_live is None or "label" in spc_live,
      spc_live.get("label") if spc_live else None)
eccc_live = api.fetch_eccc_alerts(48.5, -58.5)
check("ECCC call", isinstance(eccc_live, list), len(eccc_live))

print("\nFAILED:" if FAILS else "\nALL CHECKS PASSED", ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
