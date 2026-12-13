"""Load eight places and confirm the cap and parallel fetch."""
import json
import pathlib
import queue
import sys
import tempfile
import time

sys.path.insert(0, ".")

from weather_monitor.app import WeatherApp
from weather_monitor.store import Settings

TMP = pathlib.Path(tempfile.gettempdir()) / "wam_places"
TMP.mkdir(exist_ok=True)
PATH = TMP / "settings.json"

places = [
    {"name": "New York", "country": "United States", "country_code": "US", "lat": 40.7128, "lon": -74.006},
    {"name": "Berlin", "country": "Germany", "country_code": "DE", "lat": 52.52, "lon": 13.405},
    {"name": "London", "country": "United Kingdom", "country_code": "GB", "lat": 51.5072, "lon": -0.1276},
    {"name": "Paris", "country": "France", "country_code": "FR", "lat": 48.8566, "lon": 2.3522},
    {"name": "Lisbon", "country": "Portugal", "country_code": "PT", "lat": 38.7223, "lon": -9.1393},
    {"name": "Tokyo", "country": "Japan", "country_code": "JP", "lat": 35.6762, "lon": 139.6503},
    {"name": "Sydney", "country": "Australia", "country_code": "AU", "lat": -33.8688, "lon": 151.2093},
    {"name": "Toronto", "country": "Canada", "country_code": "CA", "lat": 43.6532, "lon": -79.3832},
]
PATH.write_text(json.dumps({
    "setup_complete": True, "place": places[0], "places": places,
}), encoding="utf-8")

settings = Settings(PATH)
print("capped from 8:", len(settings.places))
settings.set_place({"name": "Ninth", "country": "Nowhere", "country_code": "XX",
                    "lat": 1.0, "lon": 1.0})
print("capped after add:", len(settings.places))
PATH.write_text(json.dumps({
    "setup_complete": True, "place": places[0], "places": places,
}), encoding="utf-8")

app = WeatherApp(settings_path=PATH, demo=True)
app.withdraw()
try:
    t0 = time.time()
    app._fetch_job(1, app.settings.watch_places())
    kind, seq, payload = app.queue.get(timeout=60)
    elapsed = time.time() - t0
    active = payload.get("active") or {}
    keys = [app.settings.place_key(p) for p in app.settings.watch_places()]
    print("elapsed:", round(elapsed, 1), "s")
    print("watched:", len(keys), "results:", len(payload.get("others") or {}) + 1)
    print("active weather:", bool(active.get("weather")), "air:", bool(active.get("air")))
    print("all places returned:", all((payload.get("others") or {}).get(k) for k in keys[1:]))
finally:
    app.destroy()
