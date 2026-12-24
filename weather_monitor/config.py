"""Paths, constants and default settings."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Weather Alert Monitor"
APP_SLUG = "WeatherAlertMonitor"
VERSION = "1.5.3"
BUILD_DATE = "2026-12-24"

# Public GitHub repository. The updater reads the latest release from here.
GITHUB_OWNER = "MeltdownCore"
GITHUB_REPO = "weather-alert-monitor"
GITHUB_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}" if GITHUB_OWNER else ""
TRAILER_URL = "https://youtu.be/ok2LnOS86Jk"

USER_AGENT = f"{APP_SLUG}/{VERSION} (+https://open-meteo.com)"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """Path to a bundled read-only resource (works inside PyInstaller .exe)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


def app_dir() -> Path:
    """Writable per-user data folder."""
    override = os.environ.get("WAM_DATA_DIR", "").strip()
    if override:
        p = Path(override)
        p.mkdir(parents=True, exist_ok=True)
        return p
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    p = root / APP_SLUG
    p.mkdir(parents=True, exist_ok=True)
    return p


DATA_DIR = app_dir()
CACHE_DIR = DATA_DIR / "cache"
TILE_DIR = CACHE_DIR / "tiles"
SOUND_DIR = DATA_DIR / "sounds"
LOG_DIR = DATA_DIR / "logs"
SETTINGS_FILE = DATA_DIR / "settings.json"
WEATHER_CACHE = CACHE_DIR / "weather.json"
ALERT_LOG = DATA_DIR / "alert_history.json"
DIARY_FILE = DATA_DIR / "weather_diary.json"
NOTIFY_LOG = DATA_DIR / "notification_log.json"
ALERT_STATE = DATA_DIR / "alert_state.json"
AIR_CACHE = CACHE_DIR / "air.json"
COMMAND_FILE = DATA_DIR / "command.json"

for _d in (CACHE_DIR, TILE_DIR, SOUND_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

SOUND_KEYS = ("tornado", "thunderstorm", "flood", "tsunami")
SOUND_LABELS = {
    "tornado": "Tornado Warning",
    "thunderstorm": "Severe Thunderstorm Warning",
    "flood": "Flash Flood Warning",
    "tsunami": "Tsunami Warning",
}
# Alerts that use the emergency tone of the monitored country when no custom
# .mp3 is set.
EMERGENCY_KEYS = ("tornado", "thunderstorm", "flood", "tsunami", "hurricane")

REFRESH_CHOICES = (1, 2, 5, 10, 15, 30, 60)
DEFAULT_REFRESH = 5

# Alert groups that can be switched on or off in Settings.
NOTIFY_CATEGORIES = (
    "tornado", "thunderstorm", "flood", "tsunami", "hurricane", "wind",
    "heat", "cold", "snow", "ice", "fog", "rain", "fire", "dust", "uv", "air", "pollen",
    "change", "event", "lightning", "space", "smoke", "river", "tide", "asthma",
    "soil", "solar",
)
NOTIFY_LABELS = {
    "tornado": "Tornado",
    "thunderstorm": "Thunderstorm",
    "flood": "Flood",
    "tsunami": "Tsunami",
    "hurricane": "Tropical cyclone",
    "wind": "High wind",
    "heat": "Extreme heat",
    "cold": "Extreme cold",
    "snow": "Snow",
    "ice": "Ice",
    "fog": "Fog",
    "rain": "Heavy rain",
    "fire": "Wildfire",
    "dust": "Dust",
    "uv": "UV radiation",
    "air": "Air quality",
    "pollen": "Pollen",
    "change": "Forecast change",
    "event": "Event weather",
    "lightning": "Lightning",
    "space": "Space weather",
    "smoke": "Wildfire smoke",
    "river": "River flood",
    "tide": "Coastal flood",
    "asthma": "Thunderstorm asthma",
    "soil": "Soil and garden",
    "solar": "Solar output",
}

TEXT_SCALES = (1.0, 1.25, 1.5)
LANGUAGE_CODES = ("en", "es", "de", "fr", "pt", "it", "nl", "pl")

DEFAULT_SETTINGS = {
    "version": 2,
    "setup_complete": False,
    "last_seen_version": "",
    "place": {
        "name": "",
        "admin1": "",
        "country": "",
        "country_code": "",
        "lat": None,
        "lon": None,
        "timezone": "auto",
    },
    # Extra places to watch. The active place is copied into "place" above.
    "places": [],
    "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
    "refresh_minutes": DEFAULT_REFRESH,
    "theme": "graphite",
    "theme_custom": {"bg": "#0A0C10", "card": "#13161C", "accent": "#4DA3FF",
                      "text": "#E9EDF5", "muted": "#8A93A3", "corner": 0.0},
    "language": "en",
    "text_scale": 1.0,
    "reduce_motion": False,
    "notifications": True,
    "emergency_tone": True,
    # Empty means "use the country of the place". A code, for example "JP",
    # forces one built-in tone everywhere.
    "tone_override": "",
    "notify_official": True,
    "notify_derived": True,
    "notify_min_severity": "minor",
    "notify_cooldown_minutes": 30,
    "sound_min_severity": "severe",
    # Category cooldown timestamps, keyed by place and alert category.
    "alert_cooldowns": {},
    # Last known UTC offsets, so travel dates work before new weather loads.
    "place_utc_offsets": {},
    "notify_types": {key: True for key in NOTIFY_CATEGORIES},
    # Per-type pause until a date, for example pollen until the end of the season.
    "mutes": {},
    "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00",
                    "allow_extreme": True},
    # A temporary place. When the date passes, the app goes back to the old place.
    "travel": {"place_key": "", "name": "", "until": "", "previous": ""},
    "voice": {"enabled": False, "extreme_only": False, "rate": 0},
    # Optional limits set by the user. Zero means off. Wind in km/h, rain in
    # mm/h, temperature in Celsius and pressure in hPa per 3 hours.
    "custom_rules": {"enabled": False, "wind": 60.0, "rain": 8.0,
                     "heat": 35.0, "cold": -10.0, "pressure_drop": 8.0},
    "briefing": {"enabled": False, "time": "07:30", "last": ""},
    # Repeat severe/extreme alerts until they are acknowledged.
    "alert_ack": {"enabled": True, "repeat_minutes": 5, "max_repeats": 0},
    "acknowledged_alerts": {},
    "alert_updates": True,
    "all_clear": True,
    # Outdoors feeds and thresholds.
    "river": {"radius_km": 80.0, "rise_m": 0.5},
    "coast": {"threshold_m": 0.3},
    "smoke": {"pm25_limit": 35.0},
    "garden": {"soil_min_pct": 15.0},
    "solar": {"enabled": True, "kwp": 1.0, "tilt": 30.0, "azimuth": 180.0,
              "low_kwh": 1.0, "performance": 0.85},
    "snooze_until": 0,
    "sound_enabled": True,
    "sound_volume": 85,
    "sounds": {k: "" for k in SOUND_KEYS},
    "window": {"w": 1220, "h": 780},
    "radar": {"zoom": 7, "colorblind": False},
    # Pollen types shown on the Health page and used for pollen alerts.
    "allergens": ["grass_pollen", "birch_pollen", "alder_pollen", "olive_pollen",
                  "ragweed_pollen", "mugwort_pollen"],
    "lightning_radius_km": 25,
    # Home weather station input (URL or local JSON file).
    "station": {"enabled": False, "source": ""},
    # Local automation webhook.
    "automation": {"enabled": False, "url": "", "min_severity": "severe"},
    # Alert signatures already sent to a webhook, kept across restarts.
    "automation_sent": [],
    # Read-only phone view on the local network.
    "phone_view": {"enabled": False, "port": 8765},
    # Saved forecast day values and detected changes, by place key.
    "forecast_snapshots": {},
    "forecast_changes": {},
    # Storm preparation checklist ticks, keyed by alert signature.
    "checklist_done": {},
    "mini": {"on": False, "x": None, "y": None},
    "autostart": False,
    "updates": {"check": True, "last": 0},
    "dismissed_alerts": {},
    "seen_alerts": {},
    # Last station-data check for the diary, keyed by place: {"day": "YYYY-MM-DD"}.
    "diary_observed": {},
}

SOURCE_LINES = (
    "Forecast & current conditions: Open-Meteo (open-meteo.com)",
    "Backup forecast source: MET Norway (met.no)",
    "River gauges: NOAA National Water Prediction Service (water.noaa.gov)",
    "Tides: NOAA CO-OPS (tidesandcurrents.noaa.gov)",
    "Tropical cyclones: NOAA National Hurricane Center (nhc.noaa.gov)",
    "Wildfire locations: NASA EONET (eonet.gsfc.nasa.gov)",
    "Soil, garden and solar forecast: Open-Meteo (open-meteo.com)",
    "Radar imagery: RainViewer (rainviewer.com)",
    "Map tiles: NASA GIBS (public domain)",
    "Official alerts: US NWS, US SPC, Environment Canada, DWD (Germany), MeteoAlarm (Europe), Bureau of Meteorology (Australia)",
    "Global disasters: GDACS (gdacs.org)",
    "Air, pollen and marine: Open-Meteo (open-meteo.com)",
    "Diary station data: Meteostat (meteostat.net)",
    "Lightning: GOES-19 GLM via WxAlerts.org (Americas and Atlantic)",
    "Space weather: NOAA SWPC (spaceweather.noaa.gov)",
    "Home station: your own weather station JSON feed (Ecowitt, Tempest or generic)",
)
