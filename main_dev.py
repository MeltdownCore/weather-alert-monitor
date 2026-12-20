"""Weather Alert Monitor - developer copy entry point.

Builds the separate Director-enabled copy. It keeps its own data folder and
single-instance mutex, while the main window uses the normal app name, version
and labels. The normal entry point ``main.py`` is unchanged.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Keep the developer copy's settings, cache, history and scene separate from
# the normal app. Set this before importing anything that reads config paths.
if os.name == "nt":
    _root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
else:
    _root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
os.environ.setdefault("WAM_DATA_DIR", str(_root / "WeatherAlertMonitorDev"))

import main as entry  # noqa: E402
from weather_monitor import autostart, commands, config, devtools, toasts  # noqa: E402
from weather_monitor.ui.director import DirectorHost  # noqa: E402

# Use a separate Task Scheduler task and Run value so the developer copy never
# changes the normal app's start entry.
autostart.TASK_NAME = "WeatherAlertMonitorDev"
autostart.VALUE_NAME = "WeatherAlertMonitorDev"


def _uri_kind(value: str) -> str:
    """Return the command in a wam:// or wamdev:// link, or an empty string."""
    text = str(value or "").strip()
    if text.lower().startswith("wamdev:"):
        text = "wam" + text[6:]
    if text.lower().startswith("wam:"):
        return commands.parse_uri(text)
    return ""


def main() -> int:
    args = entry.parse_args(dev=True)

    if args.autostart_task:
        ok = autostart.apply_task_helper(args.autostart_task == "on", args.autostart_user)
        return 0 if ok else 1

    if args.apply_update:
        from weather_monitor import updater
        return updater.apply_helper(Path(args.apply_update),
                                    start=not args.apply_no_start)

    toasts.dpi_aware()
    store = devtools.ScenarioStore()
    devtools.install(store)

    if args.selftest:
        return entry.run_selftest(args)

    kind = _uri_kind(str(args.uri or ""))
    first = commands.claim_single_instance("WeatherAlertMonitorDev.Running")
    if kind:
        commands.queue_command(kind)
        if not first:
            return 0
    else:
        if not first:
            commands.queue_command("open")
            return 0

    from weather_monitor.app import WeatherApp

    toasts.set_process_aumid()
    app = WeatherApp(settings_path=Path(args.settings) if args.settings else None)
    entry._apply_icon(app)
    store.bind_app(app)
    host = DirectorHost(app, store)
    app._director_host = host

    def toggle_director(_event=None):
        host.toggle()
        return "break"

    app.bind_all("<Control-Shift-D>", toggle_director)
    app.bind_all("<Control-Shift-d>", toggle_director)
    if not args.no_director:
        app.after(350, host.open)
    if args.page:
        app.after(600, lambda: app.go_to(args.page))
    try:
        app.mainloop()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
