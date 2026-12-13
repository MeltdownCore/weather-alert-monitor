"""Checks for themes, tsunami and country tones."""
import pathlib
import sys

sys.path.insert(0, ".")

from weather_monitor import alerts, config, sounds, theme
from weather_monitor.store import Settings

FAILS = []


def check(name, ok, detail=""):
    print(("OK   " if ok else "FAIL ") + name + ((" -> " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


# themes
for name in theme.THEME_ORDER:
    applied = theme.apply(name)
    check(f"theme {name}", applied == name and theme.BG.startswith("#") and theme.ACCENT.startswith("#"),
          (theme.BG, theme.ACCENT))
theme.apply("graphite")
check("sharp corners default", theme.radius(18) == 0, theme.CORNER)
theme.apply("custom", {"bg": "#101820", "card": "#18222C", "accent": "#FFCC00", "text": "#FFFFFF",
                       "muted": "#8899AA", "corner": 0.35})
check("custom theme colours", theme.ACCENT == "#FFCC00" and theme.radius(20) == 7, theme.CORNER)
theme.apply("graphite")

# tsunami mapping
check("categorize tsunami", alerts.categorize("Tsunami Warning", "") == "tsunami")
gdacs = alerts.from_gdacs({"type": "TS", "alertlevel": "Red", "name": "Test tsunami",
                           "description": "A tsunami is possible", "id": "ts1"})
check("gdacs tsunami", gdacs.category == "tsunami" and gdacs.icon == "wave", gdacs.category)
check("tsunami sound key", alerts.sound_for("tsunami") == "tsunami")

# country emergency tones
settings = Settings(pathlib.Path(config.DATA_DIR) / "v11_check.json")
settings.set("sound_enabled", True)
settings.set("emergency_tone", True)
settings.set("sounds.tornado", "")
settings.set("sounds.tornado", "")
for code in ("US", "JP", "GB", "DE"):
    path = sounds.emergency_tone(code)
    ms = sounds.probe_duration(path)
    check(f"emergency tone {code}", path is not None and ms > 1200, f"{path} {ms} ms")
    settings.set_place({"name": "Test", "country_code": code, "lat": 1.0, "lon": 1.0})
    resolved = sounds.resolve_sound("tornado", settings)
    check(f"resolve uses tone {code}",
          resolved is not None and resolved.name.startswith(f"emergency_{code}_"),
          resolved.name if resolved else None)

settings.set("emergency_tone", False)
resolved = sounds.resolve_sound("tornado", settings)
check("tone can be turned off", resolved.name == "tornado.wav", resolved.name if resolved else None)
settings.set("sound_enabled", False)
check("mute wins", sounds.resolve_sound("tornado", settings) is None)

pathlib.Path(config.DATA_DIR, "v11_check.json").unlink(missing_ok=True)
print("\nFAILED:" if FAILS else "\nALL CHECKS PASSED", ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
