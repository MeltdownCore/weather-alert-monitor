"""Offline checks for the close-to-tray prompt, tray behaviour and toast links.

Run with: python tools/check_131_close.py
"""
from __future__ import annotations

import json
import os
import queue
import shutil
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

from weather_monitor import commands, config, i18n  # noqa: E402
from weather_monitor.alerts import Alert  # noqa: E402
from weather_monitor.app import WeatherApp  # noqa: E402
from weather_monitor.ui.close_dialog import CloseDialog  # noqa: E402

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
        self.hwnd = 1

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
    check("version is 1.5.5", config.VERSION == "1.5.5", config.VERSION)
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
        app.weather = {
            "current": {"temp": 12.0, "code": 96, "is_day": True, "precip": 0.0},
            "daily": {"tmax": [15.0], "tmin": [7.0]},
            "minutely": {"precip": []},
        }
        app.alerts = [Alert(id="t1", title="Test alert", category="thunderstorm", severity="minor")]
        app.toggle_mini()
        app.update()
        check("mini window opens for the tray check", app.mini is not None)
        check("mini window shows the larger card with weather art",
              app.mini is not None and (app.mini.W, app.mini.H) == (360, 212)
              and bool(app.mini.canvas.find_withtag("mini_art")),
              None if app.mini is None else len(app.mini.canvas.find_all()))
        if app.mini is not None:
            canvas = app.mini.canvas
            art_colors = set()
            for item in canvas.find_all():
                item_type = canvas.type(item)
                if item_type in ("oval", "rectangle", "polygon", "arc", "line", "text"):
                    art_colors.add(canvas.itemcget(item, "fill"))
                if item_type in ("oval", "rectangle", "polygon", "arc"):
                    art_colors.add(canvas.itemcget(item, "outline"))
            check("mini window has no blue art background",
                  not ({"#14325A", "#27496F"} & art_colors))
        check("mini alert strip and alert count are click targets",
              app.mini is not None and app.mini._in_alerts_area(100, 190)
              and app.mini._in_alerts_area(270, 22) and not app.mini._in_alerts_area(100, 100))
        if app.mini is not None:
            opened = []
            original_go_to = app.go_to
            app.go_to = lambda key, animate=True: opened.append(key)
            app.mini._drag = (0, 0)
            app.mini._down = (100, 190)
            app.mini._moved = False
            app.mini._release()
            app.go_to = original_go_to
            check("mini alert strip click opens the Alerts page", opened == ["alerts"], opened)
        check("mini choice is saved", bool((app.settings.get("mini", {}) or {}).get("on")))

        # The card grows with the text size and keeps every text line apart.
        app.status = "paused"
        from weather_monitor import theme as theme_mod
        for scale in (1.0, 1.25, 1.5):
            theme_mod.set_font_scale(scale)
            if app.mini is not None:
                app.mini.close()
                app.update()
            app.toggle_mini()
            app.update()
            mini = app.mini
            ok_size = mini is not None and (mini.W, mini.H) == (int(round(360 * scale)),
                                                                int(round(212 * scale)))
            overlaps = []
            boxes = []
            if mini is not None:
                for item in mini.canvas.find_all():
                    if mini.canvas.type(item) == "text":
                        box = mini.canvas.bbox(item)
                        if box:
                            boxes.append((mini.canvas.itemcget(item, "text"), box))
                # Tk text boxes include font leading; trim it to compare the ink area.
                def ink(box):
                    pad = (box[3] - box[1]) * 0.22
                    return (box[0], box[1] + pad, box[2], box[3] - pad)
                for i, (text_a, box_a) in enumerate(boxes):
                    for text_b, box_b in boxes[i + 1:]:
                        a, b = ink(box_a), ink(box_b)
                        if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                            overlaps.append((text_a, text_b))
            inside = bool(boxes) and all(
                box[0] >= 0 and box[1] >= 0 and box[2] <= mini.W and box[3] <= mini.H
                for _text, box in boxes) if mini is not None else False
            check(f"mini window fits text at {int(scale * 100)}%",
                  ok_size and inside and not overlaps,
                  overlaps[:2] if overlaps else (mini.W, mini.H) if mini else None)
        theme_mod.set_font_scale(1.0)
        if app.mini is not None:
            app.mini.close()
            app.update()
        app.toggle_mini()
        app.update()

        # Every language keeps the alert pill inside the card, with and without alerts.
        saved_alerts = app.alerts
        pill_ok, pill_detail = True, ""
        for alert_state in (saved_alerts, []):
            app.alerts = alert_state
            for code in ("en", "es", "de", "fr", "pt", "it", "nl", "pl"):
                i18n.set_language(code)
                if app.mini is not None:
                    app.mini.refresh()
                    app.update_idletasks()
                    x0, _y0, x1, _y1 = app.mini._pill_box
                    if not (app.mini.W - 190 <= x0 < x1 <= app.mini.W - 46):
                        pill_ok, pill_detail = False, (code, x0, x1, app.mini.W)
                        break
            if not pill_ok:
                break
        app.alerts = saved_alerts
        i18n.set_language("en")
        if app.mini is not None:
            app.mini.refresh()
        check("mini alert pill fits the card in all languages", pill_ok, pill_detail)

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


def scenario_tray_failed():
    app = make_app("tray_failed")
    app.tray.hwnd = None
    app.request_close()
    check("failed tray: close quits without a dialog",
          app._closing and app._close_dialog is None)


SCENARIOS = {"main": scenario_main, "tray_quit": scenario_tray_quit,
             "no_tray": scenario_no_tray, "tray_failed": scenario_tray_failed}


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


def check_main_arguments():
    """Run main.main() with a patched single-instance check and a fake app."""
    import main as main_module
    from weather_monitor import app as app_module

    def run_main(argv, first):
        with patch.object(main_module.toasts, "dpi_aware", lambda: None), \
             patch.object(main_module.toasts, "set_process_aumid", lambda: None), \
             patch.object(main_module.commands, "claim_single_instance", return_value=first), \
             patch.object(sys, "argv", argv):
            try:
                return main_module.main()
            except SystemExit as exc:
                return exc.code

    # A toast link while the app is running, possibly hidden in the tray.
    config.COMMAND_FILE.unlink(missing_ok=True)
    code = run_main(["main.py", "wam://radar"], first=False)
    check("wam:// link is accepted by the argument parser", code == 0, code)
    check("wam:// link reaches the running app", commands.take_command() == "radar")

    # A plain second start brings the hidden window back.
    config.COMMAND_FILE.unlink(missing_ok=True)
    code = run_main(["main.py"], first=False)
    check("second start returns cleanly", code == 0, code)
    check("second start asks the running app to open", commands.take_command() == "open")

    # A toast link on a cold start queues the command and starts the app.
    seen = {}

    class FakeApp:
        def __init__(self, settings_path=None, demo=False):
            seen["created"] = True

        def after(self, ms, callback):
            seen["after"] = ms

        def go_to(self, page):
            seen["page"] = page

        def mainloop(self):
            seen["loop"] = True

    config.COMMAND_FILE.unlink(missing_ok=True)
    with patch.object(app_module, "WeatherApp", FakeApp):
        code = run_main(["main.py", "wam://alerts", "--page", "alerts"], first=True)
    check("wam:// link is accepted on a cold start", code == 0, code)
    check("cold start queues the wam:// command", commands.take_command() == "alerts")
    check("cold start opens the app loop",
          bool(seen.get("created")) and bool(seen.get("loop")), seen)
    check("--page still schedules the start page", seen.get("after") == 600, seen)


if __name__ == "__main__":
    if "--scenario" in sys.argv:
        idx = sys.argv.index("--scenario")
        SCENARIOS[sys.argv[idx + 1]]()
        finish()
    scenario_main()
    run_subprocess_scenario("tray_quit")
    run_subprocess_scenario("no_tray")
    run_subprocess_scenario("tray_failed")
    check_main_arguments()
    for item in Path(tempfile.gettempdir()).glob("wam_131_*"):
        shutil.rmtree(item, ignore_errors=True)
    finish()
