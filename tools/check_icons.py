"""Icon smoke test: window icon, dialog icons and taskbar app identity."""
import ctypes
import ctypes.wintypes as wintypes
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, ".")

from weather_monitor import config, toasts
from weather_monitor.app import WeatherApp
from weather_monitor.ui.settings_view import CustomThemeDialog, ToneDialog

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32
user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                ctypes.c_ssize_t]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetAncestor.restype = ctypes.c_void_p
shell32.GetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.POINTER(ctypes.c_wchar_p)]
shell32.GetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long

WM_GETICON = 0x007F
ICON_SMALL = 0
ICON_BIG = 1

TMP = pathlib.Path(tempfile.gettempdir()) / "wam_icons"
TMP.mkdir(exist_ok=True)
PATH = TMP / "settings.json"
PATH.write_text(json.dumps({
    "setup_complete": True,
    "place": {"name": "Berlin", "country": "Germany", "country_code": "DE",
              "lat": 52.52, "lon": 13.405},
}), encoding="utf-8")


def icons(window):
    hwnd = user32.GetAncestor(window.winfo_id(), 2) or window.winfo_id()
    return (user32.SendMessageW(hwnd, WM_GETICON, ICON_BIG, 0),
            user32.SendMessageW(hwnd, WM_GETICON, ICON_SMALL, 0))


app = WeatherApp(settings_path=PATH, demo=True)
app.update()
big, small = icons(app)
print("window big:", bool(big), "small:", bool(small))
print("source icon:", toasts.app_icon_path())
print("toast icon:", toasts._exe_path())
aumid = ctypes.c_wchar_p()
shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(aumid))
print("aumid:", aumid.value)

tone = ToneDialog(app, lambda: None)
tone.update()
print("tone dialog icon:", bool(icons(tone)[0] or icons(tone)[1]))
tone._close()
custom = CustomThemeDialog(app, lambda values: None)
custom.update()
print("theme dialog icon:", bool(icons(custom)[0] or icons(custom)[1]))
custom.destroy()
app.destroy()
