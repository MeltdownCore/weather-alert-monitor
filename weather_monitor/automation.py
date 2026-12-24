"""Local automation trigger: call a local web address when an alert fires.

The feature is opt-in and local.  A smart-home system (Home Assistant,
Node-RED) or a small script can listen on a local address and react to the
JSON POST, for example close blinds or switch on a warning light.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

SEVERITY_RANK = {"minor": 0, "moderate": 1, "severe": 2, "extreme": 3}
USER_AGENT = "WeatherAlertMonitor"


def validate_url(url: str) -> tuple[bool, str]:
    """Accept only http:// or https:// URLs with a host."""
    from . import i18n
    text = str(url or "").strip()
    if not text:
        return False, i18n.t("automation.err_empty")
    if any(ch.isspace() or ord(ch) < 32 for ch in text):
        return False, i18n.t("automation.err_spaces")
    try:
        parsed = urllib.parse.urlparse(text)
    except ValueError:
        return False, i18n.t("automation.err_invalid")
    if parsed.scheme.lower() not in ("http", "https"):
        return False, i18n.t("automation.err_scheme")
    try:
        host = parsed.hostname
        _ = parsed.port
    except ValueError:
        return False, i18n.t("automation.err_port")
    if not host:
        return False, i18n.t("automation.err_host")
    return True, "ok"


def _alert_field(alert, name: str, default=""):
    if isinstance(alert, dict):
        value = alert.get(name, default)
    else:
        value = getattr(alert, name, default)
    return default if value is None else value


def _place_label(alert, place=None) -> str:
    if isinstance(place, dict):
        parts = [str(place.get("name") or "").strip()]
        for key in ("admin1", "country"):
            value = str(place.get(key) or "").strip()
            if value and value.lower() != parts[0].lower():
                parts.append(value)
        label = ", ".join(p for p in parts if p)
        if label:
            return label
    elif isinstance(place, str) and place.strip():
        return place.strip()
    value = _alert_field(alert, "place", "")
    return str(value or "")


def build_payload(alert, place=None) -> dict:
    """Build a JSON-safe payload from an Alert-like object or dict."""
    return {
        "event": "weather_alert",
        "title": str(_alert_field(alert, "title", "")),
        "category": str(_alert_field(alert, "category", "other")),
        "severity": str(_alert_field(alert, "severity", "moderate")),
        "source": str(_alert_field(alert, "source", "")),
        "place": _place_label(alert, place),
        "headline": str(_alert_field(alert, "headline", "")),
        "description": str(_alert_field(alert, "description", "")),
        "instruction": str(_alert_field(alert, "instruction", "")),
        "onset": str(_alert_field(alert, "onset", "")),
        "ends": str(_alert_field(alert, "ends", "")),
        "timestamp": int(time.time()),
    }


def send_trigger(url: str, payload: dict, timeout: float = 5.0) -> tuple[bool, str]:
    """POST a JSON payload to the address.  Never raises."""
    ok, detail = validate_url(url)
    if not ok:
        return False, detail
    try:
        body = json.dumps(payload if isinstance(payload, dict) else {},
                          ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            str(url).strip(),
            data=body,
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=max(0.5, float(timeout))) as response:
            status = int(getattr(response, "status", 200) or 200)
            if 200 <= status < 300:
                return True, f"HTTP {status}"
            return False, f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        return False, str(reason)[:120] or "Connection failed"
    except (TimeoutError, OSError, ValueError) as exc:
        return False, str(exc)[:120] or "Connection failed"


def send_test(url: str) -> tuple[bool, str]:
    """Send a test trigger to prove the local listener works."""
    payload = {
        "event": "weather_alert_test",
        "title": "Test automation trigger",
        "category": "other",
        "severity": "moderate",
        "source": "Weather Alert Monitor",
        "place": "",
        "headline": "This is a test trigger from Weather Alert Monitor.",
        "description": "If you see this message, the local automation trigger works.",
        "instruction": "",
        "onset": "",
        "ends": "",
        "timestamp": int(time.time()),
    }
    return send_trigger(url, payload)


def _read_setting(settings, dotted: str, default=None):
    if settings is None:
        return default
    if hasattr(settings, "get"):
        try:
            value = settings.get(dotted)
            if value is not None:
                return value
        except Exception:
            pass
    node = settings if isinstance(settings, dict) else {}
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _automation_config(settings_or_dict) -> dict:
    if isinstance(settings_or_dict, dict):
        nested = settings_or_dict.get("automation")
        if isinstance(nested, dict):
            return nested
        if "enabled" in settings_or_dict or "url" in settings_or_dict:
            return settings_or_dict
    value = _read_setting(settings_or_dict, "automation", {})
    return value if isinstance(value, dict) else {}


def _signature(alert) -> str:
    if isinstance(alert, dict):
        return str(alert.get("id") or alert.get("signature") or alert.get("title") or "")
    signature = getattr(alert, "signature", None)
    if callable(signature):
        try:
            return str(signature())
        except Exception:
            pass
    return str(getattr(alert, "id", "") or getattr(alert, "title", "") or "")


def trigger_for_alert(settings_or_dict, alert, place=None, sent=None) -> tuple[bool, str]:
    """Send one alert if automation is on, the URL is valid and severity fits.

    ``sent`` is an optional set of alert signatures supplied by the caller,
    so the same alert does not trigger the local listener more than once.
    """
    cfg = _automation_config(settings_or_dict)
    if not cfg.get("enabled", False):
        return False, "off"
    url = str(cfg.get("url") or "").strip()
    ok, detail = validate_url(url)
    if not ok:
        return False, detail
    minimum = str(cfg.get("min_severity") or "minor").lower()
    floor = SEVERITY_RANK.get(minimum, 0)
    severity = str(_alert_field(alert, "severity", "moderate")).lower()
    if SEVERITY_RANK.get(severity, 1) < floor:
        return False, "below minimum severity"
    sig = _signature(alert)
    if sent is not None and sig:
        try:
            if sig in sent:
                return False, "already sent"
        except TypeError:
            pass
    result = send_trigger(url, build_payload(alert, place))
    if result[0] and sent is not None and sig:
        try:
            sent.add(sig)
        except TypeError:
            pass
    return result
