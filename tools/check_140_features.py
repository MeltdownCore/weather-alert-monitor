"""Offline checks for the 1.4 features.

Run with: python tools/check_140_features.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(tempfile.mkdtemp(prefix="wam_140_"))
os.environ["WAM_DATA_DIR"] = str(BASE / "data")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from weather_monitor import (alerts, automation, config, diary, events, evidence, i18n,  # noqa: E402
                              lightning, phoneview, radar, space, station, theme)
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.store import Settings  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""))
    if not ok:
        failures.append(name)


# ------------------------------------------------------------------ version, settings, i18n
check("version is 1.5.4", config.VERSION == "1.5.4", config.VERSION)
for cat in ("change", "event", "lightning", "space"):
    check(f"alert category {cat} exists",
          cat in config.NOTIFY_CATEGORIES and cat in config.NOTIFY_LABELS
          and cat in alerts.CATEGORY_META)
settings = Settings(BASE / "settings.json")
check("new settings defaults exist",
      isinstance(settings.get("forecast_snapshots"), dict)
      and isinstance(settings.get("forecast_changes"), dict)
      and isinstance(settings.get("checklist_done"), dict)
      and settings.get("radar.colorblind") is False
      and len(settings.get("allergens") or []) == 6
      and settings.get("lightning_radius_km") == 25
      and (settings.get("station") or {}).get("enabled") is False
      and (settings.get("automation") or {}).get("min_severity") == "severe"
      and int((settings.get("phone_view") or {}).get("port") or 0) == 8765)

en = i18n._STRINGS["en"]
import re  # noqa: E402
placeholders = lambda text: set(re.findall(r"\{([a-zA-Z0-9_]+)\}", text))
for code, _name in i18n.LANGUAGES:
    table = i18n._STRINGS.get(code, {})
    missing = [k for k in en if k not in table or not table[k] or table[k] == k]
    bad = [k for k in en if placeholders(en[k]) != placeholders(table.get(k, ""))]
    check(f"i18n {code} has all keys and placeholders", not missing and not bad,
          (missing[:3], bad[:3]))
from weather_monitor.utils import fmt_temp_delta  # noqa: E402
check("temperature differences scale without the +32 offset",
      fmt_temp_delta(2.0, "f") == "4" and fmt_temp_delta(2.0, "c") == "2"
      and fmt_temp_delta(2.0, "f", 1) == "3.6")
check("new labels are translated",
      i18n._STRINGS["de"]["settings.phone_view"] == "Handy-Ansicht"
      and i18n._STRINGS["fr"]["hazard.title"] != en["hazard.title"]
      and i18n._STRINGS["es"]["evidence.save"] == "Guardar evidencia"
      and i18n._STRINGS["de"]["evidence.save"] == "Nachweis speichern"
      and i18n._STRINGS["en"]["forecast.report_hits"] == "rain timing {value}%")

# ------------------------------------------------------------------ forecast changes
def make_weather(day, high=20, low=10, rain=0, prob=10, gust=30):
    return {
        "current": {"time": f"{day}T09:00", "temp": low + 3, "gust": gust,
                    "pressure": 1012},
        "hourly": {"time": [f"{day}T{h:02d}:00" for h in range(24)],
                   "temp": [low + 5] * 24, "feels": [low + 5] * 24,
                   "gust": [gust] * 24, "wind": [gust / 2] * 24,
                   "precip": [rain / 24] * 24, "snow": [0] * 24,
                   "prob": [prob] * 24, "code": [1] * 24, "uv": [2] * 24,
                   "visibility": [10000] * 24},
        "daily": {"time": [day], "tmax": [high], "tmin": [low],
                  "precip_sum": [rain], "prob_max": [prob], "gust_max": [gust],
                  "wind_max": [gust / 2], "uv_max": [2], "code": [1]},
    }

day = date.today().isoformat()
w1 = make_weather(day)
w2 = make_weather(day, high=27, low=10, rain=25, prob=80, gust=60)
snap1 = alerts.forecast_snapshot(w1)
snap2 = alerts.forecast_snapshot(w2)
check("forecast snapshot stores daily values",
      snap1[day]["tmax"] == 20 and snap1[day]["prob"] == 10)
changes = alerts.diff_forecast(snap1, snap2)
kinds = {c["kind"] for c in changes}
check("forecast diff finds big changes",
      {"temp_high", "rain_chance", "rain_amount", "wind_gust"} <= kinds, kinds)
check("forecast diff ignores small changes",
      not alerts.diff_forecast(snap1, alerts.forecast_snapshot(make_weather(day, high=22))))
merged = alerts.merge_forecast_changes({}, changes, day)
merged2 = alerts.merge_forecast_changes(merged, changes, day)
check("forecast merge does not duplicate",
      len(merged[day]) == len(merged2[day]) == len(changes))
old_day = (date.today() - timedelta(days=2)).isoformat()
pruned = alerts.merge_forecast_changes({old_day: changes}, [], day)
check("forecast merge drops old days", old_day not in pruned)
reverted = alerts.merge_forecast_changes(merged2, [], day)
check("forecast merge clears a reverted day", reverted == {}, reverted)
place = {"name": "Berlin", "lat": 52.52, "lon": 13.405}
change_alerts = alerts.forecast_change_alerts(place, merged2)
check("forecast change alerts are made",
      len(change_alerts) == len(changes)
      and all(a.category == "change" and a.derived for a in change_alerts)
      and len({a.title for a in change_alerts}) == len(change_alerts),
      [a.title for a in change_alerts])
again = alerts.forecast_change_alerts(place, alerts.merge_forecast_changes(merged, changes, day))
check("forecast change alert ids are stable",
      {a.id for a in change_alerts} == {a.id for a in again})

# ------------------------------------------------------------------ event weather watch
tomorrow = (date.today() + timedelta(days=1)).isoformat()
events.add_event("Football match", "testkey", "Berlin", tomorrow, "10:00", "12:00")
rows = events.load_events()
check("event is saved", len(rows) == 1 and rows[0]["name"] == "Football match")
ev_weather = make_weather(tomorrow, high=15, low=12, rain=14, prob=95, gust=60)
ev_weather["hourly"]["code"] = [65] * 24
ev_data = {"testkey": {"weather": ev_weather, "air": None}}
risky = events.upcoming_risky_events(rows, ev_data, settings=settings, within_hours=48)
check("risky event is found", len(risky) == 1 and risky[0]["level"] in ("watch", "poor"),
      [(r.get("name"), r.get("level")) for r in risky])
ev_alerts = alerts.event_alerts(risky, {"testkey": {"name": "Berlin"}})
check("event alert has event category and place key",
      ev_alerts and ev_alerts[0].category == "event"
      and ev_alerts[0].extra.get("place_key") == "testkey"
      and ev_alerts[0].extra.get("event_id"))
events.remove_event(rows[0]["id"])
check("event can be removed", events.load_events() == [])

# ------------------------------------------------------------------ lightning and space
now_ms = int(time.time() * 1000)
lightning_data = {
    "available": True, "coverage": True, "source": "WxAlerts.org GOES-19 GLM",
    "count": 2, "nearest_km": 6.4, "nearest_bearing": 315.0,
    "nearest_direction": "NW", "nearest_time_ms": now_ms - 60_000,
    "last_time_ms": now_ms - 60_000, "within_km": {"10": 1, "25": 2, "50": 2},
    "window_minutes": 60, "strikes": [],
}
l_alerts = lightning.derive_alerts(lightning_data, place, radius_km=25)
check("nearby lightning creates an alert",
      len(l_alerts) == 1 and l_alerts[0]["category"] == "lightning"
      and l_alerts[0]["severity"] == "severe")
old_lightning = dict(lightning_data, nearest_time_ms=now_ms - 45 * 60000,
                     last_time_ms=now_ms - 45 * 60000)
check("old lightning gives no active alert",
      lightning.derive_alerts(old_lightning, place, radius_km=25) == [])
conv = alerts.from_plain_alert(l_alerts[0], place)
check("plain alert converts to Alert",
      conv.category == "lightning" and conv.icon == "bolt"
      and conv.sound == "thunderstorm")
space_data = {
    "available": True, "kp": 5.7, "kp_time": f"{day}T09:00", "kp_level": "storm",
    "g_scale": "G2", "alerts": [{"headline": "G2 geomagnetic storm watch"}],
    "aurora_pct": 45.0, "aurora_time": f"{day}T09:00",
    "source": "NOAA SWPC",
}
s_alerts = space.derive_alerts(space_data, {"name": "Oslo", "lat": 59.9, "lon": 10.7})
check("geomagnetic storm creates space alert",
      any(a["category"] == "space" and a["severity"] == "severe" for a in s_alerts)
      and any(a.get("key") == "aurora" for a in s_alerts), [a.get("headline") for a in s_alerts])
s_objs = [alerts.from_plain_alert(a, place) for a in s_alerts]
check("space alerts convert", all(a.category == "space" for a in s_objs))
check("SWPC advisory becomes a space alert",
      any(a.get("advisory") and a["title"].startswith("Space weather:")
          for a in space.derive_alerts(space_data)))
check("quiet Kp with advisory still alerts",
      len(space.derive_alerts({"available": True, "kp": 1.3, "g_scale": "G0",
                               "alerts": [{"headline": "WATCH: G1 storm predicted",
                                           "severity_guess": "moderate",
                                           "code": "WATA20", "issued": ""}]})) == 1)

built = alerts.build_alerts(make_weather(day), place, lightning=lightning_data,
                            space=space_data, settings=settings)
cats = {a.category for a in built}
check("build_alerts includes lightning and space", {"lightning", "space"} <= cats, cats)

# ------------------------------------------------------------------ allergens only
air = {"current": {"time": f"{day}T09:00", "us_aqi": 20, "european_aqi": 15,
                   "grass_pollen": 300.0, "birch_pollen": 250.0,
                   "alder_pollen": 0.0, "olive_pollen": 0.0,
                   "ragweed_pollen": 0.0, "mugwort_pollen": 0.0}}
p_all = alerts.derive_health_alerts(air)
p_birch = alerts.derive_health_alerts(air, allergens=["birch_pollen"])
p_none = alerts.derive_health_alerts(air, allergens=[])
check("allergen filter limits pollen alert",
      len(p_all) == 1 and "Grass" in p_all[0].headline
      and len(p_birch) == 1 and "Birch" in p_birch[0].headline
      and p_none == [], [a.headline for a in p_all + p_birch])

# ------------------------------------------------------------------ home station and rules
st_data = {"ok": True, "temp_c": 36.0, "humidity": 40.0, "wind_kmh": 20.0,
           "gust_kmh": 70.0, "rain_mm": 9.0, "pressure_hpa": 1004.0,
           "observed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
st_text = station.station_summary(st_data)
check("station summary formats", "36.0°C" in st_text and "20 km/h" in st_text
      and "9.0 mm" in st_text, st_text)
rules = {"enabled": True, "wind": 50.0, "rain": 5.0, "heat": 35.0, "cold": -10.0,
         "pressure_drop": 8.0}
cool_forecast = make_weather(day, high=18, low=8, rain=0, prob=0, gust=10)
r_station = alerts.derive_custom_alerts(cool_forecast, place, rules, station=st_data)
check("fresh station readings trigger custom rules",
      {a.category for a in r_station} >= {"wind", "rain", "heat"}
      and all("Station" in a.headline for a in r_station)
      and len([a for a in r_station if a.category == "wind"]) == 1,
      [(a.category, a.headline) for a in r_station])
windy_forecast = make_weather(day, high=18, low=8, rain=0, prob=0, gust=70)
wind_only = alerts.derive_custom_alerts(windy_forecast, place, rules, station=st_data)
check("station wind replaces forecast wind without duplicate",
      len([a for a in wind_only if a.category == "wind"]) == 1
      and "Station" in next(a for a in wind_only if a.category == "wind").headline)
stale = dict(st_data, observed_at="2026-01-01T00:00:00+00:00")
r_stale = alerts.derive_custom_alerts(cool_forecast, place, rules, station=stale)
check("stale station readings do not trigger rules", r_stale == [], r_stale)
check("station freshness uses observed time first",
      station.is_fresh(dict(st_data, observed_at="2026-01-01T00:00:00+00:00",
                            fetched_at=time.time())) is False
      and station.is_fresh(dict(st_data, observed_at=None, fetched_at=time.time())) is True)

# ------------------------------------------------------------------ diary report card
diary.clear()
d_place = {"name": "Berlin", "lat": 52.52, "lon": 13.405}
w_diary = make_weather(day, high=20, low=10, rain=5, prob=50, gust=30)
recorded = diary.record_day(w_diary, d_place, [])
observed = diary.apply_observed(d_place, [{"date": day, "tmin": 11.0, "tmax": 22.0,
                                           "rain": 6.0, "wind": 15.0, "gust": 30.0,
                                           "station": "Test Station"}])
row = diary.entries(d_place, 1)[0]
check("diary keeps forecast baseline after station values",
      recorded and observed == 1 and row.get("forecast_tmax") == 20
      and row.get("tmax") == 22.0 and row.get("source") == "station")
card = diary.report_card(d_place, 7)
check("report card compares forecast and final values",
      card["days"] == 1 and card["high_mae"] == 2.0 and card["low_mae"] == 1.0
      and card["rain_mae"] == 1.0 and card["wind_mae"] == 0.0
      and card["rain_hit_pct"] == 100.0, card)
csv_path = BASE / "diary.csv"
diary.export_csv(csv_path, d_place)
csv_text = csv_path.read_text(encoding="utf-8-sig")
check("diary CSV exports forecast baseline columns",
      "forecast_high_c" in csv_text and "forecast_rain_mm" in csv_text
      and ",station,Test Station," in csv_text, csv_text.splitlines()[:2])
diary.clear()
diary.record_day(w_diary, d_place, [])
unverified = diary.report_card(d_place, 7)
check("report card waits for a verified day",
      unverified["days"] == 0 and unverified["high_mae"] is None, unverified)

# ------------------------------------------------------------------ radar color-blind palette
src = Image.new("RGBA", (4, 1))
src.putdata([(30, 100, 220, 255), (40, 200, 70, 255), (220, 40, 40, 255), (0, 0, 0, 0)])
mapped = radar.apply_colorblind(src)
colors = list(mapped.get_flattened_data() if hasattr(mapped, "get_flattened_data")
              else mapped.getdata())
check("color-blind mapping changes radar colors and keeps alpha",
      colors[0][:3] != (30, 100, 220) and colors[1][:3] != (40, 200, 70)
      and colors[2][:3] != (220, 40, 40) and colors[3] == (0, 0, 0, 0)
      and all(c[3] == 255 for c in colors[:3]), colors)
check("color-blind legend differs and has 8 steps",
      len(radar.legend_colors(True)) == 8
      and radar.legend_colors(True) != radar.legend_colors(False))

# ------------------------------------------------------------------ evidence and checklist
ev_alert = Alert(id="ev-1", title="Severe Thunderstorm Warning", category="thunderstorm",
                 severity="severe", source="Test", headline="Hail and wind")
entry = evidence.add_entry(ev_alert, d_place, "Large hail on the balcony", [], title=ev_alert.title)
entries = evidence.load_entries()
check("evidence entry saves", len(entries) == 1 and entries[0]["note"].startswith("Large hail"))
report = BASE / "evidence.html"
evidence.export_report(entry["id"], str(report))
html = report.read_text(encoding="utf-8")
check("evidence HTML report contains note and title",
      "Large hail on the balcony" in html and "Severe Thunderstorm Warning" in html)
all_report = BASE / "all.html"
evidence.export_all(d_place, str(all_report))
check("evidence export all works", "Large hail" in all_report.read_text(encoding="utf-8"))
check("evidence entry deletes", evidence.remove_entry(entry["id"]) and not evidence.load_entries())

from weather_monitor.ui.alerts_view import CHECKLIST_ITEMS, checklist_for  # noqa: E402
check("storm checklist covers alert types",
      all(len(checklist_for(cat)) >= 4 for cat in
          ("tornado", "thunderstorm", "flood", "hurricane", "lightning", "wind", "heat",
           "cold", "snow", "ice", "fire", "space", "rain", "change", "event", "other"))
      and len(CHECKLIST_ITEMS) >= 13)

# ------------------------------------------------------------------ automation trigger
received = []


class HookHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        received.append((self.path, body))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


server = ThreadingHTTPServer(("127.0.0.1", 0), HookHandler)
threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
hook_url = f"http://127.0.0.1:{server.server_address[1]}/hook"
auto = Settings(BASE / "auto.json")
auto.set("automation", {"enabled": True, "url": hook_url, "min_severity": "moderate"})
auto.set("place", d_place)
auto.save()


class AutoStub:
    settings = auto
    _automation_sent = set()


from weather_monitor.app import WeatherApp  # noqa: E402
severe = Alert(id="auto-1|key", title="Severe Storm", category="thunderstorm",
               severity="severe", source="Test", headline="Now")
severe.extra["place_key"] = "52.520,13.405"
WeatherApp._trigger_automation(AutoStub(), [severe])
for _ in range(40):
    if received:
        break
    time.sleep(0.05)
time.sleep(0.15)
WeatherApp._trigger_automation(AutoStub(), [severe])
time.sleep(0.2)
check("automation posts one JSON trigger",
      len(received) == 1 and received[0][0] == "/hook"
      and json.loads(received[0][1].decode("utf-8")).get("title") == "Severe Storm",
      received[:1])
server.shutdown()
server.server_close()
check("automation skips below minimum severity",
      automation.trigger_for_alert(auto, Alert(id="m", title="Minor", severity="minor"),
                                   d_place) == (False, "below minimum severity"))

# ------------------------------------------------------------------ settings sync and snapshot
class FakePhoneServer:
    instances = []

    def __init__(self, provider, port=8765, host="0.0.0.0"):
        self.provider = provider
        self.port = port
        self.host = host
        self.running = False
        self.error = ""
        FakePhoneServer.instances.append(self)

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def is_running(self):
        return self.running

    def url(self, host=None):
        return f"http://127.0.0.1:{self.port}/?t=tok"


class SnapStub:
    settings = settings
    weather = {"current": {"temp": 12.4, "feels": 11.0, "code": 3, "humidity": 70,
                           "wind": 18.0, "gust": 30.0}}
    alerts = [Alert(id="a|key", title="Flood Watch", category="flood", severity="moderate",
                    source="Test", headline="Rain", place="Berlin")]
    place_data = {}
    last_update = 1700000000.0
    space = {"kp": 3.0}
    phone_server = None
    _phone_sig = None

    def _phone_snapshot(self):
        return WeatherApp._phone_snapshot(self)


pollen_air = {"current": {"time": f"{tomorrow}T09:00", "us_aqi": 20,
                       "grass_pollen": 300.0, "birch_pollen": 0.0}}
pollen_event = {"date": tomorrow, "start": "10:00", "end": "12:00"}
check("event allergen filter uses selected pollen only",
      "pollen" not in events.assess_event(
          pollen_event, make_weather(tomorrow), pollen_air,
          allergens=["birch_pollen"])["reasons"]
      and "pollen" in events.assess_event(
          pollen_event, make_weather(tomorrow), pollen_air,
          allergens=["grass_pollen"])["reasons"])
settings.set_place(d_place)
settings.set("setup_complete", True)
SnapStub.alerts[0].extra["place_key"] = settings.place_key(d_place)
snap = WeatherApp._phone_snapshot(SnapStub())
check("phone snapshot has current, alerts and places",
      snap["place"] == "Berlin" and "12°C" in str(snap["current"].get("temp"))
      and snap["alerts"] and snap["alerts"][0]["title"] == "Flood Watch"
      and snap["places"] and snap["places"][0]["alerts"] == 1, snap)
check("phone page shows current details",
      "Humidity 70%" in phoneview._render_page(snap)
      and "Wind 18 km/h" in phoneview._render_page(snap)
      and "Gusts 30 km/h" in phoneview._render_page(snap))
with patch.object(phoneview, "PhoneViewServer", FakePhoneServer):
    stub = SnapStub()
    settings.set("phone_view", {"enabled": True, "port": 9123})
    WeatherApp._sync_phone_view(stub)
    first = stub.phone_server
    WeatherApp._sync_phone_view(stub)
    check("phone view starts once with provider and port",
          first is not None and first.is_running() and first.port == 9123
          and len(FakePhoneServer.instances) == 1
          and first.provider()["place"] == "Berlin")
    settings.set("phone_view", {"enabled": False, "port": 9123})
    WeatherApp._sync_phone_view(stub)
    check("phone view stops when disabled",
          stub.phone_server is None and first is not None and not first.is_running())

# ------------------------------------------------------------------ UI smoke
place_json = BASE / "ui_settings.json"
ui_settings = {
    "setup_complete": True, "last_seen_version": config.VERSION,
    "language": "en", "theme": "graphite",
    "place": {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
              "country_code": "DE", "lat": 52.52, "lon": 13.405,
              "timezone": "Europe/Berlin"},
    "places": [], "notifications": False,
}
place_json.write_text(json.dumps(ui_settings), encoding="utf-8")
app = None
try:
    class FakeTray:
        def __init__(self, *args, **kwargs):
            import queue
            self.commands = queue.Queue()
            self.tooltip = ""
            self.hwnd = 1

        def start(self):
            pass

        def set_tooltip(self, text):
            self.tooltip = text

        def stop(self):
            pass

    with patch("weather_monitor.app.tray.TrayIcon", FakeTray), \
         patch.object(phoneview, "PhoneViewServer", FakePhoneServer):
        app = WeatherApp(settings_path=place_json, demo=True)
        app.paused = True
        for _ in range(8):
            app.update_idletasks()
            app.update()
        app.weather = make_weather(day)
        app.weather["current"].update({"temp": 13.0, "feels": 12.0, "humidity": 65,
                                       "wind": 15.0, "gust": 28.0, "pressure": 1010,
                                       "code": 2, "is_day": True})
        app.alerts = [Alert(id="ui-1|52.520,13.405", title="Tornado Warning",
                            category="tornado", severity="extreme", source="Test",
                            headline="Take cover", place="Berlin", icon="tornado")]
        app.alerts[0].extra["place_key"] = "52.520,13.405"
        app.climate_key = app.settings.place_key(app.settings.place)
        place_key = app.climate_key
        app.place_data[place_key] = {
            "weather": app.weather, "air": air, "lightning": lightning_data,
            "space": space_data, "station": st_data,
        }
        app.settings.set("station", {"enabled": True, "source": "http://example.test/station"})
        app.station_data = st_data
        ok_pages = True
        for key in ("dashboard", "forecast", "outdoors", "health", "alerts", "places",
                    "plans", "settings", "changelog"):
            app.go_to(key, animate=False)
            app.update_idletasks()
            app.update()
            if key not in app.pages or "Page error" in (app.error_text or ""):
                ok_pages = False
        check("all new and changed pages build", ok_pages,
              [(k, getattr(app.pages.get(k), "winfo_exists", lambda: None)()) for k in app.pages])
        outdoors_page = app.pages.get("outdoors")
        check("outdoors page builds all eight cards",
              outdoors_page is not None and len(getattr(outdoors_page, "_cards", {})) == 8,
              sorted(getattr(outdoors_page, "_cards", {})))
        dash = app.pages.get("dashboard")
        check("dashboard has hazard timeline and station strip",
              dash is not None and hasattr(dash, "hazard") and hasattr(dash, "station_strip"))
        hazard = getattr(dash, "hazard", None)

        def hero_layout(widget):
            if widget is None:
                return [], False, [], 0, 0
            lines = []
            for item in widget.find_withtag("txt"):
                text = widget.itemcget(item, "text")
                bbox = widget.bbox(item)
                if text and bbox:
                    lines.append((text, tuple(bbox)))
            width, height = widget.winfo_width(), widget.winfo_height()
            inside = bool(lines) and all(b[0] >= 0 and b[1] >= 0 and b[2] <= width
                                         and b[3] <= height for _t, b in lines)
            overlaps = []
            for i in range(len(lines)):
                for j in range(i + 1, len(lines)):
                    a, b = lines[i][1], lines[j][1]
                    if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                        overlaps.append((lines[i][0], lines[j][0]))
            return lines, inside, overlaps, width, height

        def hero_clear_of_art(widget, lines):
            if widget is None:
                return False
            w = widget.winfo_width()
            art_x = w - int(min(290, w * 0.38)) - 12
            return all(b[2] <= art_x for t, b in lines if not t.startswith("Updated"))

        # Hero layout with snow, rain and yesterday lines at 100% text size.
        hero_weather = make_weather(day, high=6, low=-3, rain=0, prob=0, gust=55)
        hero_weather["current"].update({"temp": -1.0, "feels": -4.0, "code": 3, "is_day": True,
                                        "yesterday_temp": 1.0, "humidity": 80, "wind": 20.0,
                                        "wind_dir": 180, "pressure": 1020, "dew_point": -3.0})
        hero_weather["hourly"]["snow"] = [0.14 if 18 <= i < 24 else 0.0 for i in range(24)]
        hero_weather["daily"]["snow_sum"] = [0.8]
        saved_weather, saved_update = app.weather, app.last_update
        app.weather, app.last_update = hero_weather, time.time() - 125
        app.go_to("dashboard", animate=False)
        for _ in range(6):
            app.update_idletasks()
            app.update()
            time.sleep(0.02)
        hero = getattr(dash, "hero", None) if dash is not None else None
        if hero is not None:
            hero.update_idletasks()
        hero_lines, hero_inside, hero_overlaps, hero_w, hero_h = hero_layout(hero)
        hero_joined = " | ".join(t for t, _b in hero_lines)
        hero_clear = hero_clear_of_art(hero, hero_lines)
        check("dashboard hero keeps all lines inside and apart",
              hero_inside and not hero_overlaps and hero_clear and "Snow next 24 h" in hero_joined
              and "than yesterday" in hero_joined and hero_h >= 250,
              {"size": (hero_w, hero_h), "overlaps": hero_overlaps, "clear": hero_clear,
               "lines": hero_lines})
        check("hero yesterday line shows the correct Fahrenheit difference",
              hero is not None
              and hero._yesterday_note({"temp": 10.0, "yesterday_temp": 12.0}, "f")
              == "4° colder than yesterday",
              hero._yesterday_note({"temp": 10.0, "yesterday_temp": 12.0}, "f") if hero else "")
        # The art loop must keep running after refresh starts the temperature tween.
        t_before = getattr(getattr(hero, "state", None), "t", 0.0)
        coords_before = [hero.coords(i) for i in hero.find_withtag("scene")] if hero is not None else []
        end = time.time() + 0.75
        while time.time() < end:
            app.update_idletasks()
            app.update()
            time.sleep(0.015)
        t_after = getattr(getattr(hero, "state", None), "t", 0.0)
        coords_after = [hero.coords(i) for i in hero.find_withtag("scene")] if hero is not None else []
        check("dashboard weather art keeps animating after refresh",
              t_after > t_before + 0.25 and bool(coords_before) and coords_before != coords_after,
              (round(t_before, 2), round(t_after, 2), len(coords_before)))
        # A narrower number must not cover the unit label during the tween.
        app.settings.set("units.temp", "c")
        hero_weather["current"]["temp"] = 10.0
        dash.refresh_data()
        end = time.time() + 0.85
        while time.time() < end:
            app.update_idletasks()
            app.update()
            time.sleep(0.015)
        hero_weather["current"]["temp"] = 9.0
        dash.refresh_data()
        tween_overlap = 0
        tween_values = set()
        end = time.time() + 0.85
        while time.time() < end:
            app.update_idletasks()
            app.update()
            time.sleep(0.015)
            tb, ub = hero.bbox("temp"), hero.bbox("unit")
            if tb and ub:
                tween_overlap = max(tween_overlap, tb[2] - ub[0])
            tween_values.add(hero.itemcget("temp", "text"))
        check("dashboard temperature tween keeps the unit label clear",
              tween_overlap <= 0 and {"10", "9"} <= tween_values,
              (tween_overlap, sorted(tween_values)))
        app.weather, app.last_update = saved_weather, saved_update
        dash.refresh_data()

        def legend_texts(widget):
            out = []
            try:
                text = str(widget.cget("text"))
            except Exception:
                text = ""
            if text:
                out.append(text)
            for child in widget.winfo_children():
                out.extend(legend_texts(child))
            return out

        hazard_labels = []
        if hazard is not None:
            hazard.refresh_data()
            app.update_idletasks()
            app.update()
            hazard_labels = legend_texts(hazard.legend)
        check("hazard timeline shows a legend table with limits",
              hazard is not None and bool(hazard.legend.winfo_manager())
              and i18n.t("hazard.legend_title").upper() in hazard_labels
              and i18n.t("hazard.rain") in hazard_labels
              and i18n.t("outdoors.risk_low") in hazard_labels
              and i18n.t("hazard.legend_air") in hazard_labels
              and i18n.t("hazard.legend_cold", cold="-15°C") in " ".join(hazard_labels)
              and any("mm/h" in t for t in hazard_labels), hazard_labels)
        colors_ok = False
        if hazard is not None:
            hz = type(hazard)
            colors_ok = (hz._rain_color((0.15, None)) is None
                         and hz._rain_color((0.2, None)) == theme.ACCENT
                         and hz._rain_color((5.0, None)) == theme.SEVERE
                         and hz._rain_color((0.0, 50)) == theme.ACCENT
                         and hz._rain_color((2.0, 70)) == theme.WARN
                         and hz._temp_color(-15) == "#5AA9FF"
                         and hz._temp_color(-14) == theme.ACCENT
                         and hz._temp_color(34) is None
                         and hz._temp_color(35) == theme.SEVERE
                         and hz._temp_color(40) == theme.EXTREME
                         and hz._band_color(35, hz.BANDS["wind"]) == theme.ACCENT
                         and hz._band_color(100, hz.BANDS["wind"]) == theme.EXTREME
                         and hz._band_color(5, hz.BANDS["uv"]) is None
                         and hz._band_color(150, hz.BANDS["air"]) == theme.SEVERE
                         and hz._band_color(200, hz.BANDS["pollen"]) == theme.SEVERE)
        check("hazard legend limits match the timeline colors", colors_ok)
        unit_labels = []
        if hazard is not None:
            app.settings.set("units.temp", "f")
            app.settings.set("units.wind", "mph")
            hazard.refresh_data()
            app.update_idletasks()
            unit_labels = legend_texts(hazard.legend)
            app.settings.set("units.temp", "c")
            app.settings.set("units.wind", "kmh")
            hazard.refresh_data()
        check("hazard legend uses the chosen units",
              any("32°F" in t for t in unit_labels)
              and any("mph" in t for t in unit_labels), unit_labels)
        health = app.pages.get("health")
        check("health page has lightning, space and allergen controls",
              health is not None and hasattr(health, "lightning_value")
              and hasattr(health, "kp_value") and len(health.pollen_toggles) == 6)
        if health is not None:
            health._set_allergen("birch_pollen", False)
            check("allergen switch persists",
                  "birch_pollen" not in (app.settings.get("allergens") or []))
            health._set_allergen("birch_pollen", True)
        alerts_page = app.pages.get("alerts")
        check("alerts page renders checklist and evidence section",
              alerts_page is not None and len(alerts_page.cards) >= 2)
        if alerts_page is not None:
            check_key = app.alerts[0].signature() + "|0"
            alerts_page._save_check(check_key, True)
            check("checklist tick persists",
                  bool((app.settings.get("checklist_done") or {}).get(check_key)))
        places_page = app.pages.get("places")
        check("places page shows saved place card",
              places_page is not None and len(places_page.scroll.inner.winfo_children()) >= 1)
        plans_page = app.pages.get("plans")
        check("plans page has event form", plans_page is not None and hasattr(plans_page, "name_var"))
        from weather_monitor.ui.settings_view import Section
        settings_page = app.pages.get("settings")
        sections = [w for w in settings_page.scroll.inner.winfo_children()
                    if isinstance(w, Section)] if settings_page is not None else []
        check("settings page has 15 sections", len(sections) == 15, len(sections))

        # Settings location search and detect use the UI queue and keep results visible.
        from weather_monitor import api as api_mod
        from weather_monitor.ui.settings_view import ResultRow
        paris = {"name": "Paris", "admin1": "Ile-de-France", "country": "France",
                 "country_code": "FR", "lat": 48.8566, "lon": 2.3522,
                 "timezone": "Europe/Paris"}
        madrid = {"name": "Madrid", "admin1": "Madrid", "country": "Spain",
                  "country_code": "ES", "lat": 40.4168, "lon": -3.7038,
                  "timezone": "Europe/Madrid", "approximate": True}

        def wait_for(predicate, rounds=100):
            for _ in range(rounds):
                app.update()
                if predicate():
                    break
                time.sleep(0.02)
            app.update_idletasks()
            app.update()

        if settings_page is not None:
            with patch.object(api_mod, "geocode", return_value=[paris]):
                settings_page.search_var.set("par")
                settings_page.do_search()
                wait_for(lambda: any(isinstance(w, ResultRow)
                                     for w in settings_page.results_box.winfo_children()))
            rows = [w for w in settings_page.results_box.winfo_children()
                    if isinstance(w, ResultRow)]
            check("settings location search shows mapped result",
                  len(rows) == 1 and bool(rows[0].winfo_ismapped()),
                  [(w.winfo_ismapped(), w.winfo_reqheight()) for w in rows])
            import tkinter as tk
            name_label = None
            if rows:
                stack = list(rows[0].winfo_children())
                while stack:
                    widget = stack.pop()
                    if isinstance(widget, tk.Label) and widget.cget("text") == "Paris":
                        name_label = widget
                        break
                    stack.extend(widget.winfo_children())
            check("settings location result name is a child label", name_label is not None)
            if name_label is not None:
                app.update_idletasks()
                app.update()
                name_label.event_generate("<Button-1>", x=2, y=2)
                wait_for(lambda: app.settings.place.get("name") == "Paris")
            check("settings location name label click applies place",
                  app.settings.place.get("name") == "Paris", app.settings.place.get("name"))
            with patch.object(api_mod, "locate_by_ip", return_value=madrid):
                settings_page.detect()
                wait_for(lambda: app.settings.place.get("name") == "Madrid")
            check("settings detect applies place",
                  app.settings.place.get("name") == "Madrid", app.settings.place.get("name"))
            check("settings results box stays packed after detect",
                  bool(settings_page.results_box.winfo_manager()))
            with patch.object(api_mod, "geocode", return_value=[paris]):
                settings_page.search_var.set("par")
                settings_page.do_search()
                wait_for(lambda: any(isinstance(w, ResultRow) and w.winfo_ismapped()
                                     for w in settings_page.results_box.winfo_children()))
                time.sleep(0.08)
                app.update()
            rows = [w for w in settings_page.results_box.winfo_children()
                    if isinstance(w, ResultRow)]
            check("settings search works again after detect",
                  len(rows) == 1 and bool(rows[0].winfo_ismapped()),
                  [(w.winfo_ismapped(), w.winfo_reqheight()) for w in rows])
            if rows:
                app.update_idletasks()
                app.update()
                rows[0].event_generate("<Button-1>", x=4, y=4)
                wait_for(lambda: app.settings.place.get("name") == "Paris")
            check("settings location row click applies place",
                  app.settings.place.get("name") == "Paris", app.settings.place.get("name"))

        # Repeated shell rebuilds with settings open stop and recreate the tray.
        app.go_to("settings", animate=False)
        rebuild_ok = True
        for code, theme_name in (("de", "ocean"), ("en", "graphite"),
                                 ("de", "graphite"), ("en", "graphite")):
            app.set_language(code)
            app.apply_theme(theme_name)
            app.update_idletasks()
            app.update()
            page_now = app.pages.get("settings")
            if page_now is None or "Page error" in (app.error_text or ""):
                rebuild_ok = False
        check("settings survives theme and language rebuilds", rebuild_ok)

        # Color-blind toggle callback works while the radar page is not shown.
        app.settings.set("radar.zoom", 7)
        radar_cfg = dict(app.settings.get("radar", {}) or {})
        radar_cfg["colorblind"] = True
        app.settings.set("radar", radar_cfg)
        app._broadcast()
        check("color-blind setting saves", app.settings.get("radar.colorblind") is True)
        # Phone view sync through the app helper.
        app.settings.set("phone_view", {"enabled": True, "port": 9231})
        app._sync_phone_view()
        check("app starts the phone server",
              app.phone_server is not None and app.phone_server.is_running())
        app.settings.set("phone_view", {"enabled": False, "port": 9231})
        app._sync_phone_view()
        check("app stops the phone server", app.phone_server is None)

        # Hero layout and animation still fit at 150% text size.
        app.weather, app.last_update = hero_weather, time.time() - 125
        app.set_text_scale(1.5)
        app.go_to("dashboard", animate=False)
        for _ in range(8):
            app.update_idletasks()
            app.update()
            time.sleep(0.02)
        dash_big = app.pages.get("dashboard")
        big_hero = getattr(dash_big, "hero", None) if dash_big is not None else None
        if big_hero is not None:
            big_hero.update_idletasks()
        big_lines, big_inside, big_overlaps, big_w, big_h = hero_layout(big_hero)
        big_joined = " | ".join(t for t, _b in big_lines)
        big_clear = hero_clear_of_art(big_hero, big_lines)
        check("dashboard hero fits at 150% text scale",
              big_inside and not big_overlaps and big_clear and "Snow next 24 h" in big_joined
              and "than yesterday" in big_joined and big_h > 250,
              {"size": (big_w, big_h), "overlaps": big_overlaps, "clear": big_clear,
               "lines": big_lines})
        app.set_text_scale(1.0)
except Exception as exc:
    failures.append(f"UI smoke: {exc}")
    print("FAIL UI smoke:", repr(exc))
finally:
    if app is not None:
        try:
            app._closing = True
            app.on_close()
        except Exception:
            pass
    import shutil
    shutil.rmtree(BASE, ignore_errors=True)

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    sys.exit(1)
print("0 failures")
