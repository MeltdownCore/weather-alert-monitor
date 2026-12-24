"""Small helpers: formatting, math, colours, easing."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone


# ---------------------------------------------------------------- easing / math
def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1 - (1 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out_back(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def pulse(t: float, speed: float = 1.0) -> float:
    """0..1 breathing value from a monotonic timer value."""
    return 0.5 + 0.5 * math.sin(t * speed)


# ---------------------------------------------------------------- colours
def hex_to_rgb(h: str):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb) -> str:
    r, g, b = (int(clamp(round(c), 0, 255)) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def mix(c1: str, c2: str, t: float) -> str:
    t = clamp(t, 0.0, 1.0)
    a, b = hex_to_rgb(c1), hex_to_rgb(c2)
    return rgb_to_hex(tuple(lerp(a[i], b[i], t) for i in range(3)))


def lighten(color: str, amount: float) -> str:
    return mix(color, "#ffffff", amount)


def darken(color: str, amount: float) -> str:
    return mix(color, "#000000", amount)


def with_alpha(color: str, alpha: float) -> str:
    """Blend a colour toward the app background (Tk has no alpha)."""
    return mix(color, "#0B1020", 1 - clamp(alpha, 0, 1))


# ---------------------------------------------------------------- units
def c_to_f(c: float) -> float:
    return c * 9 / 5 + 32


def fmt_temp(value_c, unit="c", digits=0, with_unit=False) -> str:
    if value_c is None:
        return "--"
    v = c_to_f(value_c) if unit == "f" else value_c
    txt = f"{v:.{digits}f}"
    if with_unit:
        txt += "°F" if unit == "f" else "°C"
    return txt


def fmt_temp_delta(delta_c, unit="c", digits=0) -> str:
    """Format a temperature difference. It scales but adds no offset."""
    if delta_c is None:
        return "--"
    v = delta_c * 9 / 5 if unit == "f" else delta_c
    return f"{v:.{digits}f}"


def temp_unit_label(unit="c") -> str:
    return "°F" if unit == "f" else "°C"


def fmt_speed(kmh, unit="kmh", digits=0) -> str:
    if kmh is None:
        return "--"
    if unit == "mph":
        return f"{kmh * 0.621371:.{digits}f}"
    if unit == "ms":
        return f"{kmh / 3.6:.{digits}f}"
    if unit == "kn":
        return f"{kmh * 0.539957:.{digits}f}"
    return f"{kmh:.{digits}f}"


def speed_unit_label(unit="kmh") -> str:
    return {"mph": "mph", "ms": "m/s", "kn": "kn"}.get(unit, "km/h")


def fmt_pressure(hpa, unit="hpa") -> str:
    if hpa is None:
        return "--"
    if unit == "inhg":
        return f"{hpa * 0.02953:.2f}"
    if unit == "mmhg":
        return f"{hpa * 0.75006:.0f}"
    return f"{hpa:.0f}"


def pressure_unit_label(unit="hpa") -> str:
    return {"inhg": "inHg", "mmhg": "mmHg"}.get(unit, "hPa")


def fmt_distance(meters, unit="km") -> str:
    if meters is None:
        return "--"
    km = meters / 1000.0
    if unit in ("imperial", "mi"):
        mi = km * 0.621371
        return f"{mi:.1f} mi" if mi < 10 else f"{mi:.0f} mi"
    return f"{km:.1f} km" if km < 10 else f"{km:.0f} km"


# ---------------------------------------------------------------- geography
def compass(deg) -> str:
    if deg is None:
        return "--"
    names = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
             "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")
    return names[int((deg % 360) / 22.5 + 0.5) % 16]


def compass_long(deg) -> str:
    if deg is None:
        return "--"
    names = ("North", "North-northeast", "Northeast", "East-northeast", "East",
             "East-southeast", "Southeast", "South-southeast", "South",
             "South-southwest", "Southwest", "West-southwest", "West",
             "West-northwest", "Northwest", "North-northwest")
    return names[int((deg % 360) / 22.5 + 0.5) % 16]


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def place_label(place: dict) -> str:
    if not place:
        return "No location"
    name = place.get("name") or "Unknown"
    parts = [name]
    admin = place.get("admin1") or ""
    country = place.get("country") or ""
    if admin and admin.lower() != name.lower():
        parts.append(admin)
    if country and country.lower() != name.lower():
        parts.append(country)
    return ", ".join(parts)


def short_place(place: dict) -> str:
    return (place or {}).get("name") or "No location"


# ---------------------------------------------------------------- time
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_local(iso_str: str):
    try:
        return datetime.fromisoformat(iso_str)
    except (TypeError, ValueError):
        return None


def fmt_clock(dt: datetime | None) -> str:
    if not dt:
        return "--:--"
    return dt.strftime("%H:%M")


def fmt_ampm(dt: datetime | None) -> str:
    if not dt:
        return "--"
    return dt.strftime("%I:%M %p").lstrip("0")


def relative_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"


def human_time_ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 45:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def day_name(iso_date: str, today: bool = False) -> str:
    try:
        d = datetime.fromisoformat(iso_date).date()
    except (TypeError, ValueError):
        return "--"
    if today:
        return "Today"
    return d.strftime("%a")


def hour_label(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%H") + ":00"
    except (TypeError, ValueError):
        return "--"


def add_seconds(dt: datetime, sec: float) -> datetime:
    return dt + timedelta(seconds=sec)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def truncate(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut or text[:limit]).rstrip(",.;:") + "…"
