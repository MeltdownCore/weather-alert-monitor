"""Single instance and wam:// command links from Windows toast buttons."""
from __future__ import annotations

import ctypes
import json
import os
import time
import urllib.parse

from . import config

_MUTEX = None
_KNOWN = ("open", "radar", "settings", "refresh", "mini", "snooze", "health", "alerts")


def parse_uri(value: str) -> str:
    raw = (value or "").strip()
    low = raw.lower()
    if low.startswith("wam://"):
        raw = raw[6:]
    elif low.startswith("wam:"):
        raw = raw[4:].lstrip("/")
    head, _sep, query = raw.partition("?")
    kind = head.split("/", 1)[0].strip().lower()
    if kind == "ack":
        ids = (urllib.parse.parse_qs(query).get("ids") or [""])[0]
        return ("ack:" + ids[:400]) if ids else ""
    return kind if kind in _KNOWN else ""


def queue_command(kind: str) -> None:
    if not kind:
        return
    try:
        tmp = config.COMMAND_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"cmd": kind, "at": time.time()}), encoding="utf-8")
        os.replace(tmp, config.COMMAND_FILE)
    except OSError:
        pass


def take_command() -> str:
    """Read and clear the command file. Old commands are ignored."""
    try:
        payload = json.loads(config.COMMAND_FILE.read_text(encoding="utf-8"))
        config.COMMAND_FILE.unlink(missing_ok=True)
    except (OSError, ValueError):
        return ""
    if not isinstance(payload, dict):
        return ""
    try:
        age = time.time() - float(payload.get("at", 0))
    except (TypeError, ValueError):
        age = 999
    kind = str(payload.get("cmd") or "")
    if age >= 180 or len(kind) > 500:
        return ""
    return kind if kind in _KNOWN or kind.startswith("ack:") else ""


def claim_single_instance(name: str = "WeatherAlertMonitor.Running") -> bool:
    """True when this process is the first one. Holds the handle for life."""
    global _MUTEX
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, ctypes.c_wchar_p(name))
    except Exception:
        return True
    if not handle:
        return True
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass
        _MUTEX = None
        return False
    _MUTEX = handle
    return True


def release_single_instance() -> None:
    """Close the mutex now, so a restarted copy can take it at once."""
    global _MUTEX
    handle = _MUTEX
    _MUTEX = None
    if handle and os.name == "nt":
        try:
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
        except Exception:
            pass
