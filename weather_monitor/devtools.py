"""Developer copy helpers: scenario data, presets and data-source overrides.

Only ``main_dev.py`` and the developer exe use this module. The normal app
never imports it. The developer copy keeps its own data folder, its own task
name and its own single-instance mutex, while the main window keeps the usual
Weather Alert Monitor name, version and labels.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import alerts as alerts_module, api, config, diary, official, theme, toasts
from .alerts import Alert, CATEGORY_META, sound_for

SCENARIO_FILE = config.DATA_DIR / "director_scene.json"
ORIGINAL_BUILD_ALERTS = alerts_module.build_alerts

RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
SNOW_CODES = {71, 73, 75, 77, 85, 86}

KIND_OFFICIAL = "Official"
KIND_FORECAST = "Forecast analysis"
KINDS = (KIND_OFFICIAL, KIND_FORECAST)

WEEK_PATTERNS = ("Stable", "Warming", "Cooling", "Unsettled", "Heatwave", "Cold snap")
CONFIDENCE_LABELS = {"High": "high", "Medium": "medium", "Low": "low"}
CONFIDENCE_NAMES = {value: key for key, value in CONFIDENCE_LABELS.items()}

CONDITION_CODES = (
    0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 61, 63, 65, 66, 71, 73, 75, 77,
    80, 81, 82, 85, 86, 95, 96, 99,
)

CATEGORY_ORDER = (*config.NOTIFY_CATEGORIES, "other")
CATEGORY_LABELS = {
    key: (config.NOTIFY_LABELS.get(key) or "Weather alert") for key in CATEGORY_ORDER
}
SEVERITY_LABELS = {
    "minor": "Minor", "moderate": "Moderate", "severe": "Severe", "extreme": "Extreme",
}
SEVERITY_KEYS = {value.lower(): key for key, value in SEVERITY_LABELS.items()}

SOURCES = (
    "National Weather Service",
    "Deutscher Wetterdienst (DWD)",
    "Environment Canada",
    "Storm Prediction Center",
    "MeteoAlarm (Europe)",
    "Bureau of Meteorology (Australia)",
    "GDACS (worldwide)",
    "Forecast analysis",
    "Air quality (Open-Meteo)",
    "Weather Alert Monitor",
)

OFFICIAL_FEEDS = {
    "National Weather Service": ("National Weather Service", "nws"),
    "Storm Prediction Center": ("Storm Prediction Center", "spc"),
    "Environment Canada": ("Environment Canada", "eccc"),
    "Deutscher Wetterdienst (DWD)": ("Deutscher Wetterdienst (DWD)", "dwd"),
    "MeteoAlarm (Europe)": ("MeteoAlarm (Europe)", "meteoalarm"),
    "Bureau of Meteorology (Australia)": ("Bureau of Meteorology (Australia)", "bom"),
}


def _wp(temp, feels, code, is_day, high, low, humidity, wind, gust, wind_dir, pressure,
        cloud, precip, snow, visibility, uv, rain_prob, week_pattern="Stable",
        confidence="high", normal_high=None, normal_rain=12.0):
    return {
        "temp": temp, "feels": feels, "code": code, "is_day": is_day,
        "high": high, "low": low, "humidity": humidity, "wind": wind, "gust": gust,
        "wind_dir": wind_dir, "pressure": pressure, "cloud": cloud, "precip": precip,
        "snow": snow, "visibility": visibility, "uv": uv, "rain_prob": rain_prob,
        "week_pattern": week_pattern, "confidence": confidence,
        "normal_high": round(high - 1.5, 1) if normal_high is None else normal_high,
        "normal_rain": normal_rain,
    }


WEATHER_PRESETS = {
    "Clear day": _wp(23, 24, 0, True, 26, 14, 46, 9, 16, 120, 1018, 5, 0, 0,
                     24000, 6.2, 5, "Stable", "high", 24.0, 12.0),
    "Partly cloudy": _wp(21, 21, 2, True, 24, 13, 55, 14, 24, 200, 1014, 45, 0, 0,
                         20000, 4.8, 20, "Stable", "high", 22.5, 15.0),
    "Clear night": _wp(16, 15, 0, False, 22, 12, 68, 7, 12, 80, 1016, 10, 0, 0,
                       20000, 0, 5, "Stable", "high", 21.0, 10.0),
    "Heat wave": _wp(36, 41, 0, True, 40, 25, 32, 8, 15, 150, 1012, 5, 0, 0,
                     18000, 9.8, 0, "Heatwave", "high", 33.5, 4.0),
    "Thunderstorm": _wp(24, 27, 96, True, 28, 19, 78, 28, 88, 220, 997, 85, 22, 0,
                        4500, 3.5, 90, "Unsettled", "medium", 27.0, 18.0),
    "Tornado outbreak": _wp(27, 32, 99, True, 30, 21, 80, 32, 112, 210, 985, 90, 30, 0,
                            3000, 4.0, 95, "Unsettled", "medium", 28.0, 20.0),
    "Flash flood": _wp(22, 24, 63, True, 24, 18, 92, 18, 32, 250, 1002, 95, 26, 0,
                       3500, 1.5, 100, "Unsettled", "medium", 24.0, 14.0),
    "Winter blizzard": _wp(-9, -17, 75, True, -6, -14, 82, 38, 72, 330, 994, 95, 2, 2.4,
                           600, 0.6, 95, "Cold snap", "low", -4.0, 10.0),
    "Freezing rain": _wp(-1, -5, 66, True, 1, -3, 90, 22, 40, 20, 1006, 100, 3, 0,
                         1200, 0.5, 90, "Cooling", "medium", 2.0, 8.0),
    "Dense fog": _wp(9, 8, 45, True, 12, 5, 98, 4, 7, 60, 1017, 70, 0, 0,
                     180, 1.0, 10, "Stable", "medium", 12.5, 10.0),
    "Windstorm": _wp(17, 15, 3, True, 19, 11, 50, 55, 108, 270, 992, 40, 0, 0,
                     20000, 3.0, 15, "Unsettled", "medium", 18.0, 12.0),
    "Extreme cold": _wp(-22, -32, 0, True, -20, -29, 60, 18, 35, 350, 1028, 10, 0, 0,
                        20000, 0.4, 0, "Cold snap", "high", -16.0, 3.0),
    "Tropical cyclone": _wp(27, 32, 96, True, 29, 24, 88, 85, 145, 180, 966, 95, 35, 0,
                            2500, 2.0, 100, "Unsettled", "low", 29.0, 22.0),
    "Coastal calm": _wp(25, 27, 1, True, 27, 20, 65, 15, 24, 90, 1015, 20, 0, 0,
                        22000, 7.2, 10, "Stable", "high", 26.0, 8.0),
}


def _hp(eu, us, pm25, pm10, ozone, no2, grass, birch, ragweed, alder, olive, mugwort,
        wave_height, wave_period, sea_temp, wave_dir, air_unavailable=False):
    return {
        "eu": eu, "us": us, "pm25": pm25, "pm10": pm10, "ozone": ozone, "no2": no2,
        "grass": grass, "birch": birch, "ragweed": ragweed, "alder": alder,
        "olive": olive, "mugwort": mugwort, "wave_height": wave_height,
        "wave_period": wave_period, "sea_temp": sea_temp, "wave_dir": wave_dir,
        "air_unavailable": air_unavailable,
    }


HEALTH_PRESETS = {
    "Clean air": _hp(22, 28, 6, 12, 55, 12, 8, 4, 0, 2, 1, 0, 0.4, 6, 21, 90),
    "Moderate air": _hp(55, 85, 28, 48, 82, 24, 28, 12, 8, 8, 5, 4, 0.9, 7, 20, 90),
    "Poor air": _hp(72, 142, 54, 92, 110, 38, 120, 60, 90, 40, 20, 30, 1.2, 8, 19, 90),
    "Very poor air": _hp(92, 218, 96, 160, 140, 60, 260, 150, 210, 80, 45, 70, 1.5, 8, 19, 90),
    "High pollen": _hp(35, 45, 12, 22, 60, 14, 320, 180, 230, 90, 70, 140, 0.5, 6, 21, 90),
    "Coastal calm": _hp(22, 28, 6, 12, 55, 12, 8, 4, 0, 2, 1, 0, 0.6, 7, 23, 120),
    "Rough sea": _hp(30, 40, 9, 18, 60, 14, 8, 4, 0, 2, 1, 0, 3.4, 11, 18, 240),
    "No air data": _hp(0, 0, 0, 0, 0, 0, None, None, None, None, None, None,
                       0.4, 6, 21, 90, air_unavailable=True),
    "No sea data": _hp(22, 28, 6, 12, 55, 12, 8, 4, 0, 2, 1, 0, None, None, None, None),
}


QUICK_PLACES = (
    {"name": "Berlin", "admin1": "Berlin", "country": "Germany", "country_code": "DE",
     "lat": 52.52, "lon": 13.405, "timezone": "UTC+01:00", "population": 0},
    {"name": "London", "admin1": "England", "country": "United Kingdom", "country_code": "GB",
     "lat": 51.5074, "lon": -0.1278, "timezone": "UTC+00:00", "population": 0},
    {"name": "New York", "admin1": "New York", "country": "United States", "country_code": "US",
     "lat": 40.7128, "lon": -74.006, "timezone": "UTC-05:00", "population": 0},
    {"name": "Miami", "admin1": "Florida", "country": "United States", "country_code": "US",
     "lat": 25.7617, "lon": -80.1918, "timezone": "UTC-05:00", "population": 0},
    {"name": "Toronto", "admin1": "Ontario", "country": "Canada", "country_code": "CA",
     "lat": 43.6532, "lon": -79.3832, "timezone": "UTC-05:00", "population": 0},
    {"name": "Paris", "admin1": "Ile-de-France", "country": "France", "country_code": "FR",
     "lat": 48.8566, "lon": 2.3522, "timezone": "UTC+01:00", "population": 0},
    {"name": "Tokyo", "admin1": "Tokyo", "country": "Japan", "country_code": "JP",
     "lat": 35.6762, "lon": 139.6503, "timezone": "UTC+09:00", "population": 0},
    {"name": "Sydney", "admin1": "New South Wales", "country": "Australia", "country_code": "AU",
     "lat": -33.8688, "lon": 151.2093, "timezone": "UTC+11:00", "population": 0},
)


def _tpl(severity, category, kind, source, title, headline, description, instruction,
         area="", link=""):
    return {
        "severity": severity, "category": category, "kind": kind, "source": source,
        "title": title, "headline": headline, "description": description,
        "instruction": instruction, "area": area, "link": link,
    }


ALERT_TEMPLATES = (
    ("Tornado Warning", _tpl(
        "extreme", "tornado", KIND_OFFICIAL, "National Weather Service",
        "Tornado Warning", "Tornado Warning for your area",
        "A confirmed large and extremely dangerous tornado is moving northeast at 55 km/h. "
        "Flying debris will be dangerous to anyone caught without shelter.",
        "Take shelter now in a basement or an interior room on the lowest floor of a sturdy "
        "building. Avoid windows.", "Your area", "https://www.weather.gov")),
    ("Severe Thunderstorm Warning", _tpl(
        "severe", "thunderstorm", KIND_OFFICIAL, "National Weather Service",
        "Severe Thunderstorm Warning", "Severe Thunderstorm Warning for your area",
        "Severe thunderstorms with wind gusts up to 100 km/h and quarter-size hail are moving "
        "through the area.",
        "Move to an interior room on the lowest floor of a building. Stay away from windows.",
        "Your area", "https://www.weather.gov")),
    ("Flash Flood Warning", _tpl(
        "severe", "flood", KIND_OFFICIAL, "National Weather Service",
        "Flash Flood Warning", "Flash Flood Warning for your area",
        "Heavy rain is causing rapid flooding of low-lying areas, roads and underpasses. "
        "Water levels are rising quickly.",
        "Do not drive through flooded roads. Move to higher ground now.",
        "Your area", "https://www.weather.gov")),
    ("High Wind Warning", _tpl(
        "severe", "wind", KIND_OFFICIAL, "National Weather Service",
        "High Wind Warning", "High Wind Warning for your area",
        "Damaging wind gusts up to 110 km/h are expected through this evening. Loose objects "
        "will be blown around and branches may break.",
        "Secure loose outdoor items. Avoid walking or driving near trees and power lines.",
        "Your area", "https://www.weather.gov")),
    ("Winter Storm Warning", _tpl(
        "severe", "snow", KIND_OFFICIAL, "National Weather Service",
        "Winter Storm Warning", "Winter Storm Warning for your area",
        "Heavy snow is expected with total accumulations of 15 to 25 cm. Travel will become "
        "very difficult.",
        "Delay travel if possible. Carry warm clothes, food and a phone charger if you must "
        "drive.", "Your area", "https://www.weather.gov")),
    ("Hurricane Warning", _tpl(
        "extreme", "hurricane", KIND_OFFICIAL, "National Weather Service",
        "Hurricane Warning", "Hurricane Warning for coastal areas",
        "A dangerous hurricane is approaching with sustained winds of 150 km/h and gusts up to "
        "190 km/h. Storm surge and flooding are likely.",
        "Follow evacuation orders from local officials. Move to a safe shelter now.",
        "Coastal areas", "https://www.weather.gov")),
    ("Tsunami Warning", _tpl(
        "extreme", "tsunami", KIND_OFFICIAL, "National Weather Service",
        "Tsunami Warning", "Tsunami Warning for coastal areas",
        "A tsunami is expected. Dangerous waves and strong currents may affect the coast "
        "within the next hour.",
        "Move inland or to higher ground immediately. Stay away from the coast until officials "
        "say it is safe.", "Coastal areas", "https://www.weather.gov")),
    ("DWD Storm Warning", _tpl(
        "severe", "thunderstorm", KIND_OFFICIAL, "Deutscher Wetterdienst (DWD)",
        "Severe Thunderstorm Warning", "Severe Thunderstorm Warning for your area",
        "Strong thunderstorms with heavy rain, hail and wind gusts up to 90 km/h are expected.",
        "Seek shelter indoors and avoid open fields, trees and water.", "Germany",
        "https://www.dwd.de/DE/wetter/warnungen_aktuell/warnanwendung_node.html")),
    ("Extreme Heat Warning", _tpl(
        "severe", "heat", KIND_FORECAST, "Forecast analysis",
        "Extreme Heat Warning", "Feels like 41°C",
        "Apparent temperature may reach 41°C around 15:00. Heat illness is likely with long "
        "exposure.",
        "Drink water often, avoid the sun at midday and check on older people and pets.",
        "", "https://open-meteo.com")),
    ("Air Quality Alert", _tpl(
        "severe", "air", KIND_FORECAST, "Air quality (Open-Meteo)",
        "Air quality: unhealthy", "US AQI 165",
        "Air pollution is high. Everyone may feel effects; sensitive people feel more.",
        "Reduce long or hard activity outside. Move exercise indoors.",
        "", "https://open-meteo.com")),
    ("High Pollen", _tpl(
        "moderate", "pollen", KIND_FORECAST, "Air quality (Open-Meteo)",
        "High pollen", "Grass pollen is high",
        "Pollen count is 240 grains/m3. Dry, windy weather raises it.",
        "Keep windows closed in the morning. Shower after time outside.",
        "", "https://open-meteo.com")),
    ("Wildfire Smoke Advisory", _tpl(
        "moderate", "fire", KIND_FORECAST, "Forecast analysis",
        "Wildfire smoke advisory", "Smoke reduces air quality",
        "Smoke from nearby wildfires is reducing visibility and air quality in the area.",
        "Limit time outdoors and keep windows closed. Use a filter if you have one.",
        "", "https://open-meteo.com")),
)


def format_utc_offset(hours: float) -> str:
    try:
        value = float(hours)
    except (TypeError, ValueError):
        value = 0.0
    total = int(round(value * 60))
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"UTC{sign}{total // 60:02d}:{total % 60:02d}"


def parse_utc_offset(text: str) -> float | None:
    raw = str(text or "").strip()
    if not raw:
        return 0.0
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        pass
    match = re.fullmatch(r"UTC([+-])(\d{1,2})(?::?(\d{2}))?", raw, re.IGNORECASE)
    if not match:
        return None
    value = int(match.group(2)) + int(match.group(3) or 0) / 60.0
    return -value if match.group(1) == "-" else value


def _num(value, default=0.0) -> float:
    if value is None or value == "":
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _place_key(place: dict | None) -> str:
    try:
        return f"{float(place['lat']):.3f},{float(place['lon']):.3f}"
    except (KeyError, TypeError, ValueError):
        return ""


def place_offset(place: dict | None) -> tuple[int, datetime]:
    """Return (utc offset seconds, local naive time) for a place."""
    place = place or {}
    entry = str(place.get("timezone") or "").strip()
    offset = None
    match = re.fullmatch(r"UTC([+-])(\d{1,2})(?::?(\d{2}))?", entry, re.IGNORECASE)
    if match:
        seconds = int(match.group(2)) * 3600 + int(match.group(3) or 0) * 60
        offset = -seconds if match.group(1) == "-" else seconds
    if offset is None:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(entry) if entry and entry.lower() != "auto" else None
            if tz is not None:
                offset = int(datetime.now(tz).utcoffset().total_seconds())
        except Exception:
            offset = None
    if offset is None:
        try:
            offset = int(datetime.now().astimezone().utcoffset().total_seconds())
        except Exception:
            offset = 0
    local = (datetime.now(timezone.utc) + timedelta(seconds=offset)).replace(tzinfo=None)
    return offset, local


def _clean_alert(raw: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    category = str(raw.get("category") or "other")
    if category not in CATEGORY_META:
        category = "other"
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_LABELS:
        severity = "moderate"
    kind = str(raw.get("kind") or KIND_OFFICIAL)
    if kind not in KINDS:
        kind = KIND_OFFICIAL
    return {
        "id": str(raw.get("id") or ""),
        "title": str(raw.get("title") or "Weather alert").strip() or "Weather alert",
        "category": category,
        "severity": severity,
        "kind": kind,
        "source": str(raw.get("source") or "Weather Alert Monitor").strip()
        or "Weather Alert Monitor",
        "headline": str(raw.get("headline") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
        "instruction": str(raw.get("instruction") or "").strip(),
        "area": str(raw.get("area") or "").strip(),
        "link": str(raw.get("link") or "").strip(),
        "onset": str(raw.get("onset") or "").strip(),
        "ends": str(raw.get("ends") or "").strip(),
    }


class ScenarioStore:
    """Saved scene values and the custom alerts used by the developer copy."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path or SCENARIO_FILE)
        self.app = None
        self.state = self._defaults()
        self.load()

    @staticmethod
    def _defaults() -> dict:
        return {
            "weather": copy.deepcopy(WEATHER_PRESETS["Partly cloudy"]),
            "health": copy.deepcopy(HEALTH_PRESETS["Clean air"]),
            "weather_preset": "Partly cloudy",
            "health_preset": "Clean air",
            "forecast_alerts": False,
            "alerts": [],
        }

    # ------------------------------------------------------------ storage
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        if isinstance(raw.get("weather"), dict):
            weather = copy.deepcopy(WEATHER_PRESETS["Partly cloudy"])
            weather.update(raw["weather"])
            self.state["weather"] = weather
            preset = str(raw.get("weather_preset") or "")
            if preset in WEATHER_PRESETS:
                self.state["weather_preset"] = preset
        if isinstance(raw.get("health"), dict):
            health = copy.deepcopy(HEALTH_PRESETS["Clean air"])
            health.update(raw["health"])
            self.state["health"] = health
            preset = str(raw.get("health_preset") or "")
            if preset in HEALTH_PRESETS:
                self.state["health_preset"] = preset
        self.state["forecast_alerts"] = bool(raw.get("forecast_alerts", False))
        alerts = raw.get("alerts")
        if isinstance(alerts, list):
            rows = []
            for item in alerts:
                if not isinstance(item, dict):
                    continue
                alert = _clean_alert(item)
                if not alert["id"]:
                    alert["id"] = "scene-" + uuid.uuid4().hex[:8]
                rows.append(alert)
            self.state["alerts"] = rows

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ------------------------------------------------------------ presets
    def apply_weather_preset(self, name: str) -> bool:
        if name not in WEATHER_PRESETS:
            return False
        self.state["weather"] = copy.deepcopy(WEATHER_PRESETS[name])
        self.state["weather_preset"] = name
        return True

    def apply_health_preset(self, name: str) -> bool:
        if name not in HEALTH_PRESETS:
            return False
        self.state["health"] = copy.deepcopy(HEALTH_PRESETS[name])
        self.state["health_preset"] = name
        return True

    @staticmethod
    def template_names() -> list[str]:
        return ["Custom"] + [item[0] for item in ALERT_TEMPLATES]

    @staticmethod
    def template(name: str) -> dict:
        for item_name, data in ALERT_TEMPLATES:
            if item_name == name:
                return copy.deepcopy(data)
        return {}

    # ------------------------------------------------------------ alerts
    def get_alert(self, alert_id: str) -> dict | None:
        for item in self.state.get("alerts") or []:
            if item.get("id") == alert_id:
                return item
        return None

    def upsert_alert(self, raw: dict, editing_id: str = "") -> dict:
        alert = _clean_alert(raw)
        if editing_id:
            existing = self.get_alert(editing_id)
            alert["id"] = editing_id
            if existing is not None:
                if not alert["onset"]:
                    alert["onset"] = existing.get("onset") or ""
                if not alert["ends"]:
                    alert["ends"] = existing.get("ends") or ""
            for index, item in enumerate(self.state["alerts"]):
                if item.get("id") == editing_id:
                    self.state["alerts"][index] = alert
                    break
            else:
                self.state["alerts"].append(alert)
        else:
            alert["id"] = "scene-" + uuid.uuid4().hex[:8]
            self.state["alerts"].append(alert)
        base = datetime.now()
        if self.app is not None:
            try:
                base = place_offset(self.app.settings.place)[1]
            except Exception:
                pass
        base = base.replace(second=0, microsecond=0)
        if not alert["onset"]:
            alert["onset"] = base.isoformat(timespec="minutes")
        if not alert["ends"]:
            alert["ends"] = (base + timedelta(hours=1)).isoformat(timespec="minutes")
        self.save()
        return alert

    def remove_alert(self, alert_id: str) -> bool:
        before = len(self.state.get("alerts") or [])
        self.state["alerts"] = [item for item in self.state.get("alerts") or []
                                if item.get("id") != alert_id]
        changed = len(self.state["alerts"]) != before
        if changed:
            self.save()
        return changed

    def clear_alerts(self) -> None:
        if self.state.get("alerts"):
            self.state["alerts"] = []
            self.save()

    def alert_objects(self) -> list[Alert]:
        out = []
        for raw in self.state.get("alerts") or []:
            category = raw.get("category") or "other"
            meta = CATEGORY_META.get(category, CATEGORY_META["other"])
            out.append(Alert(
                id=str(raw.get("id") or "scene-alert"),
                title=raw.get("title") or "Weather alert",
                category=category,
                severity=raw.get("severity") or "moderate",
                source=raw.get("source") or "Weather Alert Monitor",
                headline=raw.get("headline") or "",
                description=raw.get("description") or "",
                instruction=raw.get("instruction") or "",
                area=raw.get("area") or "",
                onset=raw.get("onset") or "",
                ends=raw.get("ends") or "",
                link=raw.get("link") or "https://open-meteo.com",
                derived=raw.get("kind") == KIND_FORECAST,
                sound=sound_for(category),
                icon=meta[1],
                extra={"director": True},
            ))
        return out

    # ------------------------------------------------------------ weather
    def build_weather(self, place: dict | None = None) -> dict:
        place = place or {}
        offset, local = place_offset(place)
        w = self.state.get("weather") or {}
        temp = _num(w.get("temp"), 20.0)
        feels = _num(w.get("feels"), temp)
        code = int(round(_num(w.get("code"), 0)))
        is_day = _bool(w.get("is_day", True))
        high = _num(w.get("high"), temp + 2)
        low = _num(w.get("low"), temp - 2)
        if high < low:
            high, low = low, high
        humidity = max(0.0, min(100.0, _num(w.get("humidity"), 60)))
        wind = max(0.0, _num(w.get("wind"), 10))
        gust = max(wind, _num(w.get("gust"), wind))
        wind_dir = _num(w.get("wind_dir"), 180) % 360
        pressure = _num(w.get("pressure"), 1013)
        cloud = max(0.0, min(100.0, _num(w.get("cloud"), 40)))
        precip = max(0.0, _num(w.get("precip"), 0))
        snow = max(0.0, _num(w.get("snow"), 0))
        visibility = max(0.0, _num(w.get("visibility"), 20000))
        uv = max(0.0, _num(w.get("uv"), 0))
        rain_prob = max(0.0, min(100.0, _num(w.get("rain_prob"), 20)))
        week_pattern = str(w.get("week_pattern") or "Stable")
        if week_pattern not in WEEK_PATTERNS:
            week_pattern = "Stable"
        confidence = str(w.get("confidence") or "medium").lower()
        if confidence not in ("high", "medium", "low"):
            confidence = "medium"
        normal_high = _num(w.get("normal_high"), high - 1.5)
        normal_rain = _num(w.get("normal_rain"), 12.0)

        start = local.replace(minute=0, second=0, microsecond=0)
        times = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(48)]
        current_time = local.strftime("%Y-%m-%dT%H:%M")
        wet = precip > 0 or code in RAIN_CODES

        hourly = {key: [] for key in (
            "time", "temp", "feels", "precip", "prob", "code", "wind", "gust", "snow",
            "visibility", "cape", "uv", "pressure",
        )}
        for i in range(48):
            hour = (start + timedelta(hours=i)).hour
            curve = 0.5 - 0.5 * math.cos(2 * math.pi * (hour - 5) / 24.0)
            temp_h = low + (high - low) * curve
            hourly["time"].append(times[i])
            hourly["temp"].append(round(temp_h, 1))
            hourly["feels"].append(round(temp_h + (feels - temp), 1))
            hourly["code"].append(code)
            if wet and i < 6:
                hourly["wind"].append(round(wind * 1.1, 1))
                hourly["gust"].append(round(gust * 1.05, 1))
            else:
                hourly["wind"].append(round(wind, 1))
                hourly["gust"].append(round(gust, 1))
            factor = 1.15 if i < 3 else 0.8 if i < 8 else 0.35 if i < 16 else 0.05 if i < 24 else 0.0
            hourly["precip"].append(round(precip * factor, 1) if precip > 0 else 0.0)
            hourly["snow"].append(round(snow * factor, 1) if snow > 0 else 0.0)
            base_prob = rain_prob if wet else min(rain_prob, 15)
            bump = 10 if wet and i < 8 else -5 if not wet else 0
            hourly["prob"].append(int(max(0, min(100, round(base_prob + bump)))))
            hourly["visibility"].append(visibility)
            hourly["cape"].append(2500 if code >= 95 else 0)
            hourly["uv"].append(round(uv, 1) if 6 <= hour <= 18 else 0.0)
            hourly["pressure"].append(round(pressure + math.sin(i / 8.0) * 1.2, 1))

        minute_times = [(start + timedelta(minutes=15 * (i + 1))).strftime("%Y-%m-%dT%H:%M")
                        for i in range(8)]
        if precip > 0:
            minute_precip = [round(max(0.1, precip * (1.0 - 0.1 * i)), 1) for i in range(8)]
            minute_prob = [int(rain_prob) for _ in range(8)]
        else:
            minute_precip = [0.0] * 8
            minute_prob = [0] * 8

        offsets_map = {
            "Stable": [0, 0, 1, 0, 1, 0, 0],
            "Warming": [0, 1.5, 3, 4.5, 5.5, 6.5, 7.5],
            "Cooling": [0, -1.5, -3, -4.5, -5.5, -6.5, -7.5],
            "Unsettled": [0, -1, 1, 0, -2, -1, 1],
            "Heatwave": [0, 1, 2, 3, 4, 5, 6],
            "Cold snap": [0, -2, -4, -5, -6, -6, -5],
        }
        if week_pattern == "Unsettled":
            day_codes = [code, 61, 80, 63, 2, 61, 3]
        elif week_pattern == "Warming":
            day_codes = [code, 63, 2, 1, 0, 0, 1] if code in RAIN_CODES else [code] * 7
        elif week_pattern == "Cooling":
            day_codes = [code, 2, 3, 61, 63, 2, 3] if code in RAIN_CODES or code in (0, 1, 2) else [code] * 7
        elif week_pattern == "Cold snap":
            if code in SNOW_CODES:
                day_codes = [code, 71, 73, 2, 3, 71, 73]
            else:
                day_codes = [code, 3, 2, 3, 61, 2, 3]
        elif week_pattern == "Heatwave":
            day_codes = [0 if code in (0, 1) else code, 0, 1, 0, 1, 2, 1]
        else:
            day_codes = [code] * 7

        daily = {key: [] for key in (
            "time", "code", "tmax", "tmin", "feels_max", "sunrise", "sunset",
            "precip_sum", "rain_sum", "snow_sum", "prob_max", "wind_max", "gust_max",
            "wind_dir", "uv_max",
        )}
        today = local.date()
        for i in range(7):
            day = today + timedelta(days=i)
            date_text = day.isoformat()
            off = offsets_map[week_pattern][i]
            day_code = int(day_codes[i])
            day_wet = day_code in RAIN_CODES or day_code in SNOW_CODES
            if day_code in RAIN_CODES:
                day_rain = round((precip if precip > 0 else 6.0 + i) * 6.0, 1)
            else:
                day_rain = 0.0
            if day_code in SNOW_CODES:
                day_snow = round((snow if snow > 0 else 4.0 + (i % 3) * 2) * 6.0, 1)
            else:
                day_snow = 0.0
            if day_code >= 95:
                prob = 90
            elif day_code in RAIN_CODES:
                prob = 75
            elif day_code in SNOW_CODES:
                prob = 70
            else:
                prob = min(rain_prob, 15)
            tmax = round(high + off, 1)
            tmin = round(low + off, 1)
            daily["time"].append(date_text)
            daily["code"].append(day_code)
            daily["tmax"].append(tmax)
            daily["tmin"].append(tmin)
            daily["feels_max"].append(round(tmax + (feels - temp), 1))
            daily["sunrise"].append(f"{date_text}T06:30")
            daily["sunset"].append(f"{date_text}T20:30")
            daily["precip_sum"].append(day_rain)
            daily["rain_sum"].append(day_rain)
            daily["snow_sum"].append(day_snow)
            daily["prob_max"].append(round(prob, 0))
            daily["wind_max"].append(round(wind + (12 if day_wet else 2), 1))
            daily["gust_max"].append(round(gust + (18 if day_wet else 4), 1))
            daily["wind_dir"].append(round(wind_dir, 0))
            daily["uv_max"].append(round(uv * (0.6 if day_wet else 1.0), 1))

        dew = round(temp - (100 - humidity) / 5.0, 1)
        norm = {
            "fetched_at": time.time(),
            "timezone": str(place.get("timezone") or "Local"),
            "tz_abbr": "",
            "utc_offset": offset,
            "elevation": 0,
            "current": {
                "time": current_time,
                "temp": round(temp, 1),
                "feels": round(feels, 1),
                "humidity": round(humidity, 0),
                "dew_point": dew,
                "is_day": is_day,
                "precip": round(precip, 1),
                "rain": round(precip, 1),
                "snow": round(snow, 1),
                "code": code,
                "cloud": round(cloud, 0),
                "pressure": round(pressure, 1),
                "pressure_drop_3h": 0.0,
                "wind": round(wind, 1),
                "wind_dir": round(wind_dir, 0),
                "gust": round(gust, 1),
                "uv": round(uv, 1),
                "visibility": visibility,
                "yesterday_temp": round(temp - 0.8, 1),
            },
            "hourly": hourly,
            "minutely": {"time": minute_times, "precip": minute_precip, "prob": minute_prob},
            "daily": daily,
        }
        try:
            norm["summary"] = api._build_summary(norm)
        except Exception:
            norm["summary"] = {"short": theme.condition_text(code)}
        return norm

    # ------------------------------------------------------------ health / sea / forecast aids
    def build_air(self, place: dict | None = None) -> dict:
        place = place or {}
        offset, local = place_offset(place)
        health = self.state.get("health") or {}
        timezone_name = str(place.get("timezone") or "Local")
        current_time = local.strftime("%Y-%m-%dT%H:%M")
        if _bool(health.get("air_unavailable")):
            return {
                "current": {}, "timezone": timezone_name,
                "hourly": {"time": [], "european_aqi": [], "us_aqi": []},
                "fetched_at": time.time(), "observed_at": current_time,
                "unavailable": True, "source": "Open-Meteo",
            }
        eu = round(_num(health.get("eu"), 30), 1)
        us = round(_num(health.get("us"), 35), 1)
        pm25 = round(_num(health.get("pm25"), 8), 1)
        pm10 = round(_num(health.get("pm10"), 15), 1)
        ozone = round(_num(health.get("ozone"), 55), 1)
        no2 = round(_num(health.get("no2"), 12), 1)
        pollen_keys = ("grass", "birch", "ragweed", "alder", "olive", "mugwort")
        pollen = {}
        for key in pollen_keys:
            raw = health.get(key)
            if raw is None or raw == "":
                pollen[key] = None
            else:
                pollen[key] = round(_num(raw, 0), 1)
        current = {
            "time": current_time,
            "european_aqi": eu, "us_aqi": us, "pm2_5": pm25, "pm10": pm10,
            "ozone": ozone, "nitrogen_dioxide": no2, "sulphur_dioxide": 4.0,
            "carbon_monoxide": 180.0,
            "grass_pollen": pollen["grass"], "birch_pollen": pollen["birch"],
            "alder_pollen": pollen["alder"], "olive_pollen": pollen["olive"],
            "ragweed_pollen": pollen["ragweed"], "mugwort_pollen": pollen["mugwort"],
        }
        start = local.replace(minute=0, second=0, microsecond=0)
        times = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(72)]
        eu_series = [max(0, int(round(eu + math.sin(i / 7.0) * max(2.0, eu * 0.12)))) for i in range(72)]
        us_series = [max(0, int(round(us + math.sin(i / 6.0) * max(2.0, us * 0.10)))) for i in range(72)]
        hourly = {"time": times, "european_aqi": eu_series, "us_aqi": us_series}
        for map_key, hourly_key in (("grass", "grass_pollen"), ("birch", "birch_pollen"),
                                    ("alder", "alder_pollen"), ("olive", "olive_pollen"),
                                    ("ragweed", "ragweed_pollen"), ("mugwort", "mugwort_pollen")):
            value = pollen[map_key]
            if value is None:
                hourly[hourly_key] = [None] * 72
            else:
                hourly[hourly_key] = [round(max(0.0, value * (0.9 + 0.15 * math.sin(i / 12.0))), 1)
                                      for i in range(72)]
        return {
            "current": current, "timezone": timezone_name, "hourly": hourly,
            "fetched_at": time.time(), "observed_at": current_time,
            "unavailable": False, "source": "Open-Meteo",
        }

    def build_marine(self, place: dict | None = None) -> dict | None:
        place = place or {}
        health = self.state.get("health") or {}
        raw_wave = health.get("wave_height")
        if raw_wave is None or raw_wave == "":
            return None
        wave = max(0.0, _num(raw_wave, 0.5))
        period = round(_num(health.get("wave_period"), 6), 1)
        sea = round(_num(health.get("sea_temp"), 20), 1)
        direction = round(_num(health.get("wave_dir"), 90), 0) % 360
        return {
            "current": {
                "wave_height": round(wave, 1), "wave_period": period,
                "wave_direction": direction, "sea_surface_temperature": sea,
            },
            "timezone": str(place.get("timezone") or "Local"),
        }

    def build_confidence(self, place: dict | None = None) -> dict:
        offset, local = place_offset(place)
        level = str((self.state.get("weather") or {}).get("confidence") or "medium").lower()
        spreads = {
            "high": (1.2, 2.0), "medium": (2.8, 6.0), "low": (5.5, 12.0),
        }
        temp_spread, rain_spread = spreads.get(level, spreads["medium"])
        dates = [(local.date() + timedelta(days=i)).isoformat() for i in range(7)]
        by_date = {}
        for index, date_text in enumerate(dates):
            jitter = 0.15 * ((index % 3) - 1)
            by_date[date_text] = {
                "temp": round(max(0.2, temp_spread + jitter), 1),
                "rain": round(max(0.5, rain_spread + jitter * 2), 1),
                "level": level,
            }
        return {
            "level": level, "by_date": by_date, "worst": dates[0],
            "spread": by_date[dates[0]]["temp"], "models": 3,
        }

    def build_climate(self, place: dict | None = None) -> dict:
        offset, local = place_offset(place)
        weather = self.state.get("weather") or {}
        year = local.year
        return {
            "temp": round(_num(weather.get("normal_high"), 20), 1),
            "rain": round(_num(weather.get("normal_rain"), 12), 1),
            "years": 10, "first_year": year - 10, "last_year": year - 1,
        }

    # ------------------------------------------------------------ apply / delivery
    def bind_app(self, app) -> None:
        global _APP
        self.app = app
        _APP = app
        # The Director scene has one place. Drop extra watched places left by
        # an older scene so the weather, alerts and header stay consistent.
        try:
            if app.settings.has_place():
                app.settings.set("places", [app.settings.place])
                app.settings.save()
        except Exception:
            pass

    def push(self, mark_seen: bool = False) -> bool:
        """Apply the saved scene to the running app at once, without network.

        mark_seen marks every scene alert as delivered before the data is
        applied, so a plain scene change never pops a notification. Pressing
        Notify clears that mark for the chosen alert only.
        """
        app = self.app
        if app is None:
            return False
        try:
            if not app.settings.has_place():
                return False
            places = app.settings.watch_places()
            active_key = app.settings.place_key(app.settings.place)
        except Exception:
            return False
        if mark_seen:
            try:
                seen = dict(app.settings.get("seen_alerts", {}) or {})
                now = int(time.time())
                keys = {active_key}
                for place in places:
                    keys.add(app.settings.place_key(place))
                for raw in self.state.get("alerts") or []:
                    if not raw.get("id"):
                        continue
                    for key in keys:
                        if key:
                            seen[f"{raw['id']}|{key}"] = now
                app.settings.set("seen_alerts", seen)
                app.settings.save()
            except Exception:
                pass
        try:
            if getattr(app, "paused", False):
                app.toggle_pause()
        except Exception:
            pass
        health = self.state.get("health") or {}
        if _bool(health.get("air_unavailable")):
            try:
                config.AIR_CACHE.unlink(missing_ok=True)
            except OSError:
                pass
        if mark_seen:
            try:
                if app.overlay is not None and app.overlay.winfo_exists():
                    app.overlay.hide()
            except Exception:
                pass
        try:
            payload = {"active": None, "others": {}, "error": ""}
            for place in places:
                key, item, error = app._fetch_place(place, active_key)
                if key == active_key:
                    payload["active"] = item
                    payload["error"] = error
                else:
                    payload["others"][key] = item
            if payload["active"] is None:
                payload["active"] = app._blank_item()
            app.seq += 1
            app.busy = False
            app._apply_data(payload)
        except Exception:
            return False
        self.save()
        return True

    def trigger_alert(self, alert_id: str) -> bool:
        """Send one scene alert again, even if it was shown before."""
        app = self.app
        raw = self.get_alert(alert_id)
        if app is None or raw is None:
            return False
        settings = app.settings
        try:
            if not settings.has_place():
                return False
            active_key = settings.place_key(settings.place)
            keys = {active_key}
            for place in settings.watch_places():
                keys.add(settings.place_key(place))
        except Exception:
            return False
        now = int(time.time())
        seen = dict(settings.get("seen_alerts", {}) or {})
        dismissed = dict(settings.get("dismissed_alerts", {}) or {})
        for item in self.state.get("alerts") or []:
            rid = str(item.get("id") or "")
            if not rid:
                continue
            for key in keys:
                if not key:
                    continue
                sig = f"{rid}|{key}"
                if rid == alert_id and key == active_key:
                    seen.pop(sig, None)
                    dismissed.pop(sig, None)
                else:
                    seen[sig] = now
        settings.set("seen_alerts", seen)
        settings.set("dismissed_alerts", dismissed)
        cooldowns = dict(settings.get("alert_cooldowns", {}) or {})
        category = raw.get("category", "other")
        for key in keys:
            if key:
                cooldowns.pop(f"{key}|{category}", None)
        settings.set("alert_cooldowns", cooldowns)
        app._clear_pending_toasts()
        app._failed_until.clear()
        app._failed_errors.clear()
        try:
            if app.overlay is not None and app.overlay.winfo_exists():
                app.overlay.hide()
        except Exception:
            pass
        # Notify must deliver even if the app is snoozed, quiet, or has this
        # alert type muted. The saved preferences are restored after the push.
        force_keys = ("notifications", "snooze_until", "notify_min_severity", "notify_types",
                      "mutes", "quiet_hours", "notify_official", "notify_derived")
        backup = {}
        for key in force_keys:
            try:
                backup[key] = copy.deepcopy(settings.get(key, None))
            except Exception:
                pass
        try:
            settings.set("notifications", True)
            settings.set("snooze_until", 0)
            settings.set("notify_min_severity", "minor")
            settings.set("notify_types", {key: True for key in config.NOTIFY_CATEGORIES})
            settings.set("mutes", {})
            quiet = dict(settings.get("quiet_hours", {}) or {})
            quiet["enabled"] = False
            settings.set("quiet_hours", quiet)
            settings.set("notify_official", True)
            settings.set("notify_derived", True)
            result = self.push()
        finally:
            for key, value in backup.items():
                if value is not None:
                    settings.set(key, value)
            settings.save()
        return result

    def reset_delivery_all(self) -> bool:
        """Clear seen marks, cooldowns and saved delivery history for a fresh take."""
        app = self.app
        if app is None:
            return False
        reset_delivery(app.settings, clear_files=True)
        app._clear_pending_toasts()
        app._failed_until.clear()
        app._failed_errors.clear()
        try:
            if app.overlay is not None and app.overlay.winfo_exists():
                app.overlay.hide()
        except Exception:
            pass
        try:
            app._broadcast()
        except Exception:
            pass
        return True


# ------------------------------------------------------------------ delivery reset
def reset_delivery(settings, clear_files: bool = True) -> None:
    for key in ("seen_alerts", "alert_cooldowns", "dismissed_alerts"):
        settings.set(key, {})
    settings.set("snooze_until", 0)
    settings.save()
    if clear_files:
        from .store import clear_history, clear_notification_log
        clear_history()
        clear_notification_log()
        try:
            diary.clear()
        except Exception:
            pass


# ------------------------------------------------------------------ data-source patches
_STORE: ScenarioStore | None = None
_APP = None
_ORIGINAL_COVERAGE = None
_ORIGINAL_SHOW = None
_DEV_SCHEME = "wamdev"
_DEV_ACTIONS = r"""
  <actions>
    <action content="Open alerts" arguments="wamdev://alerts" activationType="protocol" />
    <action content="Open radar" arguments="wamdev://radar" activationType="protocol" />
    <action content="Snooze 1 hour" arguments="wamdev://snooze" activationType="protocol" />
  </actions>"""


def _place_for(lat: float, lon: float) -> dict:
    place = {"lat": lat, "lon": lon, "timezone": "auto"}
    if _APP is not None:
        try:
            for item in _APP.settings.watch_places():
                if (abs(float(item.get("lat", 0)) - float(lat)) < 0.001
                        and abs(float(item.get("lon", 0)) - float(lon)) < 0.001):
                    return item
        except Exception:
            pass
    return place


def _fetch_weather(lat: float, lon: float) -> dict:
    if _STORE is None:
        return {}
    return _STORE.build_weather(_place_for(lat, lon))


def _fetch_air(lat: float, lon: float) -> dict:
    if _STORE is None:
        return {"unavailable": True, "current": {}, "hourly": {}}
    return _STORE.build_air(_place_for(lat, lon))


def _fetch_marine(lat: float, lon: float):
    if _STORE is None:
        return None
    return _STORE.build_marine(_place_for(lat, lon))


def _fetch_confidence(lat: float, lon: float):
    if _STORE is None:
        return None
    return _STORE.build_confidence(_place_for(lat, lon))


def _fetch_climate(lat: float, lon: float):
    if _STORE is None:
        return None
    return _STORE.build_climate(_place_for(lat, lon))


def _coverage(place: dict) -> dict:
    original = _ORIGINAL_COVERAGE or (lambda item: {
        "country_code": str((item or {}).get("country_code") or "").upper(),
        "feeds": [], "feed_ids": [], "official": False, "error": "",
    })
    cov = dict(original(place) or {})
    feeds = list(cov.get("feeds") or [])
    ids = list(cov.get("feed_ids") or [])
    if _STORE is not None:
        for raw in _STORE.state.get("alerts") or []:
            if raw.get("kind") != KIND_OFFICIAL:
                continue
            mapped = OFFICIAL_FEEDS.get(str(raw.get("source") or ""))
            if mapped and mapped[1] not in ids:
                feeds.append(mapped[0])
                ids.append(mapped[1])
    cov["feeds"] = feeds
    cov["feed_ids"] = ids
    cov["official"] = bool(feeds)
    return cov


def build_combined_alerts(weather, place, nws=None, gdacs=None, spc=None, eccc=None,
                          air=None, settings=None, regional=None, store=None,
                          active_key: str = "", lightning=None, space=None, station=None,
                          extra_alerts=None, **kwargs) -> list:
    store = store if store is not None else _STORE
    key = _place_key(place)
    # The developer copy shows alerts for the active place only.
    if active_key and key != active_key:
        return []
    found = []
    forecast_on = bool(store is not None and store.state.get("forecast_alerts"))
    if forecast_on:
        try:
            found = list(ORIGINAL_BUILD_ALERTS(
                weather, place, nws, gdacs, spc, eccc, air, settings=settings,
                regional=regional, lightning=lightning, space=space, station=station,
                extra_alerts=extra_alerts, **kwargs))
        except Exception:
            found = []
    if store is not None:
        if not active_key or key == active_key:
            found.extend(store.alert_objects())
    found.sort(key=lambda item: (-item.rank, item.title.lower()))
    return found


def _active_key() -> str:
    if _APP is None:
        return ""
    try:
        return _APP.settings.place_key(_APP.settings.place)
    except Exception:
        return ""


def _build_alerts(weather, place, nws=None, gdacs=None, spc=None, eccc=None, air=None,
                  settings=None, regional=None, lightning=None, space=None, station=None,
                  extra_alerts=None, **kwargs):
    return build_combined_alerts(
        weather, place, nws, gdacs, spc, eccc, air, settings=settings,
        regional=regional, store=_STORE, active_key=_active_key(),
        lightning=lightning, space=space, station=station, extra_alerts=extra_alerts,
        **kwargs)


def _dev_check() -> dict:
    return {"ok": True, "newer": False, "version": config.VERSION,
            "url": config.GITHUB_URL}


def dev_link(link: str) -> str:
    """Point app links from a toast to this copy's own URI scheme."""
    text = str(link or "")
    if text.lower().startswith(("wam://", "wam:")):
        return _DEV_SCHEME + text[3:]
    return text


def _dev_show(app_id: str, title: str, body: str, link: str, duration: str,
              actions: bool = False) -> tuple[bool, str]:
    original = _ORIGINAL_SHOW or toasts._show
    return original(app_id, title, body, dev_link(link or "wam://alerts"), duration, actions)


def _register_toast_only() -> bool:
    """Register the toast name and the copy's wamdev:// links.

    An existing wam:// handler (the normal app) is never replaced.
    """
    if os.name != "nt":
        return False
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Classes\AppUserModelId\\" + toasts.AUMID) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, toasts.DISPLAY_NAME)
            winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
            icon = toasts._exe_path()
            if icon is not None:
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\wamdev") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Weather Alert Monitor")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Classes\wamdev\shell\open\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, toasts.protocol_command())
        existing = ""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Classes\wam\shell\open\command") as key:
                existing, _ = winreg.QueryValueEx(key, "")
        except OSError:
            existing = ""
        if not str(existing or "").strip():
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\wam") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Weather Alert Monitor")
                winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                  r"Software\Classes\wam\shell\open\command") as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, toasts.protocol_command())
        return True
    except OSError:
        return False


def install(store: ScenarioStore) -> None:
    """Patch data sources so the normal app code reads the saved scene."""
    global _STORE, _ORIGINAL_COVERAGE, _ORIGINAL_SHOW
    _STORE = store
    api.fetch_weather = _fetch_weather
    api.fetch_nws_alerts = lambda *args, **kwargs: []
    api.fetch_gdacs_alerts = lambda *args, **kwargs: []
    api.fetch_spc = lambda *args, **kwargs: None
    api.fetch_eccc_alerts = lambda *args, **kwargs: []
    api.fetch_air = _fetch_air
    api.fetch_marine = _fetch_marine
    api.fetch_confidence = _fetch_confidence
    api.fetch_climate = _fetch_climate
    official.fetch_for_place = lambda *args, **kwargs: []
    if _ORIGINAL_COVERAGE is None:
        _ORIGINAL_COVERAGE = official.coverage
    official.coverage = _coverage
    import weather_monitor.app as app_module
    app_module.build_alerts = _build_alerts
    import weather_monitor.updater as updater
    updater.check = _dev_check
    toasts.register = _register_toast_only
    if _ORIGINAL_SHOW is None:
        _ORIGINAL_SHOW = toasts._show
    toasts._show = _dev_show
    toasts._ACTIONS = _DEV_ACTIONS
