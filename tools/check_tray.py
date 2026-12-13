"""Smoke test for the notification-area icon (Windows only)."""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from weather_monitor import config
from weather_monitor.tray import TrayIcon

labels = {"open": "Open", "refresh": "Refresh now", "mini": "Mini window",
          "pause": "Pause", "snooze": "Snooze 1 hour", "settings": "Settings",
          "quit": "Quit"}
icon = config.resource_path("assets", "icon.ico")
tray = TrayIcon(str(icon), "Weather Alert Monitor - tray test", labels)
tray.start()
time.sleep(2.0)
print("window:", bool(tray.hwnd))
tray.set_tooltip("Weather Alert Monitor - tooltip update")
time.sleep(1.0)
tray.stop()
time.sleep(0.8)
print("stopped:", tray.hwnd is None)
sys.exit(0 if tray.hwnd is None else 1)
