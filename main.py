"""Weather Alert Monitor - entry point."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

from weather_monitor import commands, config, toasts


def _apply_icon(window):
    path = config.resource_path("assets", "icon.ico")
    try:
        if path.exists():
            window.iconbitmap(default=str(path))
    except Exception:
        pass


def _write_demo_settings() -> Path:
    folder = Path(tempfile.gettempdir()) / "wam_selftest"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    data = {
        "setup_complete": True,
        "last_seen_version": config.VERSION,
        "place": {"name": "Berlin", "admin1": "Berlin", "country": "Germany",
                  "country_code": "DE", "lat": 52.52, "lon": 13.405, "timezone": "auto"},
        "units": {"temp": "c", "wind": "kmh", "pressure": "hpa"},
        "refresh_minutes": 5,
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def run_selftest(args) -> int:
    from weather_monitor.app import WeatherApp
    from weather_monitor.ui.screenshot import capture_client, capture_window

    shots = Path(args.shot or (Path(tempfile.gettempdir()) / "wam_shots"))
    shots.mkdir(parents=True, exist_ok=True)
    log_path = shots / "selftest.log"
    log_path.write_text(f"{config.APP_NAME} {config.VERSION} selftest\n", encoding="utf-8")

    def log(message: str) -> None:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(message + "\n")
        try:
            print(message)
        except Exception:
            pass
    settings_path = Path(args.settings) if args.settings else _write_demo_settings()
    toasts.set_process_aumid()
    app = WeatherApp(settings_path=settings_path, demo=True)
    _apply_icon(app)
    errors = []
    from PIL import Image as PILImage
    PILImage.init()
    formats = PILImage.registered_extensions()
    missing = [ext for ext in (".png", ".jpg", ".jpeg") if ext not in formats]
    if missing:
        errors.append([f"Pillow image formats are missing: {', '.join(missing)}\n"])
    app.report_callback_exception = lambda *exc: errors.append(traceback.format_exception(*exc))

    pages = ["dashboard", "radar", "forecast", "health", "alerts", "settings", "changelog"]
    state = {"i": 0}

    def shoot(name):
        app.update_idletasks()
        app.update()
        try:
            ok = capture_client(app, shots / f"{name}.png")
            log(f"shot {name}: {'ok' if ok else 'failed'}")
        except Exception as exc:
            log(f"shot {name} client error: {exc}")
            try:
                ok = capture_window(app.winfo_id(), shots / f"{name}.png")
                log(f"shot {name}: window capture {'ok' if ok else 'failed'}")
            except Exception as exc2:
                log(f"shot {name} failed: {exc2}")

    def step():
        if state["i"] >= len(pages):
            log(f"done, {len(errors)} UI errors")
            for err in errors[:5]:
                log("".join(err))
            app.after(200, app.destroy)
            return
        name = pages[state["i"]]
        app.go_to(name)
        state["i"] += 1
        app.after(2600, lambda n=name: (shoot(n), step()))

    app.after(5000, step)

    def watchdog():
        log("watchdog exit")
        app.destroy()

    app.after(42000, watchdog)
    app.mainloop()
    return 0 if not errors else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Weather Alert Monitor")
    parser.add_argument("--selftest", action="store_true", help="build the UI, screenshot it and exit")
    parser.add_argument("--shot", default="", help="folder for selftest screenshots")
    parser.add_argument("--settings", default="", help="use a different settings file")
    parser.add_argument("--page", default="", help="open a specific page on start")
    parser.add_argument("--apply-update", default="", help=argparse.SUPPRESS)
    parser.add_argument("--apply-no-start", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--autostart-task", choices=("on", "off"), default="",
                        help=argparse.SUPPRESS)
    parser.add_argument("--autostart-user", default="", help=argparse.SUPPRESS)
    parser.add_argument("uri", nargs="?", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.autostart_task:
        from weather_monitor import autostart
        ok = autostart.apply_task_helper(args.autostart_task == "on", args.autostart_user)
        return 0 if ok else 1

    if args.apply_update:
        from weather_monitor import updater
        return updater.apply_helper(Path(args.apply_update),
                                    start=not args.apply_no_start)

    toasts.dpi_aware()
    if args.selftest:
        return run_selftest(args)

    # A toast button launches "main.py wam://radar". Send it to the running app.
    uri_arg = str(args.uri or "").strip()
    uri = uri_arg if uri_arg.lower().startswith("wam:") else ""
    first = commands.claim_single_instance()
    if uri:
        kind = commands.parse_uri(uri)
        if kind:
            commands.queue_command(kind)
        if not first:
            return 0
    else:
        if not first:
            # The running app may be hidden in the tray. Bring its window back.
            commands.queue_command("open")
            return 0

    from weather_monitor.app import WeatherApp
    toasts.set_process_aumid()
    app = WeatherApp(settings_path=Path(args.settings) if args.settings else None)
    _apply_icon(app)
    if args.page:
        app.after(600, lambda: app.go_to(args.page))
    try:
        app.mainloop()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
