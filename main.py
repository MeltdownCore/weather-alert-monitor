"""Weather Alert Monitor - entry point."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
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

    pages = ["dashboard", "radar", "forecast", "outdoors", "health", "alerts",
             "settings", "changelog"]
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


class CliArgs:
    """Small argument holder (keeps argparse and its extra modules out of the exe)."""

    __slots__ = ("selftest", "shot", "settings", "page", "apply_update",
                 "apply_no_start", "autostart_task", "autostart_user", "uri",
                 "no_director")

    def __init__(self, **values):
        for key, value in values.items():
            setattr(self, key, value)


def parse_args(argv=None, dev: bool = False) -> CliArgs:
    """Parse the small command line used by the app and its helper modes."""
    tokens = list(sys.argv[1:] if argv is None else argv)
    values = {"selftest": False, "shot": "", "settings": "", "page": "",
              "apply_update": "", "apply_no_start": False, "autostart_task": "",
              "autostart_user": "", "uri": "", "no_director": False}
    value_flags = {"--shot": "shot", "--settings": "settings", "--page": "page",
                   "--apply-update": "apply_update",
                   "--autostart-user": "autostart_user",
                   "--autostart-task": "autostart_task"}
    flags = {"--selftest": "selftest", "--apply-no-start": "apply_no_start"}
    if dev:
        flags["--no-director"] = "no_director"
    uri_seen = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        option, equals, inline = token.partition("=")
        if token in flags:
            values[flags[token]] = True
        elif option in value_flags and (equals or token in value_flags):
            if equals:
                value = inline
            else:
                index += 1
                if index >= len(tokens):
                    print(f"error: argument {token}: expected one argument", file=sys.stderr)
                    raise SystemExit(2)
                value = tokens[index]
            name = value_flags[option]
            if name == "autostart_task" and value not in ("on", "off"):
                print(f"error: argument --autostart-task: invalid choice: {value!r} "
                      "(choose 'on' or 'off')", file=sys.stderr)
                raise SystemExit(2)
            values[name] = value
        elif token in ("-h", "--help"):
            print("Weather Alert Monitor\n\n"
                  "Usage: WeatherAlertMonitor.exe [options] [wam://link]")
            raise SystemExit(0)
        elif token.startswith("-"):
            print(f"error: unrecognized arguments: {token}", file=sys.stderr)
            raise SystemExit(2)
        elif not uri_seen:
            values["uri"] = token
            uri_seen = True
        else:
            print(f"error: unrecognized arguments: {token}", file=sys.stderr)
            raise SystemExit(2)
        index += 1
    return CliArgs(**values)


def main() -> int:
    args = parse_args()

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

    from weather_monitor import crash
    from weather_monitor.app import WeatherApp
    toasts.set_process_aumid()
    old_sys_hook, old_thread_hook = sys.excepthook, threading.excepthook
    sys.excepthook = crash.on_sys_exception
    threading.excepthook = crash.on_thread_exception
    try:
        app = WeatherApp(settings_path=Path(args.settings) if args.settings else None)
        _apply_icon(app)
        app.report_callback_exception = crash.on_tk_error
        if args.page:
            app.after(600, lambda: app.go_to(args.page))
        try:
            app.mainloop()
        except KeyboardInterrupt:
            pass
    except SystemExit:
        raise
    except BaseException as exc:  # keep the tray app alive: log and restart
        crash.handle_fatal(exc)
        return 1
    finally:
        sys.excepthook = old_sys_hook
        threading.excepthook = old_thread_hook
    return 0


if __name__ == "__main__":
    sys.exit(main())
