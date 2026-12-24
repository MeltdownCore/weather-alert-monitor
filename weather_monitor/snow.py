"""Snow and ice report built from the normalized Open-Meteo weather data.

All snow amounts are in centimetres, depths in centimetres, visibility in
metres and wind gusts in km/h. The functions are pure so they can be tested
without a network or a Tk window.
"""
from __future__ import annotations


def _nums(values) -> list:
    out = []
    for value in values or []:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out.append(float(value))
        else:
            out.append(None)
    return out


def _clean(values: list) -> list[float]:
    return [value for value in values if isinstance(value, (int, float))]


def _pad_nums(values, n: int) -> list:
    """Normalise one hourly list and pad short or missing series with None."""
    out = _nums(values)[:n]
    if len(out) < n:
        out.extend([None] * (n - len(out)))
    return out


def _sum(values: list, limit: int | None = None) -> float:
    part = values[:limit] if limit else values
    return round(sum(_clean(part)), 2)


def _max(values: list):
    clean = _clean(values)
    return max(clean) if clean else None


def _min(values: list):
    clean = _clean(values)
    return min(clean) if clean else None


def _window_max(values: list, window: int) -> tuple[float, int]:
    best, best_i = 0.0, 0
    vals = [v if isinstance(v, (int, float)) else 0.0 for v in values]
    for i in range(max(0, len(vals) - window + 1)):
        total = sum(vals[i:i + window])
        if total > best:
            best, best_i = total, i
    return round(best, 2), best_i


def _at(values: list, index: int):
    if 0 <= index < len(values):
        return values[index]
    return None


def _depth_cm(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value) * 100.0, 1)
    return None


def report(weather: dict | None) -> dict:
    """Return a complete snow/ice summary for the next days."""
    weather = weather if isinstance(weather, dict) else {}
    cur = weather.get("current") or {}
    hourly = weather.get("hourly") or {}
    daily = weather.get("daily") or {}
    times = [str(t) for t in (hourly.get("time") or [])]
    n = len(times)
    snow = _pad_nums(hourly.get("snow"), n)
    precip = _pad_nums(hourly.get("precip"), n)
    gust = _pad_nums(hourly.get("gust"), n)
    wind = _pad_nums(hourly.get("wind"), n)
    vis = _pad_nums(hourly.get("visibility"), n)
    temp = _pad_nums(hourly.get("temp"), n)
    code = _pad_nums(hourly.get("code"), n)
    depth = _pad_nums(hourly.get("snow_depth"), n)
    freezing = _pad_nums(hourly.get("freezing"), n)

    snow_24 = _sum(snow, 24)
    snow_48 = _sum(snow, 48)
    snow_6 = _sum(snow, 6)
    snow_12 = _sum(snow, 12)
    peak_1h = _max(snow[:24])
    peak_1h = peak_1h if peak_1h is not None else 0.0
    peak_1h_i = 0
    for i, value in enumerate(snow[:24]):
        if isinstance(value, (int, float)) and value >= peak_1h:
            peak_1h_i = i
            break
    peak_3h, peak_3h_i = _window_max(snow[:24], 3)

    daily_snow = _nums(daily.get("snow_sum"))
    snow_7d = _sum(daily_snow, 7) if daily_snow else _sum(snow, 168)

    daily_depth = [_depth_cm(v) for v in _nums(daily.get("snow_depth_max"))]
    hourly_depths = [_depth_cm(v) for v in depth]
    depth_now = _depth_cm(cur.get("snow_depth"))
    if depth_now is None:
        depth_now = hourly_depths[0] if hourly_depths else None
    max_depth = _max(daily_depth) if _clean([d for d in daily_depth if d is not None]) else _max(
        [d for d in hourly_depths if d is not None])

    snow_hours = [i for i in range(min(24, n)) if isinstance(snow[i], (int, float)) and snow[i] >= 0.1]
    gust_snow = [gust[i] for i in snow_hours if isinstance(gust[i], (int, float))]
    vis_snow = [vis[i] for i in snow_hours if isinstance(vis[i], (int, float))]
    peak_gust_snow = max(gust_snow) if gust_snow else None
    min_vis_snow = min(vis_snow) if vis_snow else None
    peak_gust_time = ""
    if snow_hours and peak_gust_snow is not None:
        for i in snow_hours:
            if isinstance(gust[i], (int, float)) and gust[i] >= peak_gust_snow:
                peak_gust_time = times[i] if i < len(times) else ""
                break

    freezing_valid = [(i, v) for i, v in enumerate(freezing[:48]) if isinstance(v, (int, float))]
    freezing_now = freezing_valid[0][1] if freezing_valid else None
    freezing_min = min((v for _i, v in freezing_valid), default=None)

    # Black ice / icy roads: freezing rain or rain/snow at or below zero.
    black_ice = "none"
    for i in range(min(24, n)):
        c = code[i]
        t = temp[i]
        p = precip[i]
        s = snow[i]
        if c in (56, 57, 66, 67):
            black_ice = "high"
            break
        if isinstance(t, (int, float)) and t <= 0.5:
            if isinstance(c, (int, float)) and 71 <= c <= 77:
                if s is not None and s >= 0.5:
                    black_ice = "moderate" if black_ice == "none" else black_ice
            if isinstance(p, (int, float)) and p >= 0.3:
                level = "high" if p >= 2.0 else "moderate"
                if level == "high" or black_ice == "none":
                    black_ice = level
    cur_code = cur.get("code")
    cur_temp = cur.get("temp")
    cur_precip = cur.get("precip")
    if cur_code in (56, 57, 66, 67):
        black_ice = "high"
    elif (isinstance(cur_temp, (int, float)) and cur_temp <= 0.5
          and isinstance(cur_precip, (int, float)) and cur_precip >= 0.3):
        if cur_precip >= 2.0:
            black_ice = "high"
        elif black_ice == "none":
            black_ice = "moderate"

    # Blowing snow: strong wind while snow falls or snow lies on the ground.
    blow_gust = None
    for i in range(min(24, n)):
        t = temp[i]
        s = snow[i]
        d = depth_now if depth_now is not None else (hourly_depths[0] if hourly_depths else None)
        has_snow = (isinstance(s, (int, float)) and s >= 0.1) or (isinstance(d, (int, float)) and d >= 1.0)
        if has_snow and (not isinstance(t, (int, float)) or t <= 1.5) and isinstance(gust[i], (int, float)):
            blow_gust = gust[i] if blow_gust is None else max(blow_gust, gust[i])
    blowing = "none"
    if blow_gust is not None:
        if blow_gust >= 60:
            blowing = "high"
        elif blow_gust >= 40:
            blowing = "moderate"
        elif blow_gust >= 25:
            blowing = "low"

    squall = bool(peak_1h >= 2.0 and peak_gust_snow is not None and peak_gust_snow >= 50
                  and min_vis_snow is not None and min_vis_snow <= 1000)
    blizzard = bool(snow_24 >= 2.0 and peak_gust_snow is not None and peak_gust_snow >= 60
                    and min_vis_snow is not None and min_vis_snow <= 800)
    ice_storm = black_ice == "high" and any(
        code[i] in (56, 57, 66, 67) for i in range(min(24, n)))

    if blizzard or ice_storm or snow_24 >= 30:
        risk = "extreme"
    elif snow_24 >= 10 or snow_6 >= 5 or snow_12 >= 7:
        risk = "severe"
    elif snow_24 >= 4 or squall or blowing == "high":
        risk = "moderate"
    elif snow_24 >= 0.5 or snow_48 >= 1.0 or blowing in ("low", "moderate") or black_ice in ("moderate", "high"):
        risk = "low"
    else:
        risk = "none"

    return {
        "next_24h_cm": snow_24,
        "next_48h_cm": snow_48,
        "next_6h_cm": snow_6,
        "next_12h_cm": snow_12,
        "week_cm": snow_7d,
        "today_cm": round(daily_snow[0], 2) if daily_snow and daily_snow[0] is not None else 0.0,
        "depth_now_cm": depth_now,
        "max_depth_cm": max_depth,
        "peak_1h_cm": round(peak_1h, 2),
        "peak_1h_time": times[peak_1h_i] if times else "",
        "peak_3h_cm": peak_3h,
        "peak_3h_time": times[peak_3h_i] if times else "",
        "peak_gust_snow_kmh": round(peak_gust_snow, 1) if peak_gust_snow is not None else None,
        "peak_gust_snow_time": peak_gust_time,
        "min_vis_snow_m": round(min_vis_snow, 0) if min_vis_snow is not None else None,
        "freezing_level_now_m": round(freezing_now, 0) if freezing_now is not None else None,
        "freezing_level_min_m": round(freezing_min, 0) if freezing_min is not None else None,
        "black_ice_risk": black_ice,
        "blowing_snow_risk": blowing,
        "blowing_snow_gust_kmh": round(blow_gust, 1) if blow_gust is not None else None,
        "squall": squall,
        "blizzard": blizzard,
        "ice_storm": ice_storm,
        "risk": risk,
    }


def has_snow(report_data: dict | None) -> bool:
    data = report_data or {}
    return bool((data.get("next_48h_cm") or 0) >= 0.1
                or (data.get("depth_now_cm") or 0) >= 1.0
                or (data.get("black_ice_risk") in ("moderate", "high")))


def brief_text(weather: dict | None) -> str:
    """Short one-line snow summary for briefings and phone view."""
    from . import i18n
    data = report(weather)
    parts = []
    if data["next_24h_cm"] >= 0.1:
        parts.append(i18n.t("snow.brief_24h", cm=f"{data['next_24h_cm']:.1f}"))
    elif data["next_48h_cm"] >= 0.1:
        parts.append(i18n.t("snow.brief_48h", cm=f"{data['next_48h_cm']:.1f}"))
    if isinstance(data.get("depth_now_cm"), (int, float)) and data["depth_now_cm"] >= 1:
        parts.append(i18n.t("snow.brief_depth", cm=f"{data['depth_now_cm']:.0f}"))
    if data["risk"] not in ("none", "low"):
        parts.append(i18n.t("snow.brief_risk", risk=data["risk"]))
    if data["black_ice_risk"] in ("moderate", "high"):
        parts.append(i18n.t("snow.brief_ice", risk=data["black_ice_risk"]))
    return " · ".join(parts)
