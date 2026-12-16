"""Offline checks for the close-to-tray prompt and tray behaviour (1.3.1).

Run with: python tools/check_131_close.py
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

base = Path(tempfile.gettempdir()) / "wam_131_appdata"
base.mkdir(parents=True, exist_ok=True)
os.environ["LOCALAPPDATA"] = str(base)

from weather_monitor import config, i18n  # noqa: E402
from weather_monitor.app import CloseDialog, WeatherApp  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


class FakeTray:
    """Stand-in for the notification-area icon. No Windows tray calls."""

    def __init__(self, *args, **kwargs):
        self.commands = queue.Queue()
        self.tooltip = ""
        self.started = False

    def start(self):
        self.started = True

    def set_tooltip(self, text):
        self.tooltip = text

    def stop(self):
        pass


def make_app(name):
    folder = Path(tempfile.gettempdir()) / f"wam_131_{name}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    path.write_text(json.dumps({
        "setup_complete": True,
        "last_seen_version": config.VERSION,
        "place": {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
                  "country_code": "DE", "lat": 52.52, "lon": 13.405,
                  "timezone": "Europe/Berlin"},
        "updates": {"check": False},
    }), encoding="utf-8")
    with patch("weather_monitor.app.tray.TrayIcon", FakeTray):
        app = WeatherApp(settings_path=path, demo=True)
    app.paused = True
    for _ in range(20):
        app.update_idletasks()
        app.update()
    return app


def finish():
    print()
    if failures:
        print(f"{len(failures)} failure(s): {failures}")
        raise SystemExit(1)
    print("0 failures")
    raise SystemExit(0)


def scenario_main():
    check("version is 1.3.1", config.VERSION == "1.3.1", config.VERSION)
    for code in ("en", "es", "de", "fr"):
        i18n.set_language(code)
        missing = [key for key in ("close.title", "close.body", "close.note",
                                   "close.tray", "close.close")
                   if not i18n.t(key) or i18n.t(key) == key]
        check(f"close dialog text exists in {code}", not missing, missing)
    i18n.set_language("en")

    app = make_app("main")
    try:
        check("app starts visible", app.state() != "withdrawn", app.state())
        check("mini window off by default", app.mini is None)
        check("tray icon was started", isinstance(app.tray, FakeTray) and app.tray.started)

        # 1. The window close button opens the question and does not quit.
        app.request_close()
        dialog = app._close_dialog
        check("close button opens the dialog", isinstance(dialog, CloseDialog)
              and bool(dialog.winfo_exists()))
        check("app stays open while the dialog shows",
              bool(app.winfo_exists()) and not app._closing)
        app.update()
        check("dialog offers tray, close and cancel",
              bool(dialog.tray_btn.winfo_exists()) and bool(dialog.close_btn.winfo_exists())
              and bool(dialog.cancel_btn.winfo_exists()))

        # 2. Cancel keeps the window open.
        dialog._cancel()
        app.update()
        check("cancel closes only the dialog", app._close_dialog is None and not app._closing)
        check("cancel keeps the window visible", app.state() != "withdrawn", app.state())

        # 3. A second close request reuses the open dialog.
        app.request_close()
        first = app._close_dialog
        app.request_close()
        check("second close request reuses the open dialog", app._close_dialog is first)
        app._close_dialog._cancel()
        app.update()

        # 4. Send to tray hides the window and keeps the app checking in the background.
        app.toggle_mini()
        app.update()
        check("mini window opens for the tray check", app.mini is not None)
        check("mini choice is saved", bool((app.settings.get("mini", {}) or {}).get("on")))
        app.request_close()
        dialog = app._close_dialog
        dialog._choose("tray")
        app.update()
        time.sleep(0.05)
        app.update()
        check("tray choice closes the dialog", app._close_dialog is None)
        check("tray choice hides the window", app.state() == "withdrawn", app.state())
        check("tray choice keeps the app running",
              bool(app.winfo_exists()) and not app._closing)
        check("tray choice keeps the mini choice on",
              bool((app.settings.get("mini", {}) or {}).get("on")))
        check("mini window hides with the main window", app.mini is None)
        check("refresh tick keeps running in the tray", app._tick_job is not None,
              app._tick_job)
        check("hidden flag is set", app._hidden_to_tray)
        app._broadcast()
        app.update_idletasks()
        check("tray tooltip still updates while hidden",
              app.tray is not None and "Weather Alert Monitor" in (app.tray.tooltip or ""),
              getattr(app.tray, "tooltip", ""))
        saved = json.loads(app.settings.path.read_text(encoding="utf-8"))
        check("window size is saved before hiding",
              int((saved.get("window") or {}).get("w", 0)) > 100, saved.get("window"))

        # 5. Open from the tray brings the window and the mini window back.
        app.tray.commands.put("open")
        app._poll_tray()
        app.update()
        check("open command restores the window", app.state() == "normal", app.state())
        check("open command clears the hidden flag", not app._hidden_to_tray)
        check("mini window returns after restore", app.mini is not None)
        if app.mini is not None:
            app.mini.close()
        app.update()

        # 6. Choose Close app in the dialog quits the app.
        app.request_close()
        dialog = app._close_dialog
        check("dialog opens for the close choice", isinstance(dialog, CloseDialog))
        if dialog is not None:
            dialog._choose("close")
        deadline = time.time() + 2.0
        while time.time() < deadline and not app._closing:
            try:
                app.update()
            except Exception:
                break
            time.sleep(0.02)
        check("close choice quits the app", app._closing and app._close_dialog is None)
    except Exception as exc:
        failures.append(f"main app flow: {exc}")
        print("FAIL main app flow:", repr(exc))
        try:
            app.destroy()
        except Exception:
            pass


def scenario_tray_quit():
    app = make_app("tray_quit")
    check("app starts before tray quit", not app._closing)
    app._handle_command("quit")
    check("tray quit closes the app at once",
          app._closing and app._close_dialog is None)


def scenario_no_tray():
    app = make_app("no_tray")
    check("app starts visible before close", app.state() != "withdrawn")
    app.tray = None
    app.request_close()
    check("no tray: close quits without a dialog",
          app._closing and app._close_dialog is None)


SCENARIOS = {"main": scenario_main, "tray_quit": scenario_tray_quit,
             "no_tray": scenario_no_tray}


def run_subprocess_scenario(name):
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--scenario", name],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    lines = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    for line in lines:
        if line.startswith(("ok ", "FAIL")):
            print(f"[{name}] {line}")
    ok = proc.returncode == 0 and not any(line.startswith("FAIL") for line in lines)
    detail = ""
    if not ok:
        detail = (proc.stderr or "").strip()[-300:] or (lines[-1] if lines else
                                                         f"exit {proc.returncode}")
    check(f"{name} scenario passes", ok, detail)


if __name__ == "__main__":
    if "--scenario" in sys.argv:
        idx = sys.argv.index("--scenario")
        SCENARIOS[sys.argv[idx + 1]]()
        finish()
    scenario_main()
    run_subprocess_scenario("tray_quit")
    run_subprocess_scenario("no_tray")
    # A second start sends "open" so a hidden app comes back from the tray.
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    check("second instance asks the running app to open", 'queue_command("open")' in main_src)
    finish()
