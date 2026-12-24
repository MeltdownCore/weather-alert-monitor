"""Offline checks for the 1.5.5 work: translations, crash recovery, new feeds,
Outdoors coverage notes and native Windows toasts.

Run from the project root: python tools/check_next.py
No network, no real notifications and no Tk window are used.
"""
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from weather_monitor import (alert_text, alerts, crash, cyclones, devtools,  # noqa: E402
                             i18n, official, phoneview, snow, theme, toasts)
from weather_monitor.ui import outdoors_view  # noqa: E402

LANGS = ("es", "de", "fr", "pt", "it", "nl", "pl")
COUNT = {"checks": 0}

def ok(condition, message):
    COUNT["checks"] += 1
    if not condition:
        raise AssertionError(message)


def section(name):
    print(f"-- {name}")


# ---------------------------------------------------------------- translations
PHRASE_OK = {"settings.tone_status", "settings.tone_auto_line", "settings.tone_mode_line"}
_WORD = re.compile(r"[^\W\d_]{2,}")
UI_PAGES = ("weather_monitor/ui/welcome.py", "weather_monitor/ui/settings_view.py",
            "weather_monitor/ui/radar_view.py", "weather_monitor/ui/dashboard.py",
            "weather_monitor/ui/map_picker.py", "weather_monitor/ui/changelog_view.py",
            "weather_monitor/ui/outdoors_view.py")


def _looks_like_phrase(text):
    return len(_WORD.findall(re.sub(r"\{[^}]*\}", " ", text))) >= 2


def check_ui_translations():
    section("UI translations")
    strings = i18n._STRINGS
    en = strings["en"]
    placeholder = re.compile(r"\{[a-z_]+\}")
    for code in LANGS:
        table = strings[code]
        missing = [k for k in en if not table.get(k)]
        ok(not missing, f"{code}: missing UI keys {missing[:5]}")
        for key, value in en.items():
            ok(set(placeholder.findall(value)) == set(placeholder.findall(table[key])),
               f"{code}: placeholder mismatch in {key}")
        same = sorted(k for k, v in en.items() if table.get(k) == v)
        ok(len(same) <= 70, f"{code}: too many English strings left ({len(same)}): {same[:8]}")
        phrases = [k for k in same if k not in PHRASE_OK and not k.startswith("official.")
                   and _looks_like_phrase(en[k])]
        ok(not phrases, f"{code}: untranslated phrases left ({len(phrases)}): {phrases[:8]}")
        for key in en:
            if key.startswith(("cond.", "phone.")):
                ok(table[key] != en[key], f"{code}: {key} is still English")
        for key in ("hazard.no_data", "toast.open_alerts", "toast.open_radar", "toast.snooze",
                    "toast.test_title", "toast.test_body", "briefing.title", "briefing.body",
                    "briefing.speak", "snooze.title", "snooze.body", "travel.ended_title",
                    "travel.ended_back", "travel.ended_trip", "update.toast_title",
                    "update.toast_body", "outdoors.not_here", "outdoors.river_coverage",
                    "outdoors.tide_coverage", "outdoors.cyclone_coverage", "official.hko",
                    "official.inmet", "snow.brief_24h", "snow.brief_depth",
                    "settings.phone_note", "places.empty", "evidence.note"):
            ok(table[key] != en[key], f"{code}: {key} is still English")
        for key in ("welcome.skip", "welcome.continue", "settings.save_apply", "dash.loading",
                    "radar.how", "map.hint", "outdoors.source_snow", "theme.ember",
                    "tone.style_german", "automation.err_spaces", "sound.err_decode",
                    "dash.err_weather", "common.choose_sound_title"):
            ok(table[key] != en[key], f"{code}: {key} is still English")
    for rel in UI_PAGES:
        src = (ROOT / rel).read_text(encoding="utf-8")
        for key in set(re.findall(r'i18n\.t\(\s*"([a-z0-9_]+\.[a-z0-9_.]+)"', src)):
            ok(key in en, f"{rel}: i18n key {key} does not exist")
    print(f"   {len(en)} UI keys in 8 languages, placeholders match")

def check_conditions_and_phone():
    section("Condition names and phone page")
    ok(theme.condition_label(2) == "Partly cloudy" and theme.condition_label(None) == "Unknown",
       "English condition names changed")
    try:
        for code in LANGS:
            i18n.set_language(code)
            ok(theme.condition_label(2) != "Partly cloudy", f"{code}: condition not translated")
            ok(theme.condition_label(None) == i18n.t("cond.unknown"), f"{code}: unknown label")
    finally:
        i18n.set_language("en")
    snapshot = {"title": "Weather Alert Monitor", "place": "",
                "current": {"temp": "3 °C", "feels": "1 °C", "humidity": 80, "wind": "10 km/h",
                            "gust": "20 km/h"},
                "alerts": [], "places": []}
    try:
        i18n.set_language("de")
        page = phoneview._render_page(snapshot)
        for needle in ('lang="de"', "Keine aktiven Warnungen.", "Gespeicherte Orte",
                       "Gefühlt 1 °C", "Böen 20 km/h", "Lokale Nur-Lese-Ansicht",
                       "No active weather alerts."):
            if needle == "No active weather alerts.":
                ok(needle not in page, "German phone page still has English text")
            else:
                ok(needle in page, f"German phone page missing {needle!r}")
    finally:
        i18n.set_language("en")
    page_en = phoneview._render_page({**snapshot, "place": "Berlin",
                                      "places": [{"name": "Berlin", "temp": "5 °C", "alerts": 2}]})
    for needle in ('lang="en"', ">Active alerts<", ">Saved places<", "No active weather alerts.",
                   "2 alerts", "Read-only local view"):
        ok(needle in page_en, f"English phone page missing {needle!r}")
    for name, rel in (("app.py", "weather_monitor/app.py"), ("mini.py", "weather_monitor/mini.py"),
                      ("dashboard.py", "weather_monitor/ui/dashboard.py")):
        src = (ROOT / rel).read_text(encoding="utf-8")
        ok("theme.condition_label(" in src, f"{name} does not localize the condition text")
    outdoors_src = (ROOT / "weather_monitor/ui/outdoors_view.py").read_text(encoding="utf-8")
    for literal in ('"radius km"', '"rise m/6 h"', '"Low kWh"', '"Home station + Open-Meteo conditions"'):
        ok(literal not in outdoors_src, f"outdoors view still has literal {literal}")


def check_toast_text():
    section("Toast text")
    try:
        i18n.set_language("es")
        xml = toasts._actions_xml("wam://ack?ids=x")
        ok("Abrir alertas" in xml and "Open alerts" not in xml, "toast actions not translated")
        ok("wam://ack?ids=x" in xml, "ack button missing")
        ok(i18n.t("alerts.acknowledge") in xml, "ack label not translated")
        i18n.set_language("de")
        full = toasts._toast_xml("Titel", "Text", "wam://alerts", "long", actions=True,
                                 ack_link="wam://ack?ids=y")
        ok("Warnungen öffnen" in full and "<toast" in full, "toast XML not localized")
        saved = toasts.show_toast
        seen = {}
        toasts.show_toast = lambda title, body, **kw: seen.update(title=title, body=body) or True
        try:
            toasts.show_test_toast()
        finally:
            toasts.show_toast = saved
        ok(seen.get("title") == i18n.t("toast.test_title"), "test toast title not localized")
        ok(seen.get("body") == i18n.t("toast.test_body"), "test toast body not localized")
    finally:
        i18n.set_language("en")


def check_alert_catalogs():
    section("Alert text catalogs")
    import check_alert_lang
    for code in LANGS:
        errors = check_alert_lang.check(code)
        ok(not errors, f"alert_lang_{code}: {errors[:3]}")
    ok(len(alert_text.EN_KEYS) >= 300, "catalog too small")
    ok(len(alert_text.EN_KEYS) == len(set(alert_text.EN_KEYS)), "duplicate keys in EN_KEYS")

    samples = [
        "Severe storms possible from 18:00",
        "Forecast model shows thunderstorm activity with wind gusts near 95 km/h and rain of about 22.5 mm in an hour.",
        "Move indoors and stay away from windows. Delay outdoor plans. Expect lightning, heavy rain and sudden strong wind.",
        "Snowfall up to 5 cm · blowing snow gusts 60 km/h",
        "Grass pollen is high",
        "Grass pollen 120 with thunderstorms from 18:00",
        "2026-12-25: high temperature rose from 10°C to 16°C",
        "The forecast for 2026-12-25 changed since the last check. Rain chance: 20% to 60%.",
        "Tropical Storm Ana: 230 km away · winds 85 km/h",
        "Tropical Storm Ana from NOAA NHC. pressure 990 hPa. moving N at 20 km/h. now 230 km from the place.",
        "NOAA river gauge 012345 near Cedar River (12 km) reports or forecasts minor flooding. The minor flood stage is 3.00 m. Forecast stage: 3.80 m. River levels can change quickly.",
        "1 lightning flash detected near the place in the last 60 minutes. The nearest is 5.2 km NNE. The last strike was about 3 minutes ago.",
        "NOAA SWPC reports: G2 conditions observed. Radio, GPS and aurora conditions can change during this event.",
        "PM2.5 48 µg/m³ · limit 25 µg/m³ · Some Fire (80 km)",
    ]
    official_text = "Tornado Warning in effect until 9 PM. Take shelter now."
    try:
        for code in LANGS:
            i18n.set_language(code)
            for text in samples:
                out = alert_text.localize(text)
                ok(out != text, f"{code}: sample stays English: {text[:50]}")
            ok(alert_text.localize(official_text) == official_text,
               f"{code}: official text must stay unchanged")
        i18n.set_language("pl")
        ok(alert_text.localize("Feels like 41°C").startswith("Temperatura"), "pl template missing")
        i18n.set_language("en")
        ok(alert_text.localize("Feels like 41°C") == "Feels like 41°C", "English must not change")
    finally:
        i18n.set_language("en")

    health = alerts.derive_health_alerts({"current": {"us_aqi": 230, "time": "2026-12-24T12:00"}})
    ok(health and health[0].title == "Air quality: very unhealthy", "health alert fixture broke")
    ok(health[0].derived, "health alert must be derived")
    for code in LANGS:
        view = alert_text.localized(health[0], code)
        ok(view.title != health[0].title, f"{code}: health title not translated")
        ok(view.description != health[0].description, f"{code}: health text not translated")
        ok(view.id == health[0].id and view.signature() == health[0].signature(),
           f"{code}: display copy must keep the ID and signature")
        ok(view.source != health[0].source, f"{code}: source label not translated")
    ok(health[0].title == "Air quality: very unhealthy", "original alert changed")

    tide = ("NOAA tide station St. Petersburg predicts a high tide above the local "
            "Mean Higher High Water level.")
    river_desc = ("NOAA river gauge 1 near Mississippi River at St. Louis (12 km) reports "
                  "or forecasts minor flooding. The minor flood stage is 3.00 m. "
                  "River levels can change quickly.")
    river_head = "Mississippi River at St. Louis at 10.50 m (minor flooding)"
    for code in LANGS:
        i18n.set_language(code)
        ok(alert_text.localize(tide) != tide, f"{code}: St. Petersburg broke the tide sentence")
        local_desc = alert_text.localize(river_desc)
        ok(local_desc != river_desc and "St. Louis" in local_desc,
           f"{code}: St. Louis broke the river description")
        local_head = alert_text.localize(river_head)
        ok(local_head != river_head and "St. Louis" in local_head,
           f"{code}: St. Louis broke the river headline")
    i18n.set_language("en")

    storm = alerts.Alert(
        id="nhc-test", title="Tropical Storm Ana", category="hurricane", severity="severe",
        source="NOAA NHC", headline="Tropical Storm Ana: 230 km away · winds 85 km/h",
        description="Tropical Storm Ana from NOAA NHC. pressure 990 hPa.",
        instruction="Follow NOAA NHC advisories and local emergency orders.", derived=True)
    for code in LANGS:
        view = alert_text.localized(storm, code)
        ok(view.title != storm.title and view.title.endswith(" Ana"),
           f"{code}: cyclone title not translated: {view.title!r}")
        ok(view.headline != storm.headline, f"{code}: cyclone headline not translated")
    ok(storm.title == "Tropical Storm Ana", "stored cyclone title changed")

    official_alert = alerts.from_plain_alert({
        "title": "Tornado Warning", "headline": "Take shelter", "description": "Official text",
        "severity": "extreme", "category": "tornado", "source": "National Weather Service",
        "derived": False,
    })
    for code in LANGS:
        ok(alert_text.localized(official_alert, code) is official_alert,
           f"{code}: official alert must not be localized")

    derived = alerts._mk("High Wind Warning", "wind", "severe", "Damaging gusts near 105 km/h",
                         "Wind gusts may reach 105 km/h around 14:00. Loose objects can be thrown and branches can break.",
                         "Secure loose items outside. Avoid trees and scaffolding. Delay high-sided vehicle trips.")
    view = alert_text.localized(derived, "de")
    ok(view.title != derived.title and view.headline != derived.headline
       and view.instruction != derived.instruction, "derived alert not fully translated")
    ok(derived.title == "High Wind Warning" and derived.headline == "Damaging gusts near 105 km/h",
       "stored English text changed")
    ok(view.signature() == derived.signature(), "signature changed")


def check_ui_sources():
    section("Display call sites and snow text")
    view_src = (ROOT / "weather_monitor/ui/alerts_view.py").read_text(encoding="utf-8")
    ok("alert_text.localized(alert)" in view_src, "AlertCard does not localize")
    ok(view_src.count("alert_text.localize(") >= 3, "history rows are not localized")
    app_src = (ROOT / "weather_monitor/app.py").read_text(encoding="utf-8")
    for needle in ("alerts = [alert_text.localized(alert) for alert in alerts]",
                   "top = alert_text.localized(alerts[0])",
                   "view = alert_text.localized(a)"):
        ok(needle in app_src, f"app.py missing: {needle}")
    for needle in ('i18n.t("briefing.title")', 'i18n.t("snooze.title")',
                   'i18n.t("travel.ended_title")', 'i18n.t("update.toast_title")'):
        ok(needle in app_src, f"app.py missing: {needle}")
    ok('"Daily weather briefing"' not in app_src and '"Alerts snoozed"' not in app_src
       and '"Travel mode ended"' not in app_src and '"Update available"' not in app_src,
       "hard-coded English notification left in app.py")
    overlay_src = (ROOT / "weather_monitor/ui/overlay.py").read_text(encoding="utf-8")
    ok("alert_text.localized(alert)" in overlay_src and "click to open" not in overlay_src,
       "overlay not localized")
    mini_src = (ROOT / "weather_monitor/mini.py").read_text(encoding="utf-8")
    ok("alert_text.localize(top.title)" in mini_src, "mini strip not localized")
    snow_src = (ROOT / "weather_monitor/snow.py").read_text(encoding="utf-8")
    ok('i18n.t("snow.brief_24h"' in snow_src, "snow brief text not localized")
    text = snow.brief_text({"hourly": {"time": ["2026-12-24T00"], "snow": [1.0]},
                            "current": {"temp": -2, "snow": 3}})
    try:
        i18n.set_language("fr")
        fr = snow.brief_text({"hourly": {"time": ["2026-12-24T00"], "snow": [1.0]},
                              "current": {"temp": -2, "snow": 3}})
        i18n.set_language("en")
        ok("Neige" in fr and "Snow next 24 h" in text, f"snow brief text not localized: {fr!r}")
    finally:
        i18n.set_language("en")


# ---------------------------------------------------------------- crash recovery
def check_crash():
    section("Crash logging and restart limit")
    ok(hasattr(crash, "MAX_RESTARTS") and crash.MAX_RESTARTS == 3, "restart limit changed")
    ok(hasattr(crash, "WINDOW_SECONDS") and crash.WINDOW_SECONDS >= 60, "restart window missing")
    tmp = Path(tempfile.mkdtemp(prefix="wam-crash-"))
    try:
        state = tmp / "crash_restarts.json"
        ok(crash.allow_restart(state, now=1000.0), "first restart refused")
        ok(crash.allow_restart(state, now=1001.0), "second restart refused")
        ok(crash.allow_restart(state, now=1002.0), "third restart refused")
        ok(not crash.allow_restart(state, now=1003.0), "fourth restart must be refused")
        ok(not crash.allow_restart(state, now=1000.0 + 500.0), "restart inside the window allowed")
        ok(crash.allow_restart(state, now=1000.0 + 601.0), "restart after the window refused")
        state.write_text("{broken", encoding="utf-8")
        ok(crash.allow_restart(state, now=5000.0), "broken state file must not block restart")
        ok("crash_restarts.json" in str(crash.restart_state_path()), "state path changed")

        calls = []
        saved = (crash.log_exception, crash.allow_restart, crash.spawn_restart,
                 crash.diagnostics.log)
        crash.log_exception = lambda *a, **k: calls.append(("log", a[0]))
        crash.spawn_restart = lambda: calls.append(("spawn",)) or True
        crash.diagnostics.log = lambda *a, **k: calls.append(("diag", a[0]))
        try:
            crash.allow_restart = lambda: False
            ok(crash.handle_fatal(RuntimeError("boom")) is False, "blocked restart returned True")
            ok(("log", "crash") in calls and ("spawn",) not in calls, "fatal error not logged")
            crash.allow_restart = lambda: True
            ok(crash.handle_fatal(RuntimeError("boom")) is True, "allowed restart returned False")
            ok(("spawn",) in calls, "restart not started")
        finally:
            (crash.log_exception, crash.allow_restart, crash.spawn_restart,
             crash.diagnostics.log) = saved

        # The full traceback must reach a file (diagnostics.log cuts fields at 300).
        saved_log = crash.diagnostics.log
        crash.diagnostics.log = lambda *a, **k: None
        try:
            trace_file = tmp / "logs" / "crash.log"

            def _deep(level):
                if level <= 0:
                    raise ValueError("boom trace")
                _deep(level - 1)

            try:
                _deep(6)
            except ValueError as exc:
                crash.log_exception("crash", ValueError, exc, exc.__traceback__,
                                    trace_path=trace_file)
            content = trace_file.read_text(encoding="utf-8")
            lines = [line for line in content.splitlines() if line.strip()]
            ok("Traceback (most recent call last)" in content and len(content) > 300
               and lines[-1] == "ValueError: boom trace",
               f"crash trace truncated: {len(content)} chars, last={lines[-1] if lines else ''!r}")
            ok("_deep" in content, "crash trace has no failing frame")
        finally:
            crash.diagnostics.log = saved_log
        ok(str(crash.crash_log_path()).endswith(os.path.join("logs", "crash.log")),
           "crash log path wrong")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    for needle in ("crash.on_sys_exception", "crash.on_thread_exception",
                   "crash.on_tk_error", "crash.handle_fatal"):
        ok(needle in main_src, f"main.py missing {needle}")
    from weather_monitor import commands
    ok(callable(getattr(commands, "release_single_instance", None)),
       "commands.release_single_instance missing")
    commands.release_single_instance()
    ok(inspect.isfunction(crash.spawn_restart), "spawn_restart missing")


# ---------------------------------------------------------------- official feeds
HKO_PAGE = "https://data.gov.hk/en-data/dataset/hk-hko-rss-weather-warning-information"
HKO_SAMPLE = {"details": [
    {"warningStatementCode": "WRAIN", "subtype": "WRAINB",
     "contents": ["Black Rainstorm Warning issued.", "Stay indoors."],
     "updateTime": "2026-12-24T14:00:00+08:00"},
    {"warningStatementCode": "WTCSGNL", "subtype": "TC8NE",
     "contents": ["No. 8 NE signal issued."], "updateTime": "2026-12-24T14:05:00+08:00"},
]}
POLY = json.dumps({"type": "Polygon", "coordinates": [
    [[-47.0, -24.0], [-46.0, -24.0], [-46.0, -23.0], [-47.0, -23.0], [-47.0, -24.0]]]})
FAR_POLY = json.dumps({"type": "Polygon", "coordinates": [
    [[-44.0, -10.0], [-43.0, -10.0], [-43.0, -9.0], [-44.0, -9.0], [-44.0, -10.0]]]})
INMET_SAMPLE = {"hoje": [
    {"id": 1, "id_aviso": "A1", "id_sequencia": 1, "codigo": "urn:inmet:aviso:2026:A1",
     "data_inicio": "2026-12-24T00:00:00.000Z", "hora_inicio": "08:27",
     "data_fim": "2026-12-25T00:00:00.000Z", "hora_fim": "23:59", "poligono": POLY,
     "estados": "SP", "encerrado": False, "descricao": "Chuvas Intensas",
     "severidade": "Perigo", "riscos": ["Alagamentos", "Deslizamentos"],
     "instrucoes": ["Evite areas de risco."]},
    {"id": 2, "id_aviso": "A2", "id_sequencia": 1, "codigo": "urn:inmet:aviso:2026:A2",
     "data_inicio": "2026-12-24T00:00:00.000Z", "hora_inicio": "08:27",
     "data_fim": "2026-12-25T00:00:00.000Z", "hora_fim": "23:59", "poligono": FAR_POLY,
     "estados": "BA", "encerrado": False, "descricao": "Onda de Calor",
     "severidade": "Grande Perigo", "riscos": ["Risco a saude"], "instrucoes": []},
    {"id": 3, "id_aviso": "A3", "id_sequencia": 1, "codigo": "urn:inmet:aviso:2026:A3",
     "data_inicio": "2026-12-24T00:00:00.000Z", "hora_inicio": "08:27",
     "data_fim": "2026-12-25T00:00:00.000Z", "hora_fim": "23:59", "poligono": POLY,
     "estados": "SP", "encerrado": True, "descricao": "Tempestade",
     "severidade": "Perigo Potencial", "riscos": [], "instrucoes": []},
], "futuro": [
    {"id": 4, "id_aviso": "A4", "id_sequencia": 2, "codigo": "urn:inmet:aviso:2026:A4",
     "data_inicio": "2026-12-26T00:00:00.000Z", "hora_inicio": "00:00",
     "data_fim": "2026-12-27T00:00:00.000Z", "hora_fim": "23:59", "poligono": POLY,
     "estados": "SP", "encerrado": False, "descricao": "Baixa Umidade",
     "severidade": "Perigo Potencial", "riscos": ["Baixa umidade"], "instrucoes": []},
]}
HK_PLACE = {"lat": 22.32, "lon": 114.17, "country_code": "HK", "name": "Hong Kong"}
BR_PLACE = {"lat": -23.55, "lon": -46.63, "country_code": "BR", "name": "Sao Paulo"}
US_PLACE = {"lat": 40.7, "lon": -74.0, "country_code": "US", "name": "New York"}
JP_PLACE = {"lat": 35.68, "lon": 139.69, "country_code": "JP", "name": "Tokyo"}


def _reset_caches():
    official._HKO_CACHE.update({"time": 0.0, "details": [], "error": ""})
    official._INMET_CACHE.update({"time": 0.0, "rows": [], "error": ""})


def check_feeds():
    section("Official feeds: Hong Kong Observatory and INMET Brazil")
    feeds = {feed["id"]: feed for feed in official.FEEDS}
    ok("hko" in feeds and feeds["hko"]["countries"] == ("HK",), "HKO feed entry missing")
    ok("inmet" in feeds and feeds["inmet"]["countries"] == ("BR",), "INMET feed entry missing")
    ok(official.coverage(HK_PLACE)["feed_ids"] == ["hko"], "HK coverage wrong")
    ok(official.coverage(BR_PLACE)["feed_ids"] == ["inmet"], "BR coverage wrong")
    ok(official.coverage(JP_PLACE)["official"] is False, "Japan must stay without a feed")
    ok(official.HKO_URL.startswith("https://data.weather.gov.hk/"), "HKO URL changed")
    ok(official.INMET_URL.startswith("https://apiprevmet3.inmet.gov.br/"), "INMET URL changed")

    saved_json = official.api.get_json
    calls = []
    try:
        def fake_get_json(url, timeout=20, retries=2):
            calls.append(url)
            if url == official.HKO_URL:
                return HKO_SAMPLE
            if url == official.INMET_URL:
                return INMET_SAMPLE
            raise AssertionError(f"unexpected URL {url}")

        official.api.get_json = fake_get_json
        _reset_caches()
        raw_hk = official.fetch_hko(HK_PLACE)
        ok(len(raw_hk) == 2, f"HKO rows: {len(raw_hk)}")
        ok(calls == [official.HKO_URL], "HKO should do one request")
        ok(official.fetch_hko(HK_PLACE) == raw_hk and len(calls) == 1, "HKO cache not used")
        rain = raw_hk[0]
        ok(rain["feed"] == "hko" and rain["event"] == "Black Rainstorm Warning"
           and rain["category"] == "rain" and rain["severity"] == "extreme",
           f"HKO rain mapping wrong: {rain}")
        ok(rain["description"] == "Black Rainstorm Warning issued. Stay indoors.",
           "HKO description join wrong")
        ok(rain["link"] == HKO_PAGE and rain["sender"] == "Hong Kong Observatory",
           "HKO link or sender wrong")
        ok(rain["onset"] == "2026-12-24T14:00:00+08:00" and rain["area"] == "Hong Kong",
           "HKO onset or area wrong")
        ok(rain["id"].startswith("hko-WRAIN-WRAINB-"), "HKO id not stable")
        tc = raw_hk[1]
        ok(tc["category"] == "hurricane" and tc["severity"] == "severe"
           and tc["event"] == "Tropical Cyclone Warning Signal No. 8 NE",
           f"HKO TC8NE mapping wrong: {tc}")
        ok(official._hko_warning("WTS", "WTS")[1:] == ("thunderstorm", "moderate"), "WTS mapping")
        ok(official._hko_warning("WHOT", "")[1] == "heat", "WHOT mapping")
        ok(official._hko_warning("WCOLD", "")[1] == "cold", "WCOLD mapping")
        ok(official._hko_warning("WMSGNL", "")[1] == "wind", "WMSGNL mapping")
        ok(official._hko_warning("WTMW", "")[1:] == ("tsunami", "extreme"), "WTMW mapping")
        ok(official._hko_warning("WXXX", "")[0] == "WXXX", "unknown HKO code fallback")
        before = len(calls)
        ok(official.fetch_hko(US_PLACE) == [] and len(calls) == before,
           "non-HK place must not call the HKO feed")

        _reset_caches()
        calls.clear()
        raw_br = official.fetch_inmet(BR_PLACE)
        ok(len(raw_br) == 2, f"INMET rows for Sao Paulo: {len(raw_br)}")
        ok(official.fetch_inmet(BR_PLACE) == raw_br and len(calls) == 1,
           "INMET cache not used")
        first = raw_br[0]
        ok(first["feed"] == "inmet" and first["event"] == "Chuvas Intensas"
           and first["category"] == "rain" and first["severity"] == "severe",
           f"INMET mapping wrong: {first}")
        ok(first["headline"] == "Alagamentos" and "Deslizamentos" in first["description"],
           "INMET risks wrong")
        ok(first["instruction"] == "Evite areas de risco.", "INMET instruction wrong")
        ok(first["onset"] == "2026-12-24T08:27" and first["ends"] == "2026-12-25T23:59",
           f"INMET times wrong: {first['onset']} {first['ends']}")
        ok(first["area"] == "SP" and first["link"] == official.INMET_PAGE_URL,
           "INMET area or link wrong")
        ok(first["id"] == "inmet-urn:inmet:aviso:2026:A1", "INMET id wrong")
        future = raw_br[1]
        ok(future["category"] == "other" and future["severity"] == "moderate"
           and future["onset"].startswith("2026-12-26"), "INMET future row wrong")
        ok(all("A2" not in row["id"] and "A3" not in row["id"] for row in raw_br),
           "INMET must skip far and closed warnings")
        ok(official._inmet_severity("Grande Perigo") == "extreme", "INMET extreme")
        ok(official._inmet_severity("Perigo") == "severe", "INMET severe")
        ok(official._inmet_severity("Perigo Potencial") == "moderate", "INMET moderate")
        ok(official._inmet_category("Onda de Calor") == "heat", "INMET heat")
        ok(official._inmet_category("Baixa Umidade") == "other", "INMET humidity")
        ok(official._inmet_category("Tempestade") == "thunderstorm", "INMET storm")
        ok(official._inmet_category("Vendaval") == "wind", "INMET wind")
        before = len(calls)
        ok(official.fetch_inmet(US_PLACE) == [] and len(calls) == before,
           "non-BR place must not call the INMET feed")

        # fetch_for_place must route HK and BR to the new feeds.
        _reset_caches()
        calls.clear()
        routed_hk = official.fetch_for_place(HK_PLACE)
        ok(len(routed_hk) == 2 and all(r["feed"] == "hko" for r in routed_hk),
           f"fetch_for_place HK: {[r.get('feed') for r in routed_hk]}")
        routed_br = official.fetch_for_place(BR_PLACE)
        ok(len(routed_br) == 2 and all(r["feed"] == "inmet" for r in routed_br),
           f"fetch_for_place BR: {[r.get('feed') for r in routed_br]}")

        # build_alerts converts the raw rows into official alerts.
        built = alerts.build_alerts(None, HK_PLACE, regional=raw_hk)
        hk_alerts = [a for a in built if a.source == "Hong Kong Observatory"]
        ok(len(hk_alerts) == 2, f"HK alerts in build_alerts: {len(hk_alerts)}")
        ok(all(a.derived is False for a in hk_alerts), "official alerts marked derived")
        ok(hk_alerts[0].link == HKO_PAGE and hk_alerts[0].severity == "extreme",
           "HKO alert fields wrong")
        built_br = alerts.build_alerts(None, BR_PLACE, regional=raw_br)
        br_alerts = [a for a in built_br if a.source == "INMET (Brazil)"]
        ok(len(br_alerts) == 2, f"BR alerts in build_alerts: {len(br_alerts)}")
        ok(br_alerts[0].title == "Chuvas Intensas" and br_alerts[0].derived is False
           and br_alerts[0].link == official.INMET_PAGE_URL, "INMET alert fields wrong")

        # Feed failures must be reported, not raised.
        _reset_caches()

        def broken(url, timeout=20, retries=2):
            raise RuntimeError("offline")

        official.api.get_json = broken
        ok(official.fetch_hko(HK_PLACE) == [], "HKO failure must return no rows")
        ok("Hong Kong Observatory" in official.coverage(HK_PLACE)["error"],
           "HKO feed error not reported")
        ok(official.fetch_inmet(BR_PLACE) == [], "INMET failure must return no rows")
        ok("INMET" in official.coverage(BR_PLACE)["error"], "INMET feed error not reported")
    finally:
        official.api.get_json = saved_json
        _reset_caches()


# ---------------------------------------------------------------- Outdoors coverage
def check_outdoors_coverage():
    section("Outdoors coverage outside US / NHC areas")
    ok(cyclones.in_coverage(25.76, -80.19), "Miami must be in NHC coverage")
    ok(cyclones.in_coverage(19.4, -99.1), "Mexico City must be in NHC coverage")
    ok(cyclones.in_coverage(18.5, -66.1), "San Juan must be in NHC coverage")
    for lat, lon, name in ((35.68, 139.69, "Tokyo"), (51.5, -0.12, "London"),
                           (-23.55, -46.63, "Sao Paulo"), (-33.87, 151.2, "Sydney"),
                           (22.32, 114.17, "Hong Kong"), (28.6, 77.2, "Delhi")):
        ok(not cyclones.in_coverage(lat, lon), f"{name} must be outside NHC coverage")
    ok(not cyclones.in_coverage("x", 1), "bad coordinates must be outside coverage")

    saved = cyclones._raw_storms

    def must_not_fetch():
        raise AssertionError("outside coverage must not use the network")

    try:
        cyclones._raw_storms = must_not_fetch
        data = cyclones.fetch_cyclones(35.68, 139.69)
        ok(data["covered"] is False and data["storms"] == [] and data["available"] is True
           and data["error"] == "", f"Tokyo cyclone state wrong: {data}")
        cyclones._raw_storms = lambda: []
        data = cyclones.fetch_cyclones(25.76, -80.19)
        ok(data["covered"] is True and data["available"] is True
           and data["storms"] == [], f"Miami cyclone state wrong: {data}")
        bad = cyclones.fetch_cyclones("x", None)
        ok(bad["available"] is False and bad["covered"] is False, "bad coordinates state wrong")
    finally:
        cyclones._raw_storms = saved

    view_src = (ROOT / "weather_monitor/ui/outdoors_view.py").read_text(encoding="utf-8")
    for key in ("outdoors.not_here", "outdoors.river_coverage", "outdoors.tide_coverage",
                "outdoors.cyclone_coverage"):
        ok(f'"{key}"' in view_src, f"outdoors view missing {key}")
    ok(view_src.count("outdoors.not_here") >= 3, "river, tides and cyclones need the chip note")
    ok('data.get("covered") is False' in view_src, "covered flag not checked")
    ok(hasattr(outdoors_view, "OutdoorsPage"), "OutdoorsPage missing")
    reader = (ROOT / "weather_monitor/river.py").read_text(encoding="utf-8")
    tides_src = (ROOT / "weather_monitor/tides.py").read_text(encoding="utf-8")
    ok('"covered": False' in reader, "river fetch does not mark coverage")
    ok('"covered"' in tides_src, "tides fetch does not mark coverage")


# ---------------------------------------------------------------- native toasts
class _FakeDoc:
    def __init__(self):
        self.xml = ""

    def load_xml(self, xml):
        if "<toast" not in xml:
            raise ValueError("not toast xml")
        self.xml = xml


class _FakeToast:
    def __init__(self, doc):
        self.doc = doc
        self.suppress_popup = False


class _FakeNotifier:
    def __init__(self, setting):
        self.setting = setting
        self.shown = []

    def show(self, toast):
        self.shown.append(toast)


class _FakeManager:
    setting = 0
    calls = []
    notifiers = []

    @classmethod
    def create_toast_notifier(cls, app_id):
        cls.calls.append(app_id)
        cls.notifiers.append(_FakeNotifier(cls.setting))
        return cls.notifiers[-1]


def check_toasts():
    section("Native Windows toasts")
    filled = toasts._ACTIONS.format(open_alerts="A", open_radar="R", snooze="S")
    ok("wam://alerts" in filled and "wam://radar" in filled and "wam://snooze" in filled,
       "toast action template lost its links")
    ok("wam://alerts" in toasts._actions_xml("wam://ack?ids=x"), "actions lost")
    saved = (toasts._WINRT, toasts._run_powershell)
    ps_calls = []
    try:
        toasts._WINRT = (_FakeDoc, _FakeToast, _FakeManager)
        toasts._run_powershell = lambda script: ps_calls.append(script) or (True, "ps")
        _FakeManager.setting = 0
        _FakeManager.calls.clear()
        _FakeManager.notifiers.clear()
        ok_xml = toasts._toast_xml("Storm & <wind>", "Body", "wam://alerts", "long",
                                   actions=True, ack_link="wam://ack?ids=x")
        ok("&amp;" in ok_xml and "&lt;wind&gt;" in ok_xml, "toast XML is not escaped")
        ok_ = toasts._show("WeatherAlertMonitor.Desktop", "Storm & <wind>", "Body",
                           "wam://alerts", "long", actions=True, ack_link="wam://ack?ids=x")
        ok(ok_ == (True, "WAM-TOAST-OK native"), f"native path result: {ok_}")
        ok(not ps_calls, "PowerShell must not run when the native path works")
        ok(_FakeManager.calls == ["WeatherAlertMonitor.Desktop"], "app id not passed")
        shown = _FakeManager.notifiers[-1].shown
        ok(len(shown) == 1, "toast not shown")
        xml = shown[0].doc.xml
        for needle in ("Storm &amp; &lt;wind&gt;", "wam://alerts", "wam://ack?ids=x",
                       "<actions>", "Open alerts"):
            ok(needle in xml, f"toast XML missing {needle}")
        ok(shown[0].suppress_popup is False, "suppress_popup must be off by default")
        ok(toasts._show_native("App", xml, suppress_popup=True)[0] is True,
           "quiet native check failed")
        ok(_FakeManager.notifiers[-1].shown[-1].suppress_popup is True,
           "suppress_popup not set")

        # Notifications disabled for the app: native path refuses, PowerShell runs.
        _FakeManager.setting = 2
        ok_ps = toasts._show("App", "Title", "Body", "wam://alerts", "long")
        ok(ok_ps == (True, "ps") and len(ps_calls) == 1, "fallback did not run")
        script = ps_calls[0]
        ok("@XML@" not in script and "<toast" in script and "Title" in script,
           "PowerShell script not filled")
        ok("ExecutionPolicy" not in script and "EncodedCommand" not in script,
           "PowerShell script uses a blocked option")

        # winrt not installed: same PowerShell fallback.
        toasts._WINRT = False
        _FakeManager.setting = 0
        ok_ps2 = toasts._show("App", "Title", "Body", "wam://alerts", "long")
        ok(ok_ps2 == (True, "ps") and len(ps_calls) == 2, "winrt-less fallback did not run")

        # A broken native call must fall back, not raise.
        class _BoomManager:
            @classmethod
            def create_toast_notifier(cls, app_id):
                raise OSError("Element not found")

        toasts._WINRT = (_FakeDoc, _FakeToast, _BoomManager)
        ok_ps3 = toasts._show("WeatherAlertMonitor.Desktop", "Title", "Body",
                              "wam://alerts", "long")
        ok(ok_ps3 == (True, "ps") and len(ps_calls) == 3, "native error must fall back")
        ok(toasts._show_native("App", "not xml")[0] is False, "bad XML must be refused")
    finally:
        toasts._WINRT, toasts._run_powershell = saved

    # The developer copy still replaces the actions and wraps _show.
    ok("{" not in devtools._DEV_ACTIONS and "wamdev://alerts" in devtools._DEV_ACTIONS,
       "dev toast actions wrong")
    params = list(inspect.signature(devtools._dev_show).parameters)
    ok(params[:6] == ["app_id", "title", "body", "link", "duration", "actions"],
       f"dev _show wrapper signature changed: {params}")


# ---------------------------------------------------------------- packaging and docs
def check_packaging():
    section("Build files and docs")
    spec = (ROOT / "WeatherAlertMonitor.spec").read_text(encoding="utf-8")
    ok("winrt.windows.ui.notifications" in spec and "winrt.windows.data.xml.dom" in spec,
       "spec is missing winrt hidden imports")
    ok('"winrt._winrt"' in spec or '"winrt.runtime"' in spec, "spec must include the winrt runtime")
    for code in LANGS:
        ok(f'"weather_monitor.alert_lang_{code}"' in spec,
           f"spec is missing weather_monitor.alert_lang_{code}")
    winrt_pkgs = ("winrt-runtime", "winrt-Windows.UI.Notifications",
                  "winrt-Windows.Data.Xml.Dom", "winrt-Windows.Foundation",
                  "winrt-Windows.Foundation.Collections")
    for name in ("build.ps1", ".github/workflows/release.yml", "README.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        for pkg in winrt_pkgs:
            ok(pkg in text, f"{name} missing {pkg}")
    checks = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    for name, text in (("checks.yml", checks), ("release.yml", release)):
        for tool in ("tools/check_next.py", "tools/check_alert_lang.py"):
            ok(tool in text, f"{name} missing {tool}")
    ok("tools/check_bundle.py" in release, "release.yml does not verify the built bundle")
    ok((ROOT / "tools/check_bundle.py").exists(), "tools/check_bundle.py missing")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("Hong Kong Observatory", "INMET", "data.gov.hk", "portal.inmet.gov.br",
                   "crash_restarts.json", "PowerShell"):
        ok(needle in readme, f"README missing {needle}")
    flat = " ".join(readme.split())
    ok("United States only" in flat and "eastern and central Pacific only" in flat,
       "README must note US-only cards")


def main():
    check_ui_translations()
    check_conditions_and_phone()
    check_toast_text()
    check_alert_catalogs()
    check_ui_sources()
    check_crash()
    check_feeds()
    check_outdoors_coverage()
    check_toasts()
    check_packaging()
    print(f"[OK] check_next: {COUNT['checks']} checks passed")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print(f"[FAIL] {exc}")
        sys.exit(1)
