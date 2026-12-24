"""Offline checks for the outdoor, snow, tracking and acknowledgement features."""
from __future__ import annotations

import copy
import re
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from weather_monitor import (alert_tracking, alerts, api, commands, cyclones, garden,  # noqa: E402
                             i18n, indoor, radar, river, smoke, snow, solar, station,
                             theme, tides, toasts)
from weather_monitor.alerts import Alert, ack_repeat_due, build_alerts, should_ack  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.store import Settings  # noqa: E402

FAIL = []


def check(name, cond, detail=None):
    if cond:
        print(f"ok   {name}")
    else:
        print(f"FAIL {name} - {detail}")
        FAIL.append(name)


def base_weather():
    start = datetime(2026, 12, 22, 18, 0)
    times = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(48)]
    n = len(times)
    return {
        "current": {"time": times[0], "temp": 2.0, "feels": 0.0, "humidity": 80,
                    "precip": 0.0, "rain": 0.0, "snow": 0.0, "snow_depth": 0.0,
                    "code": 3, "wind": 10.0, "gust": 20.0, "wind_dir": 180.0,
                    "pressure": 1010.0, "is_day": True},
        "hourly": {
            "time": times, "temp": [2.0] * n, "feels": [0.0] * n,
            "precip": [0.0] * n, "rain": [0.0] * n, "snow": [0.0] * n,
            "snow_depth": [0.0] * n, "code": [3] * n, "wind": [10.0] * n,
            "wind_dir": [180.0] * n, "gust": [20.0] * n, "visibility": [10000.0] * n,
            "freezing": [800.0] * n, "cape": [0.0] * n, "uv": [0.0] * n,
            "pressure": [1010.0] * n, "soil_moisture": [None] * n,
            "soil_temp": [None] * n, "et0": [None] * n, "prob": [0.0] * n,
        },
        "daily": {
            "time": [times[0][:10], times[24][:10]], "code": [3, 3],
            "tmax": [2.0, 2.0], "tmin": [-2.0, -2.0], "feels_max": [0.0, 0.0],
            "sunrise": ["", ""], "sunset": ["", ""], "daylight_duration": [None, None],
            "precip_sum": [0.0, 0.0], "rain_sum": [0.0, 0.0], "snow_sum": [0.0, 0.0],
            "snow_depth_max": [0.0, 0.0], "prob_max": [0.0, 0.0],
            "wind_max": [10.0, 10.0], "gust_max": [20.0, 20.0],
            "wind_dir": [180.0, 180.0], "uv_max": [0.0, 0.0],
        },
        "minutely": {"time": [], "precip": [], "prob": []},
        "utc_offset": 0, "timezone": "UTC", "tz_abbr": "UTC",
        "source": "Open-Meteo", "backup": False,
    }


def snow_alerts(weather):
    return alerts.derive_alerts(weather, {"name": "Test"})


def titles(items):
    return [a.title for a in items]


# ------------------------------------------------------------------ i18n
codes = ["en", "es", "de", "fr", "pt", "it", "nl", "pl"]
base_keys = set(i18n._STRINGS["en"])
missing = {c: sorted(k for k in base_keys if not str(i18n._STRINGS[c].get(k, "")).strip())
           for c in codes}
check("every language has every interface string", not any(missing.values()), missing)
prefixes = ("outdoors.", "nav.outdoors", "alerts.acknowledge", "alerts.acknowledged",
            "alerts.reminder", "alerts.update", "alerts.cancel", "alerts.recap",
            "settings.repeat", "settings.warning", "settings.all_clear", "settings.map",
            "forecast.snow", "health.asthma")
new_keys = [k for k in base_keys if k.startswith(prefixes)]
bad_ph = []
for code in codes:
    for key in new_keys:
        want = set(re.findall(r"{(\w+)}", i18n._STRINGS["en"].get(key, "")))
        got = set(re.findall(r"{(\w+)}", i18n._STRINGS[code].get(key, "")))
        if want != got:
            bad_ph.append((code, key, want, got))
check("new translations keep the same placeholders", not bad_ph, bad_ph[:4])
check("new translations are translated", i18n._STRINGS["es"].get("forecast.snow") == "Nieve"
      and i18n._STRINGS["de"].get("nav.outdoors") == "Im Freien"
      and i18n._STRINGS["pl"].get("settings.map_pick") == "Wybierz na mapie")

# ------------------------------------------------------------------ snow report and alerts
w = base_weather()
w["hourly"]["snow"][:12] = [1.0] * 12
r = snow.report(w)
check("snow report sums 24 h snowfall", abs(r["next_24h_cm"] - 12.0) < 0.01, r["next_24h_cm"])
check("snow report marks severe winter risk", r["risk"] == "severe", r["risk"])
found = snow_alerts(w)
check("heavy snow makes a Winter Storm Warning",
      any(a.title == "Winter Storm Warning" and a.category == "snow" and a.severity == "severe"
          for a in found), titles(found))
check("snow brief text includes next 24 h", "12.0 cm" in snow.brief_text(w), snow.brief_text(w))
partial = base_weather()
partial["hourly"].update({"snow": [0.5, 0.5, 0.5], "code": [71], "temp": [0.0],
                          "gust": [50.0], "visibility": [500.0], "precip": [0.5]})
try:
    partial_report = snow.report(partial)
    partial_ok = abs(partial_report["next_24h_cm"] - 1.5) < 0.01
    partial_detail = partial_report
    partial_error = ""
except Exception as exc:  # noqa: BLE001
    partial_ok, partial_detail, partial_error = False, None, repr(exc)
check("snow report handles short or partial hourly lists", partial_ok,
      partial_error or partial_detail)

w = base_weather()
w["hourly"]["snow"][:12] = [0.5] * 12
w["hourly"]["gust"][:12] = [70.0] * 12
w["hourly"]["visibility"][:12] = [500.0] * 12
r = snow.report(w)
check("snow report detects a blizzard", r["blizzard"] and r["risk"] == "extreme", r)
check("blizzard makes a Blizzard Warning",
      "Blizzard Warning" in titles(snow_alerts(w)), titles(snow_alerts(w)))

w = base_weather()
w["hourly"]["snow"][8] = 2.5
w["hourly"]["gust"][8] = 55.0
w["hourly"]["visibility"][8] = 800.0
r = snow.report(w)
check("snow report detects a snow squall", r["squall"] and not r["blizzard"], r)
check("squall makes a Snow Squall Warning",
      "Snow Squall Warning" in titles(snow_alerts(w)), titles(snow_alerts(w)))

w = base_weather()
w["hourly"]["snow"][3] = 0.3
found = snow_alerts(w)
check("light snow makes a Light Snow Advisory",
      any(a.title == "Light Snow Advisory" and a.category == "snow" and a.severity == "minor"
          for a in found), titles(found))

w = base_weather()
w["current"]["temp"] = -1.0
w["hourly"]["temp"][0] = -1.0
w["hourly"]["code"][2] = 66
w["hourly"]["precip"][2] = 1.5
found = snow_alerts(w)
check("freezing rain makes an Ice Storm Warning",
      any(a.category == "ice" and a.title == "Ice Storm Warning" and a.severity == "severe"
          for a in found), titles(found))

w = base_weather()
w["current"]["temp"] = -1.0
w["hourly"]["temp"][2] = -1.0
w["hourly"]["code"][2] = 61
w["hourly"]["precip"][2] = 2.5
found = snow_alerts(w)
check("icy rain below zero makes a Black Ice Advisory",
      any(a.category == "ice" and a.title == "Black Ice Advisory" for a in found), titles(found))

w = base_weather()
w["current"]["temp"] = 0.0
w["current"]["snow_depth"] = 0.03
w["hourly"]["temp"][:12] = [0.0] * 12
w["hourly"]["snow_depth"][0] = 0.03
w["hourly"]["gust"][:12] = [45.0] * 12
found = snow_alerts(w)
check("snow on the ground with strong wind makes a Blowing Snow Advisory",
      any(a.title == "Blowing Snow Advisory" for a in found), titles(found))

w = base_weather()
w["current"]["snow_depth"] = 0.05
w["hourly"]["snow_depth"][0] = 0.05
w["hourly"]["visibility"][0] = 100.0
found = snow_alerts(w)
check("lying snow is reported even with another alert active",
      "Dense Fog Advisory" in titles(found)
      and any(a.title == "Snow Report" and a.category == "snow" for a in found), titles(found))
check("snow has_snow reports lying snow", snow.has_snow(snow.report(w)))
check("categorize keeps snow squalls in the snow group",
      alerts.categorize("Snow Squall Warning") == "snow"
      and alerts.categorize("Severe Thunderstorm Warning") == "thunderstorm"
      and alerts.categorize("Blizzard Warning") == "snow"
      and alerts.categorize("Freezing Rain Advisory") == "ice"
      and alerts.categorize("Wildfire Smoke Advisory") == "smoke")

# ------------------------------------------------------------------ new sources and alerts
place = {"name": "Test Place", "lat": 40.0, "lon": -74.0, "country": "US"}
tmp = Path(tempfile.mkdtemp(prefix="wam150_"))
settings = Settings(tmp / "settings.json")

river_data = {
    "available": True, "covered": True,
    "gauges": [{
        "id": "TEST1", "name": "Test River", "distance_km": 5.0,
        "observed_category": "moderate", "forecast_category": "",
        "stage_m": 4.2, "forecast_stage_m": None,
        "observed_time": "2026-12-22T18:00", "forecast_time": "",
        "flood": {"minor_m": 3.0}, "rise_6h_m": 0.1, "rise_24h_m": 0.2, "trend": "steady",
    }],
}
raw_river = river.derive_alerts(river_data, place)
check("river flood stage becomes a river alert",
      len(raw_river) == 1 and raw_river[0]["category"] == "river"
      and raw_river[0]["severity"] == "severe", raw_river)
rise_data = copy.deepcopy(river_data)
rise_data["gauges"][0].update({"observed_category": "none", "stage_m": 1.0,
                              "rise_6h_m": 0.8})
check("fast river rise becomes a river alert",
      river.derive_alerts(rise_data, place)[0]["title"] == "River Level Rising")

tide_info = tides.analyze_tides(
    [{"time": "2026-12-22 19:00", "height_m": 3.0, "type": "H"},
     {"time": "2026-12-23 01:00", "height_m": 0.2, "type": "L"},
     {"time": "2026-12-23 07:00", "height_m": 2.4, "type": "H"}],
    {"mhhw_m": 2.5}, threshold_m=0.3, now_local="2026-12-22 18:00")
tide_data = {"available": True, "covered": True,
             "station": {"id": "TEST", "name": "Test Pier"}, **tide_info}
raw_tide = tides.derive_alerts(tide_data, place)
check("predicted tide above MHHW becomes a tide alert",
      len(raw_tide) == 1 and raw_tide[0]["category"] == "tide"
      and raw_tide[0]["severity"] == "moderate", raw_tide)

cyclone_data = {"available": True, "storms": [{
    "id": "AL012026", "name": "Test", "classification_label": "Hurricane",
    "closest_km": 90.0, "distance_km": 200.0, "closest_hours": 12,
    "wind_kmh": 150.0, "pressure_hpa": 950.0, "movement_kmh": 20.0,
    "movement_compass": "NW", "advisory_issued": "2026-12-22T12:00",
    "forecast_url": "https://www.nhc.noaa.gov",
}]}
raw_cyc = cyclones.derive_alerts(cyclone_data, place)
check("nearby cyclone becomes an extreme hurricane alert",
      len(raw_cyc) == 1 and raw_cyc[0]["category"] == "hurricane"
      and raw_cyc[0]["severity"] == "extreme", raw_cyc)
far = copy.deepcopy(cyclone_data)
far["storms"][0]["closest_km"] = 700.0
check("far cyclone track gives no alert", cyclones.derive_alerts(far, place) == [])

fires = [{"title": "Test Fire", "lat": 40.2, "lon": -74.0, "date": "2026-12-22",
          "link": "https://eonet.gsfc.nasa.gov"}]
smoke_data = smoke.analyze_smoke(
    fires, 40.0, -74.0,
    air={"current": {"pm2_5": 60.0}, "hourly": {"pm2_5": [60.0, 40.0]}},
    wind_dir=10.0, wind_speed=15.0)
check("smoke analysis finds an upwind fire with high PM2.5",
      smoke_data["risk"] == "high" and smoke_data["upwind_fire"] is not None, smoke_data)
raw_smoke = smoke.derive_alerts(smoke_data, place, pm25_limit=35.0)
check("wildfire smoke becomes a smoke alert",
      len(raw_smoke) == 1 and raw_smoke[0]["category"] == "smoke"
      and raw_smoke[0]["severity"] == "severe", raw_smoke)

solar_data = {"available": True, "days": [
    {"date": "2026-12-22", "kwh": 3.0}, {"date": "2026-12-23", "kwh": 0.4}]}
raw_solar = solar.derive_alerts(solar_data, place, low_kwh=1.0)
check("low next-day solar output becomes a solar alert",
      len(raw_solar) == 1 and raw_solar[0]["category"] == "solar"
      and raw_solar[0]["severity"] == "moderate", raw_solar)

garden_w = base_weather()
garden_w["current"]["temp"] = 22.0
garden_w["hourly"]["temp"] = [22.0] * len(garden_w["hourly"]["time"])
garden_w["hourly"]["soil_moisture"] = [0.08] * len(garden_w["hourly"]["time"])
garden_w["hourly"]["soil_temp"] = [16.0] * len(garden_w["hourly"]["time"])
garden_w["hourly"]["et0"] = [0.1] * len(garden_w["hourly"]["time"])
garden_w["daily"]["tmax"] = [24.0, 24.0]
garden_w["daily"]["tmin"] = [12.0, 12.0]
garden_data = garden.analyze(garden_w, soil_min_pct=15.0)
check("garden analysis sees dry soil", garden_data["advice"] == "water", garden_data)
raw_garden = garden.derive_alerts(garden_data, place, soil_min_pct=15.0)
check("dry garden soil becomes a soil alert",
      any(a["category"] == "soil" and a["id"] == "soil-dry" for a in raw_garden), raw_garden)

asthma_w = base_weather()
asthma_w["hourly"]["code"][4] = 95
asthma_air = {"current": {"grass_pollen": 60.0, "us_aqi": 30.0},
              "hourly": {"time": [], "pm2_5": []}}
info = alerts.thunderstorm_asthma_risk(asthma_w, asthma_air)
check("thunderstorm asthma risk needs pollen and storms",
      info is not None and info["risk"] == "high", info)
check("thunderstorm asthma respects selected allergens",
      alerts.thunderstorm_asthma_risk(asthma_w, asthma_air, allergens=["birch_pollen"]) is None)

combined = build_alerts(
    asthma_w, place, air=asthma_air, settings=settings, river=rise_data, tides=tide_data,
    cyclones=cyclone_data, smoke=smoke_data, solar=solar_data)
cats = {a.category for a in combined}
check("build_alerts includes river, tide, cyclone, smoke, asthma and solar alerts",
      {"river", "tide", "hurricane", "smoke", "asthma", "solar"} <= cats, sorted(cats))
combined_g = build_alerts(garden_w, place, settings=settings)
check("build_alerts includes garden alerts when soil data exists",
      any(a.category == "soil" for a in combined_g), [a.category for a in combined_g])
check("garden alerts stay off for forecasts without soil data",
      not any(a.category == "soil" for a in build_alerts(base_weather(), place, settings=settings)))
disabled_solar = Settings(tmp / "settings_solar.json")
disabled_solar.set("solar", {"enabled": False, "kwp": 1.0, "tilt": 30.0, "azimuth": 180.0,
                             "low_kwh": 2.0, "performance": 0.85})
check("disabled solar feed adds no solar alert",
      not any(a.category == "solar" for a in build_alerts(
          None, place, settings=disabled_solar, solar=solar_data)))

# ------------------------------------------------------------------ tracking and acknowledgement
now = 1_800_000_000.0
old = Alert(id="nws-1|k", title="Winter Storm Warning", category="snow",
            severity="moderate", source="NWS", derived=False, headline="Old",
            ends="2026-12-23T00:00", place="Test")
row = alert_tracking.alert_row(old)
check("alert_row stores headline and end time",
      row["id"] == old.signature() and row["headline"] == "Old"
      and row["ends"] == "2026-12-23T00:00", row)
new = copy.deepcopy(old)
new.severity = "severe"
new.headline = "New details"
events = alert_tracking.diff_previous([row], [new], last_check=now - 300, now=now)
check("warning update detects severity and headline changes",
      len(events) == 1 and events[0]["kind"] == "updated"
      and set(events[0]["changes"]) == {"severity", "headline"}, events)
check("warning update messages name the change",
      "Warning updated" in alert_tracking.update_message(events[0])[0]
      and "Severe" in alert_tracking.update_message(events[0])[1],
      alert_tracking.update_message(events[0]))
canceled = alert_tracking.diff_previous([row], [], last_check=now - 300, now=now)
check("canceled warning is detected", len(canceled) == 1 and canceled[0]["kind"] == "canceled")
check("canceled warning message names the warning",
      "Warning ended" in alert_tracking.cancel_message(canceled[0])[0])
check("long gaps suppress stale update and cancel notices",
      alert_tracking.diff_previous([row], [], last_check=now - 13 * 3600, now=now) == [])
derived_row = dict(row, derived=True)
check("derived alerts are not treated as official updates",
      alert_tracking.diff_previous([derived_row], [], last_check=now - 300, now=now) == [])
failed_row = dict(row, id="cap-1|k", source="National Weather Service", derived=False)
check("feed failure suppresses warning updates and cancels",
      alert_tracking.diff_previous([failed_row], [], last_check=now - 300, now=now,
                                   ignore_sources={"National Weather Service"}) == [])
fail_records = {"cap-1|k": {
    "title": "Winter Storm Warning", "severity": "severe",
    "source": "National Weather Service", "first_seen": now - 600,
    "last_seen": now - 60, "notified": True, "category": "snow",
    "place": "Test", "derived": False}}
kept, ended_fail = alert_tracking.update_records(
    fail_records, [], now=now, previous_sigs={"cap-1|k"},
    ignore_sources={"National Weather Service"})
check("feed failure keeps alert records and sends no all-clear",
      "cap-1|k" in kept and ended_fail == [], (kept, ended_fail))
ref_old = dict(row, id="cap-old", source="National Weather Service", derived=False)
ref_new = Alert(id="cap-new", title="Winter Storm Warning", category="snow",
                severity="moderate", source="National Weather Service", derived=False,
                headline="Old", ends="2026-12-23T00:00", place="Test")
ref_new.extra["references"] = ["cap-old"]
ref_events = alert_tracking.diff_previous([ref_old], [ref_new],
                                           last_check=now - 300, now=now)
check("NWS reissue references become a warning update, not a cancel",
      len(ref_events) == 1 and ref_events[0]["kind"] == "updated"
      and ref_events[0].get("renamed_from") == "cap-old"
      and not any(e["kind"] == "canceled" for e in ref_events), ref_events)
ref_records = {"cap-old": {
    "title": "Winter Storm Warning", "severity": "severe",
    "source": "National Weather Service", "category": "snow",
    "first_seen": now - 600, "last_seen": now - 60, "notified": True}}
renamed_records, renamed_ended = alert_tracking.update_records(
    ref_records, [ref_new], now=now, previous_sigs={"cap-old"},
    renames={"cap-new": "cap-old"})
check("reissued warning keeps its record and sends no all-clear",
      "cap-new" in renamed_records and "cap-old" not in renamed_records
      and renamed_records["cap-new"].get("first_seen") == now - 600
      and renamed_ended == [], (renamed_records, renamed_ended))
recap = {"title": "Winter Storm Warning", "severity": "severe", "place": "Test",
         "first_seen": now - 5400, "last_seen": now, "peak_gust": 65.0,
         "peak_rain": 8.5, "forecast_gust": 80.0}
rt, rb, _rs = alert_tracking.recap_message(recap, settings)
check("all-clear recap includes duration and storm peaks",
      "All clear" in rt and "1 h 30 min" in rb and "65" in rb and "8.5" in rb
      and "80" in rb, (rt, rb))

rec_w = base_weather()
rec_w["current"]["gust"] = 50.0
rec_w["current"]["precip"] = 12.0
rec_w["daily"]["gust_max"] = [70.0, 40.0]
records, ended = alert_tracking.update_records({}, [new], weather=rec_w, now=now)
sig_new = new.signature()
check("alert record keeps storm peaks", sig_new in records
      and records[sig_new]["peak_gust"] == 50.0 and records[sig_new]["peak_rain"] == 12.0
      and records[sig_new]["forecast_gust"] == 70.0, records.get(sig_new))
records2, ended2 = alert_tracking.update_records(
    records, [], weather=rec_w, now=now + 60, previous_sigs={sig_new})
check("ended severe alert produces an all-clear record",
      len(ended2) == 1 and ended2[0]["title"] == new.title and not records2, ended2)
check("only delivered severe alerts are recapped",
      not alert_tracking.should_recap(records[sig_new])
      and not alert_tracking.should_recap(dict(records[sig_new], notified=True, severity="minor"))
      and alert_tracking.should_recap(dict(records[sig_new], notified=True)))
records3, ended3 = alert_tracking.update_records(
    records, [], weather=rec_w, now=now + 60, previous_sigs={sig_new}, skip_ended=True)
check("ended alerts are not recapped after a long absence", ended3 == [], ended3)
rec_a = Alert(id="place-a", title="High Wind", category="wind", severity="severe",
              source="NWS", derived=False)
rec_b = Alert(id="place-b", title="High Wind", category="wind", severity="severe",
              source="NWS", derived=False)
rec_a.extra["place_key"] = "ka"
rec_b.extra["place_key"] = "kb"
wa, wb = base_weather(), base_weather()
wa["current"]["gust"], wa["daily"]["gust_max"] = 60.0, [65.0, 65.0]
wb["current"]["gust"], wb["daily"]["gust_max"] = 10.0, [15.0, 15.0]
place_records, _ = alert_tracking.update_records(
    {}, [rec_a, rec_b], weather=wa, weather_by_place={"ka": wa, "kb": wb},
    station_by_place={}, now=now)
check("storm peaks use each alert place forecast",
      place_records["place-a"]["peak_gust"] == 60.0
      and place_records["place-a"]["forecast_gust"] == 65.0
      and place_records["place-b"]["peak_gust"] == 10.0
      and place_records["place-b"]["forecast_gust"] == 15.0, place_records)

ack_settings = Settings(tmp / "settings_ack.json")
sev_alert = Alert(id="sig-ack", title="Tornado Warning", category="tornado",
                  severity="extreme", source="NWS", derived=False)
minor_alert = Alert(id="sig-minor", title="Light Snow Advisory", category="snow",
                    severity="minor", source="NWS", derived=False)
check("should_ack is true for severe and extreme only",
      should_ack(sev_alert, ack_settings) and not should_ack(minor_alert, ack_settings))
check("default repeat reminders continue without a limit",
      ack_repeat_due(ack_settings, 1000, 0, 999, 2))
ack_settings.set("alert_ack", {"enabled": False, "repeat_minutes": 5, "max_repeats": 6})
check("should_ack respects the disabled setting", not should_ack(sev_alert, ack_settings))
ack_settings.set("alert_ack", {"enabled": True, "repeat_minutes": 5, "max_repeats": 6})
check("repeat reminder timing and limit work",
      not ack_repeat_due(ack_settings, 1000, 701, 0, 2)
      and ack_repeat_due(ack_settings, 1000, 699, 0, 2)
      and not ack_repeat_due(ack_settings, 1000, 0, 6, 2)
      and not ack_repeat_due(ack_settings, 1000, 0, 0, 1))
ack_settings.mark_acknowledged(sev_alert.signature())
check("acknowledged alerts are saved and excluded from notifications",
      ack_settings.was_acknowledged(sev_alert.signature())
      and not ack_settings.was_acknowledged(minor_alert.signature())
      and alerts.filter_for_notifications([sev_alert], ack_settings) == []
      and len(alerts.filter_for_notifications([minor_alert], ack_settings)) == 1)

fake_app = SimpleNamespace(
    settings=ack_settings, alerts=[sev_alert],
    _pending_toasts={sev_alert.signature(): {"alert": sev_alert}},
    _ack_reminders={sev_alert.signature(): {"last": 1.0, "count": 1}},
    _failed_until={}, _failed_errors={},
    _broadcast=lambda: None, _schedule_retry=lambda: None,
    _log_notification_decisions=lambda *a, **k: None,
    sound_player_stop=lambda: None,
)
ack_settings.set("acknowledged_alerts", {})
cmd = "ack:" + urllib.parse.quote(sev_alert.signature(), safe="")
ok = WeatherApp.acknowledge_alert(fake_app, cmd)
check("toast acknowledgement command marks the alert acknowledged",
      ok and ack_settings.was_acknowledged(sev_alert.signature())
      and sev_alert.signature() not in fake_app._pending_toasts
      and sev_alert.signature() not in fake_app._ack_reminders)

notice_settings = Settings(tmp / "settings_notice.json")
notice_app = SimpleNamespace(shell=object(), settings=notice_settings)
notice_types = dict(notice_settings.get("notify_types", {}) or {})
notice_types["wind"] = False
notice_settings.set("notify_types", notice_types)
check("tracking notices obey alert type switches",
      WeatherApp._tracking_notice_allowed(notice_app, "severe", "snow")
      and not WeatherApp._tracking_notice_allowed(notice_app, "severe", "wind"))
notice_settings.set("quiet_hours", {"enabled": True, "start": "00:00", "end": "23:59",
                                     "allow_extreme": True})
check("quiet hours allow extreme notices only when the setting is on",
      not WeatherApp._tracking_notice_allowed(notice_app, "severe", "snow")
      and WeatherApp._tracking_notice_allowed(notice_app, "extreme", "snow"))
notice_settings.set("quiet_hours", {"enabled": True, "start": "00:00", "end": "23:59",
                                     "allow_extreme": False})
check("quiet hours block extreme notices when the setting is off",
      not WeatherApp._tracking_notice_allowed(notice_app, "extreme", "snow"))

check("ack URI parsing keeps URL encoded alert signatures",
      commands.parse_uri("wam://ack?ids=abc%7C1%2Cdef%2F2") == "ack:abc|1,def/2"
      and commands.parse_uri("wam://ack") == "" and commands.parse_uri("wam://radar") == "radar")
check("toast action XML adds an Acknowledge button",
      "Acknowledge" in toasts._actions_xml("wam://ack?ids=x")
      and "wam://ack?ids=x" in toasts._actions_xml("wam://ack?ids=x")
      and "wam://alerts" in toasts._ACTIONS)
captured = {}
orig_show_result = toasts.show_toast_result


def fake_show_result(title, body, link="", severity="moderate", duration="long",
                     actions=False, ack_link=""):
    captured.update(title=title, link=link, severity=severity, actions=actions,
                    ack_link=ack_link)
    return True, "ok"


try:
    toasts.show_toast_result = fake_show_result
    toast_ok, _detail = toasts.show_alert_toast("T", "B", "extreme", ack_ids=["sig|1", "a/b"])
finally:
    toasts.show_toast_result = orig_show_result
check("alert toast link carries encoded acknowledgement ids",
      toast_ok and captured.get("actions") is True
      and captured.get("ack_link", "").startswith("wam://ack?ids=")
      and urllib.parse.unquote(captured.get("ack_link", "").split("=", 1)[-1])
      == "sig|1,a/b", captured)

# ------------------------------------------------------------------ weather modules
mw = base_weather()
mw["hourly"]["soil_moisture"] = [0.25] * len(mw["hourly"]["time"])
mw["hourly"]["soil_temp"] = [15.0] * len(mw["hourly"]["time"])
mw["hourly"]["et0"] = [0.0] * len(mw["hourly"]["time"])
mw["hourly"]["temp"] = [2.0] * len(mw["hourly"]["time"])
mw["hourly"]["precip"] = [0.0] * len(mw["hourly"]["time"])
g = garden.analyze(mw, soil_min_pct=15.0)
check("garden analysis reports frost", g["frost_risk"] == "frost", g)

st = {"ok": True, "indoor_temp_c": 22.0, "indoor_humidity": 55.0,
      "fetched_at": time.time()}
ind = indoor.analyze(st, base_weather(), {"current": {"us_aqi": 20}}, settings=settings)
check("indoor guide computes comfort, condensation and window advice",
      ind["available"] and ind["comfort"] == "comfortable"
      and ind["condensation_risk"] in ("low", "watch", "high")
      and ind["window"] in ("open", "short", "closed")
      and indoor.dew_point(22.0, 55.0) is not None, ind)
parsed_indoor = station._parse_generic({"indoor_temp_c": 22.5, "indoor_humidity": 48,
                                        "temp": 10, "humidity": 70})
check("station parser reads indoor temperature and humidity",
      parsed_indoor.get("indoor_temp_c") == 22.5
      and parsed_indoor.get("indoor_humidity") == 48.0, parsed_indoor)

sol_hours = solar.estimate_hourly(
    ["2026-12-22T10:00", "2026-12-22T11:00", "2026-12-22T12:00"],
    [200.0, 400.0, 300.0], temp=[5.0, 6.0, 7.0], kwp=2.0, performance=0.85)
check("solar estimate groups hours into daily kWh",
      len(sol_hours) == 1 and sol_hours[0]["kwh"] > 0
      and sol_hours[0]["date"] == "2026-12-22", sol_hours)

check("radar map picker coordinates round trip",
      all(abs(a - b) < 1e-6 for a, b in zip(
          radar.view_to_latlon(40.0, -74.0, 7, 800, 600,
                               *radar.latlon_to_view_xy(40.0, -74.0, 7, 800, 600,
                                                        41.2, -72.8)), (41.2, -72.8)))
      and radar.latlon_to_view_xy(40.0, -74.0, 7, 800, 600, 40.0, -74.0) == (400.0, 300.0))

# MET Norway backup normalise and fallback
metno_payload = {"properties": {"timeseries": [{
    "time": "2026-12-22T18:00:00Z",
    "data": {"instant": {"details": {"air_temperature": -2.0, "relative_humidity": 85.0,
                                     "wind_speed": 5.0, "air_pressure_at_sea_level": 1002.0}},
             "next_1_hours": {"summary": {"symbol_code": "snow"},
                              "details": {"precipitation_amount": 2.0,
                                          "probability_of_precipitation": 90.0}}},
}]}}
met = api._normalise_metno(metno_payload, 59.91, 10.75)
check("MET Norway backup converts to the app weather shape",
      met["backup"] is True and met["source"] == "MET Norway (backup)"
      and met["current"]["temp"] == -2.0 and met["current"]["snow"] == 1.4
      and met["hourly"]["snow"][0] == 1.4 and met["daily"]["snow_sum"][0] == 1.4
      and met["current"]["snow_depth"] is None
      and snow.report(met)["next_24h_cm"] == 1.4
      and snow.report(met)["depth_now_cm"] is None, met["current"])
orig_open, orig_backup = api._fetch_open_meteo, api._fetch_metno_backup
try:
    api._fetch_open_meteo = lambda lat, lon: (_ for _ in ()).throw(RuntimeError("down"))
    api._fetch_metno_backup = lambda lat, lon: copy.deepcopy(met)
    fallback = api.fetch_weather(59.91, 10.75)
    check("weather falls back to MET Norway when Open-Meteo fails",
          fallback.get("backup") is True and "down" in fallback.get("primary_error", ""))
    api._fetch_metno_backup = lambda lat, lon: (_ for _ in ()).throw(RuntimeError("also down"))
    try:
        api.fetch_weather(59.91, 10.75)
        both_failed = False
    except api.NetworkError as exc:
        both_failed = "also down" in str(exc)
    check("weather raises a network error only when both sources fail", both_failed)
finally:
    api._fetch_open_meteo, api._fetch_metno_backup = orig_open, orig_backup

# river/tides/cyclone parsing helpers
gauge_payload = {"gauges": [
    {"lid": "RIV1", "name": "River One", "latitude": 40.1, "longitude": -74.1,
     "state": {"abbreviation": "NJ"}, "pedts": {"a": "HG"},
     "status": {"observed": {"primary": 10.0, "primaryUnit": "ft", "floodCategory": "no_flooding"}}},
    {"lid": "TIDE1", "name": "Battery Tide", "latitude": 40.0, "longitude": -74.0,
     "pedts": {"a": "HM"}, "status": {}},
]}
token_payload = {"gauges": [{
    "lid": "RIV2", "name": "River Two", "latitude": 40.0, "longitude": -74.0,
    "pedts": {"a": "HG"}, "status": {
        "observed": {"primary": 8.0, "primaryUnit": "ft", "floodCategory": "minor"},
        "forecast": {"primary": 9.0, "primaryUnit": "ft",
                     "floodCategory": "fcst_not_current"}}}]}
parsed_gauges = river.parse_gauges(gauge_payload, 40.0, -74.0, radius_km=80)
check("river gauges skip tide stations and convert feet to metres",
      len(parsed_gauges) == 1 and parsed_gauges[0]["id"] == "RIV1"
      and abs(parsed_gauges[0]["stage_m"] - 3.048) < 0.01, parsed_gauges)
token_rows = river.parse_gauges(token_payload, 40.0, -74.0, radius_km=80)
check("river gauges hide internal flood category tokens",
      token_rows[0]["observed_category"] == "minor"
      and token_rows[0]["forecast_category"] == "none", token_rows)
check("river detail reads flood stages in metres",
      river.parse_gauge_detail({"flood": {"stageUnits": "ft", "categories": {
          "action": {"stage": 8.0}, "minor": {"stage": 10.0}}}}).get("minor_m") == 3.048)
check("tide predictions are parsed and analysed",
      len(tides.parse_predictions({"predictions": [
          {"t": "2026-12-22 19:00", "v": "3.0", "type": "H"},
          {"t": "2026-12-22 13:00", "v": "0.2", "type": "L"}]})) == 2
      and tides.parse_datums({"datums": [{"name": "MHHW", "value": 2.5}]}) == {"mhhw_m": 2.5})
check("smoke events pick the latest mapped point",
      smoke.parse_events({"events": [{"id": "E1", "title": "Fire", "geometry": [
          {"coordinates": [-74.0, 40.0], "date": "2026-12-21"}]}]})[0]["lat"] == 40.0
      and smoke.parse_events({"events": []}) == [])
stale_air = {"stale": True, "current": {"pm2_5": 80.0}, "hourly": {"pm2_5": [80.0]}}
stale_smoke = smoke.analyze_smoke([], 40.0, -74.0, air=stale_air)
check("stale cached air does not raise a smoke alert",
      stale_smoke["pm_stale"] and stale_smoke["pm25_now"] is None
      and stale_smoke["risk"] == "none"
      and smoke.derive_alerts(stale_smoke, place) == [], stale_smoke)
stale_fire = smoke.analyze_smoke(fires, 40.0, -74.0, air=stale_air)
check("stale cached air does not raise a severe smoke warning",
      not any(a["severity"] == "severe" for a in smoke.derive_alerts(stale_fire, place)),
      smoke.derive_alerts(stale_fire, place))
check("cyclone storm parsing keeps distance and forecast track",
      len(cyclones.parse_current_storms({"activeStorms": [{
          "id": "AL012026", "name": "Test", "classification": "HU",
          "latitudeNumeric": 40.5, "longitudeNumeric": -74.0, "intensity": 100,
          "pressure": 950, "movementDir": 315, "movementSpeed": 10,
      }]}, 40.0, -74.0, tracks={"al012026": [
          {"hour": 0, "lat": 40.5, "lon": -74.0},
          {"hour": 12, "lat": 40.1, "lon": -74.0}]})) == 1)

print()
if FAIL:
    print(f"{len(FAIL)} failure(s): {FAIL}")
    sys.exit(1)
print("All 1.5.5 outdoor, snow, tracking and acknowledgement checks passed.")
