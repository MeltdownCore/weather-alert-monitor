"""Crash logging and safe automatic restart.

The windowed exe has no console. A fatal error would end the tray app with no
message, and alerts would stop. The app writes the error to the diagnostics log
and starts again. Restarts are limited to MAX_RESTARTS in WINDOW_SECONDS so a
repeating error cannot start the app forever.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import commands, config, diagnostics

MAX_RESTARTS = 3
WINDOW_SECONDS = 600.0
_TRACE_LIMIT = 6000
_CRASH_LOG_LIMIT = 200_000


def _format_trace(exc_type, exc, tb) -> str:
    try:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
    except Exception:
        text = f"{exc_type}: {exc}"
    return text.strip()[-_TRACE_LIMIT:]


def crash_log_path() -> Path:
    """Text file with the full traceback of each error (rotated at 200 KB)."""
    return config.DATA_DIR / "logs" / "crash.log"


def _write_crash_trace(text: str, path=None) -> None:
    path = Path(path) if path is not None else crash_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.exists() and path.stat().st_size + len(text.encode("utf-8")) > _CRASH_LOG_LIMIT:
                os.replace(path, path.with_name(path.name + ".1"))
        except OSError:
            pass
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text.rstrip() + "\n\n")
    except OSError:
        pass


def log_exception(event: str, exc_type, exc, tb, thread: str = "",
                  trace_path=None) -> None:
    """Write one error line to the diagnostics log and the full traceback to
    ``logs/crash.log`` (the diagnostics log cuts long fields to 300 chars)."""
    name = getattr(exc_type, "__name__", str(exc_type))
    trace = _format_trace(exc_type, exc, tb)
    diagnostics.log(event, error=f"{name}: {exc}", thread=thread, trace=trace)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    header = f"[{stamp}] {event}" + (f" thread={thread}" if thread else "")
    _write_crash_trace(header + "\n" + trace, trace_path)


def on_thread_exception(args) -> None:
    """threading.excepthook: a worker thread failed. The app keeps running."""
    try:
        if issubclass(args.exc_type, SystemExit):
            return
        name = getattr(getattr(args, "thread", None), "name", "") or ""
        log_exception("thread_exception", args.exc_type, args.exc_value,
                      args.exc_traceback, thread=name)
    except Exception:
        pass


def on_tk_error(exc_type, exc, tb) -> None:
    """Tk callback error (assigned to report_callback_exception).

    Tk keeps the window open after a callback error, so this only logs it.
    """
    try:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log_exception("ui_exception", exc_type, exc, tb)
        if sys.stderr is not None:
            traceback.print_exception(exc_type, exc, tb)
    except Exception:
        pass


def on_sys_exception(exc_type, exc, tb) -> None:
    """sys.excepthook: an error escaped the main thread."""
    try:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log_exception("crash", exc_type, exc, tb)
    except Exception:
        pass


def restart_state_path() -> Path:
    return config.DATA_DIR / "crash_restarts.json"


def allow_restart(path=None, now: float | None = None, limit: int = MAX_RESTARTS,
                  window: float = WINDOW_SECONDS) -> bool:
    """Record one restart attempt. False when too many happened recently."""
    path = Path(path) if path is not None else restart_state_path()
    now = time.time() if now is None else float(now)
    stamps: list[float] = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            stamps = [float(v) for v in raw if isinstance(v, (int, float))]
    except (OSError, ValueError):
        stamps = []
    stamps = [t for t in stamps if now - t < window]
    if len(stamps) >= max(1, int(limit)):
        return False
    stamps.append(now)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(stamps), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass
    return True


def _script_path() -> Path:
    if sys.argv and sys.argv[0]:
        return Path(sys.argv[0]).resolve()
    return Path.cwd() / "main.py"


def restart_command() -> list[str]:
    """Command line for a fresh copy of the app (without helper options)."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if (os.name == "nt" and pythonw.exists()) else exe
    return [str(runner), str(_script_path())]


def spawn_restart() -> bool:
    """Release the single-instance mutex and start the app again."""
    try:
        commands.release_single_instance()
    except Exception:
        pass
    try:
        command = restart_command()
        cwd = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
               else _script_path().parent)
        kwargs: dict = {"cwd": str(cwd), "close_fds": True}
        if os.name == "nt":
            # own process group, no console window
            kwargs["creationflags"] = 0x00000008 | 0x00000200
        subprocess.Popen(command, **kwargs)
        diagnostics.log("restart_started")
        return True
    except Exception as exc:
        diagnostics.log("restart_failed", error=str(exc))
        return False


def handle_fatal(exc: BaseException) -> bool:
    """Log a fatal error and start the app again when the limit allows."""
    try:
        log_exception("crash", type(exc), exc, exc.__traceback__)
    except Exception:
        pass
    try:
        if allow_restart():
            return spawn_restart()
        diagnostics.log("restart_blocked", reason="too many restarts")
    except Exception:
        pass
    return False
