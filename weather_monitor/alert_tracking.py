"""Track warning updates, cancellations and all-clear storm recaps.

The functions in this module are pure and accept plain dictionaries, so they
can be tested without a Tk window or the network.
"""
from __future__ import annotations

from . import i18n
from .theme import SEVERITY_LABEL, SEVERITY_RANK
from .utils import fmt_speed, speed_unit_label, truncate


def _rank(severity) -> int:
    return SEVERITY_RANK.get(str(severity or "moderate").lower(), 1)


def _stamp(value) -> str:
    return str(value or "").replace("T", " ")[:16]


def alert_row(alert) -> dict:
    """A JSON-safe row for the alert state file."""
    return {
        "id": alert.signature(), "title": alert.title,
        "severity": alert.severity, "source": alert.source,
        "place": alert.place or "", "category": alert.category,
        "derived": bool(alert.derived),
        "headline": alert.headline or "", "ends": alert.ends or "",
    }


def diff_previous(previous: list | None, alerts: list, last_check: float = 0.0,
                  now: float | None = None, max_gap: float = 12 * 3600,
                  ignore_sources=None) -> list[dict]:
    """Return official warning update and cancel events.

    ``previous`` is the list stored after the last check. Old state rows do
    not have ``headline`` or ``ends``; missing fields never count as a change.
    A long gap (app closed for more than ``max_gap`` seconds) suppresses
    notices so stale cancellations are not sent on start.
    """
    if not previous or not isinstance(previous, list):
        return []
    import time as _time
    now = _time.time() if now is None else float(now)
    try:
        last = float(last_check or 0)
    except (TypeError, ValueError):
        last = 0.0
    if last and now - last > max_gap:
        return []
    ignore = {str(source) for source in (ignore_sources or [])}
    prev = {}
    for row in previous:
        if not isinstance(row, dict):
            continue
        sig = str(row.get("id") or "")
        if not sig or row.get("derived") or str(row.get("source") or "") in ignore:
            continue
        prev[sig] = row
    current = {}
    for alert in alerts or []:
        if getattr(alert, "derived", False):
            continue
        if str(getattr(alert, "source", "") or "") in ignore:
            continue
        current[alert.signature()] = alert
    events: list[dict] = []
    matched_prev: set[str] = set()
    for sig, alert in current.items():
        old = prev.get(sig)
        renamed_from = ""
        if not old:
            extra = getattr(alert, "extra", None)
            refs = extra.get("references") if isinstance(extra, dict) else None
            for ref in refs or []:
                ref_sig = str(ref or "")
                if ref_sig in prev:
                    old = prev[ref_sig]
                    renamed_from = ref_sig
                    matched_prev.add(ref_sig)
                    break
        if not old:
            continue
        changes = []
        if _rank(old.get("severity")) != _rank(alert.severity):
            changes.append("severity")
        if "title" in old and str(old.get("title") or "") and old.get("title") != alert.title:
            changes.append("title")
        if "headline" in old and str(old.get("headline") or "") != (alert.headline or ""):
            if old.get("headline") or alert.headline:
                changes.append("headline")
        if "ends" in old and str(old.get("ends") or "") != (alert.ends or ""):
            changes.append("ends")
        if changes or renamed_from:
            event = {"kind": "updated", "sig": sig, "before": old,
                     "after": alert_row(alert), "changes": changes}
            if renamed_from:
                event["renamed_from"] = renamed_from
            events.append(event)
    for sig, old in prev.items():
        if sig in current or sig in matched_prev:
            continue
        events.append({"kind": "canceled", "sig": sig, "before": old, "after": None,
                       "changes": []})
    return events


def update_message(event: dict, severity_labels: dict | None = None) -> tuple[str, str, str]:
    """Return (title, body, severity) for a warning update notice."""
    labels = severity_labels or SEVERITY_LABEL
    before = event.get("before") or {}
    after = event.get("after") or {}
    title = i18n.t("alerts.update_title", title=str(after.get("title") or before.get("title") or "Alert"))
    parts = []
    for change in event.get("changes") or []:
        if change == "severity":
            parts.append(i18n.t("alerts.update_severity",
                                before=labels.get(str(before.get("severity") or ""), str(before.get("severity") or "")),
                                after=labels.get(str(after.get("severity") or ""), str(after.get("severity") or ""))))
        elif change == "headline":
            parts.append(i18n.t("alerts.update_headline",
                                headline=truncate(str(after.get("headline") or "—"), 150)))
        elif change == "ends":
            ends = _stamp(after.get("ends"))
            parts.append(i18n.t("alerts.update_ends", ends=ends or "—"))
        elif change == "title":
            parts.append(i18n.t("alerts.update_headline",
                                headline=truncate(str(after.get("title") or ""), 150)))
    return title, " · ".join(parts) or str(after.get("headline") or before.get("headline") or ""), \
        str(after.get("severity") or before.get("severity") or "moderate")


def cancel_message(event: dict) -> tuple[str, str, str]:
    """Return (title, body, severity) for a cancelled warning notice."""
    before = event.get("before") or {}
    title = i18n.t("alerts.cancel_title", title=str(before.get("title") or "Alert"))
    detail = str(before.get("place") or before.get("source") or "").strip()
    body = i18n.t("alerts.cancel_body", detail=detail or i18n.t("alerts.cancel_default"))
    headline = truncate(str(before.get("headline") or ""), 140)
    if headline:
        body = f"{body} · {headline}"
    return title, body, str(before.get("severity") or "moderate")


def _fmt_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds or 0))
    if seconds < 60:
        return f"{int(seconds)} s"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {minutes} min"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h"


def recap_message(record: dict, settings=None) -> tuple[str, str, str]:
    """Return (title, body, severity) for an ended severe alert."""
    title = i18n.t("alerts.recap_title", title=str(record.get("title") or "Alert"))
    try:
        first = float(record.get("first_seen") or 0)
        last = float(record.get("last_seen") or 0)
    except (TypeError, ValueError):
        first, last = 0.0, 0.0
    parts = []
    if first and last and last >= first:
        parts.append(i18n.t("alerts.recap_duration", duration=_fmt_duration(last - first)))
    wind_unit = "kmh"
    if settings is not None:
        try:
            wind_unit = settings.wind_unit()
        except Exception:
            wind_unit = "kmh"
    gust = record.get("peak_gust")
    if isinstance(gust, (int, float)):
        parts.append(i18n.t("alerts.recap_gust",
                            gust=f"{fmt_speed(gust, wind_unit)} {speed_unit_label(wind_unit)}"))
    rain = record.get("peak_rain")
    if isinstance(rain, (int, float)):
        parts.append(i18n.t("alerts.recap_rain", rain=f"{rain:.1f}"))
    forecast = record.get("forecast_gust")
    if isinstance(forecast, (int, float)):
        parts.append(i18n.t("alerts.recap_forecast",
                            gust=f"{fmt_speed(forecast, wind_unit)} {speed_unit_label(wind_unit)}"))
    place = str(record.get("place") or "").strip()
    if place:
        parts.insert(0, place)
    body = " · ".join(parts) or i18n.t("alerts.recap_default")
    return title, body, str(record.get("severity") or "severe")


def _peak_context(weather: dict | None, station: dict | None) -> tuple:
    cur = (weather or {}).get("current") or {}
    daily = (weather or {}).get("daily") or {}
    hourly = (weather or {}).get("hourly") or {}
    st = station if isinstance(station, dict) and station.get("ok", True) else {}
    gust_now = None
    for value in (st.get("gust_kmh"), cur.get("gust")):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            gust_now = float(value) if gust_now is None else max(gust_now, float(value))
    rain_now = None
    for value in (st.get("rain_mm"), cur.get("precip"), cur.get("rain")):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            rain_now = float(value) if rain_now is None else max(rain_now, float(value))
    forecast_gust = None
    gust_daily = daily.get("gust_max") or []
    if gust_daily and isinstance(gust_daily[0], (int, float)):
        forecast_gust = float(gust_daily[0])
    else:
        hourly_gust = [v for v in (hourly.get("gust") or [])[:24]
                       if isinstance(v, (int, float))]
        if hourly_gust:
            forecast_gust = float(max(hourly_gust))
    return gust_now, rain_now, forecast_gust


def should_recap(record: dict | None) -> bool:
    """Only recap severe or extreme alerts that were actually delivered."""
    return (isinstance(record, dict) and bool(record.get("notified"))
            and _rank(record.get("severity")) >= 2)


def update_records(records: dict | None, alerts: list, weather: dict | None = None,
                   station: dict | None = None, now: float | None = None,
                   previous_sigs: set[str] | None = None,
                   skip_ended: bool = False, ignore_sources=None,
                   renames: dict | None = None,
                   weather_by_place: dict | None = None,
                   station_by_place: dict | None = None) -> tuple[dict, list[dict]]:
    """Update per-alert records and return (new_records, ended_records)."""
    import time as _time
    now = _time.time() if now is None else float(now)
    ignore = {str(source) for source in (ignore_sources or [])}
    out = {k: dict(v) for k, v in (records or {}).items() if isinstance(v, dict)}
    for new_sig, old_sig in (renames or {}).items():
        if old_sig in out and new_sig not in out:
            out[new_sig] = out.pop(old_sig)
    active = set()
    base_ctx = _peak_context(weather, station)
    ctx_cache: dict[str, tuple] = {}

    def alert_context(alert):
        if weather_by_place is None and station_by_place is None:
            return base_ctx
        extra = getattr(alert, "extra", None)
        place_key = str(extra.get("place_key") or "") if isinstance(extra, dict) else ""
        if not place_key:
            return base_ctx
        if place_key not in ctx_cache:
            place_weather = (weather_by_place or {}).get(place_key)
            place_station = (station_by_place or {}).get(place_key)
            ctx_cache[place_key] = _peak_context(
                place_weather if isinstance(place_weather, dict) else None,
                place_station if isinstance(place_station, dict) else None)
        return ctx_cache[place_key]

    for alert in alerts or []:
        sig = alert.signature()
        active.add(sig)
        rec = out.get(sig) or {"first_seen": now}
        rec.update({
            "title": alert.title, "severity": alert.severity,
            "category": alert.category, "source": alert.source,
            "place": alert.place or "", "derived": bool(alert.derived),
            "headline": alert.headline or "", "ends": alert.ends or "",
            "last_seen": now,
        })
        rec.setdefault("first_seen", now)
        gust_now, rain_now, forecast_gust = alert_context(alert)
        if gust_now is not None and alert.rank >= 2:
            old = rec.get("peak_gust")
            rec["peak_gust"] = round(max(float(old or 0), gust_now), 1)
        if rain_now is not None and alert.rank >= 2:
            old = rec.get("peak_rain")
            rec["peak_rain"] = round(max(float(old or 0), rain_now), 1)
        if forecast_gust is not None and alert.rank >= 2:
            old = rec.get("forecast_gust")
            rec["forecast_gust"] = round(max(float(old or 0), forecast_gust), 1)
        out[sig] = rec
    ended = []
    for sig, rec in list(out.items()):
        if sig in active:
            continue
        if str(rec.get("source") or "") in ignore:
            # Keep the record while this official feed is unreachable.
            continue
        out.pop(sig, None)
        if previous_sigs is not None and sig not in previous_sigs:
            continue
        if skip_ended:
            continue
        ended.append(rec)
    # Drop stale records for alerts that are no longer active.
    out = {k: v for k, v in out.items()
           if k in active or str(v.get("source") or "") in ignore
           or now - float(v.get("last_seen") or now) < 3600}
    ended = [rec for rec in ended if rec.get("last_seen")]
    return out, ended
