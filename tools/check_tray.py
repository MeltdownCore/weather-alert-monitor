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
# A rebuilt tray must work after the previous tray thread exited (UI rebuild).
rebuilt_ok = True
for index in range(2):
    tray = TrayIcon(str(icon), f"Weather Alert Monitor - rebuild {index}", labels)
    tray.start()
    time.sleep(0.3)
    ok = bool(tray.hwnd)
    tray.set_tooltip(f"Weather Alert Monitor - rebuild {index} tip")
    time.sleep(0.3)
    tray.stop()
    time.sleep(0.5)
    rebuilt_ok = rebuilt_ok and ok and tray.hwnd is None
print("rebuilt:", rebuilt_ok)
sys.exit(0 if tray.hwnd is None and rebuilt_ok else 1)
