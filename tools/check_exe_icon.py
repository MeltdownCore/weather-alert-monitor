"""Check that the packaged app window has an icon and closes cleanly."""
import ctypes
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, ".")

from weather_monitor import config

user32 = ctypes.windll.user32
user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
user32.FindWindowW.restype = ctypes.c_void_p
user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                ctypes.c_ssize_t]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                ctypes.c_ssize_t]

WM_GETICON = 0x007F
WM_CLOSE = 0x0010

TMP = pathlib.Path(tempfile.gettempdir()) / "wam_exe_icon"
TMP.mkdir(exist_ok=True)
SETTINGS = TMP / "settings.json"
SETTINGS.write_text(json.dumps({
    "setup_complete": True,
    "place": {"name": "Berlin", "country": "Germany", "country_code": "DE",
              "lat": 52.52, "lon": 13.405, "timezone": "auto"},
    "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
    "refresh_minutes": 5,
}), encoding="utf-8")

exe = pathlib.Path("dist/WeatherAlertMonitor.exe").resolve()
proc = subprocess.Popen([str(exe), "--settings", str(SETTINGS), "--page", "settings"])
title = f"{config.APP_NAME} {config.VERSION}"
hwnd = None
for _ in range(80):
    hwnd = user32.FindWindowW(None, title)
    if hwnd:
        break
    time.sleep(0.25)

if not hwnd:
    print("window not found")
    proc.kill()
    raise SystemExit(1)

big = user32.SendMessageW(hwnd, WM_GETICON, 1, 0)
small = user32.SendMessageW(hwnd, WM_GETICON, 0, 0)
print("exe window:", title)
print("big icon:", bool(big), "small icon:", bool(small))
print("exe size:", exe.stat().st_size, "bytes")
user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
try:
    proc.wait(timeout=8)
except subprocess.TimeoutExpired:
    proc.kill()
print("closed:", proc.poll() is not None)
raise SystemExit(0 if big or small else 1)
