"""Colours, palettes, fonts and severity mappings.

The active palette is stored in module globals so that every existing call site
(`theme.CARD`, `theme.ACCENT`, ...) keeps working.  Call :func:`apply` before
you build widgets.
"""
from __future__ import annotations

import tkinter.font as tkfont

# ------------------------------------------------------------------ helpers
def _rgb(value: str) -> tuple[int, int, int]:
    value = (value or "#000000").lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def mix(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    ca, cb = _rgb(a), _rgb(b)
    return _hex(tuple(ca[i] + (cb[i] - ca[i]) * t for i in range(3)))


def darken(value: str, amount: float) -> str:
    return mix(value, "#000000", amount)


def lighten(value: str, amount: float) -> str:
    return mix(value, "#FFFFFF", amount)


def luminance(value: str) -> float:
    r, g, b = _rgb(value)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def contrast_text(bg: str) -> str:
    return "#0A0C10" if luminance(bg) > 0.55 else "#FFFFFF"


def contrast(a: str, b: str) -> float:
    """Simple WCAG luminance ratio, used to keep custom themes readable."""
    def lum(value):
        r, g, bl = (c / 255.0 for c in _rgb(value))
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    la, lb = lum(a) + 0.05, lum(b) + 0.05
    return max(la, lb) / min(la, lb)


# ------------------------------------------------------------------ palettes
PALETTES = {
    "graphite": {"label": "Graphite", "bg": "#0A0C10", "card": "#13161C",
                 "accent": "#4DA3FF", "accent2": "#8B7CFF", "text": "#E9EDF5",
                 "muted": "#8A93A3"},
    "slate": {"label": "Slate", "bg": "#0D141E", "card": "#16202C",
              "accent": "#5BB8FF", "accent2": "#7FA8FF", "text": "#E7EEF8",
              "muted": "#8B98AB"},
    "ocean": {"label": "Ocean", "bg": "#06181D", "card": "#0C252C",
              "accent": "#2ED3C4", "accent2": "#55E0C8", "text": "#E2F4F1",
              "muted": "#85A6A2"},
    "ember": {"label": "Ember", "bg": "#120C09", "card": "#1E1611",
              "accent": "#FF8A3D", "accent2": "#FFB35C", "text": "#F7E9DF",
              "muted": "#AE9587"},
    "violet": {"label": "Violet", "bg": "#0D0A17", "card": "#171129",
               "accent": "#A98BFF", "accent2": "#C4AEFF", "text": "#ECE7FA",
               "muted": "#9A92B5"},
    "terminal": {"label": "Terminal", "bg": "#050805", "card": "#0A120B",
                 "accent": "#35E07A", "accent2": "#7CF0A8", "text": "#D8F5E1",
                 "muted": "#7FA18B"},
    "paper": {"label": "Paper", "bg": "#EDF0F4", "card": "#FFFFFF",
              "accent": "#0B63F6", "accent2": "#1D4ED8", "text": "#121722",
              "muted": "#5C6679"},
    "contrast": {"label": "Contrast", "bg": "#000000", "card": "#0B0B0B",
                 "accent": "#FFD400", "accent2": "#FFE766", "text": "#FFFFFF",
                 "muted": "#D0D0D0"},
}
THEME_ORDER = ("graphite", "slate", "ocean", "ember", "violet", "terminal",
               "paper", "contrast")

# runtime palette (overwritten by apply)
BG = BG_SOFT = SIDEBAR = CARD = CARD_HI = CARD_GLASS = BORDER = BORDER_HI = "#000000"
TEXT = TEXT_SOFT = MUTED = MUTED_DIM = "#FFFFFF"
ACCENT = ACCENT_DEEP = ACCENT2 = "#4DA3FF"
OK = WARN = SEVERE = EXTREME = PURPLE = "#FFFFFF"
HERO_TEXT = "#EAF2FF"
ON_ACCENT = "#FFFFFF"
CORNER = 0.0
ACTIVE_THEME = "graphite"
IS_LIGHT = False
_REDUCE_MOTION = False


def set_reduce_motion(value: bool) -> bool:
    global _REDUCE_MOTION
    _REDUCE_MOTION = bool(value)
    return _REDUCE_MOTION


def reduce_motion() -> bool:
    return _REDUCE_MOTION

SEVERITY_ORDER = ["minor", "moderate", "severe", "extreme"]
SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITY_ORDER)}
SEVERITY_COLOR = {"minor": "#5FD3C4", "moderate": "#FFC857",
                  "severe": "#FF8A3D", "extreme": "#FF4D6D"}
SEVERITY_LABEL = {"minor": "Minor", "moderate": "Moderate",
                  "severe": "Severe", "extreme": "Extreme"}


def radius(value: float) -> int:
    """Scale a designed corner radius by the active theme (0 = sharp corners)."""
    return int(round(max(0.0, value) * CORNER))


def apply(name: str = "graphite", custom: dict | None = None) -> str:
    """Activate a palette. Unknown names fall back to graphite."""
    global BG, BG_SOFT, SIDEBAR, CARD, CARD_HI, CARD_GLASS, BORDER, BORDER_HI
    global TEXT, TEXT_SOFT, MUTED, MUTED_DIM, ACCENT, ACCENT_DEEP, ACCENT2
    global OK, WARN, SEVERE, EXTREME, PURPLE, HERO_TEXT, ON_ACCENT
    global CORNER, ACTIVE_THEME, IS_LIGHT

    name = name if name in PALETTES or name == "custom" else "graphite"
    p = dict(PALETTES["graphite"])
    if name == "custom":
        base = dict(PALETTES["graphite"])
        for key, value in (custom or {}).items():
            if key in ("bg", "card", "accent", "accent2", "text", "muted") and isinstance(value, str):
                try:
                    _rgb(value)
                except (ValueError, IndexError):
                    continue
                base[key] = value
        p = base
    elif name in PALETTES:
        p = dict(PALETTES[name])

    bg, card = p["bg"], p["card"]
    text, muted = p["text"], p["muted"]
    accent, accent2 = p["accent"], p["accent2"]
    light = luminance(bg) > 0.5

    BG = bg
    CARD = card
    IS_LIGHT = light
    BG_SOFT = mix(bg, card, 0.45)
    SIDEBAR = mix(bg, "#000000" if not light else "#FFFFFF", 0.35 if not light else 0.35)
    CARD_HI = mix(card, "#FFFFFF" if not light else "#0A0E14", 0.07 if not light else 0.05)
    CARD_GLASS = mix(card, bg, 0.35)
    BORDER = mix(card, text, 0.16 if not light else 0.13)
    BORDER_HI = mix(card, text, 0.30 if not light else 0.24)
    # A custom palette can be unreadable. Fix the text colours, keep the rest.
    if contrast(text, card) < 3.0 or contrast(text, bg) < 3.0:
        text = "#0B0F14" if luminance(card) > 0.5 else "#F5F8FF"
    if contrast(muted, card) < 2.0:
        muted = mix(text, card, 0.45)
    TEXT = text
    TEXT_SOFT = mix(text, bg, 0.18)
    MUTED = muted
    MUTED_DIM = mix(muted, bg, 0.32)
    ACCENT = accent
    ACCENT2 = accent2
    ACCENT_DEEP = mix(accent, "#000000", 0.28) if not light else mix(accent, "#000000", 0.18)
    ON_ACCENT = "#FFFFFF" if luminance(accent) < 0.62 else "#0A0C10"
    HERO_TEXT = "#EAF2FF"

    if light:
        OK, WARN = "#0F9960", "#B45309"
        SEVERE, EXTREME, PURPLE = "#C2410C", "#BE123C", "#6D28D9"
    else:
        OK, WARN = "#3DDC97", "#FFC857"
        SEVERE, EXTREME, PURPLE = "#FF8A3D", "#FF4D6D", "#B98CFF"

    SEVERITY_COLOR.update({"minor": mix(OK, "#5FD3C4", 0.4) if not light else OK,
                           "moderate": WARN, "severe": SEVERE, "extreme": EXTREME})

    CORNER = 0.0 if name in PALETTES else 0.0
    if name == "custom":
        try:
            CORNER = max(0.0, min(1.0, float((custom or {}).get("corner", 0.0))))
        except (TypeError, ValueError):
            CORNER = 0.0
    ACTIVE_THEME = name
    return name


def preview(name: str) -> tuple[str, str, str]:
    p = PALETTES.get(name, PALETTES["graphite"])
    return p["bg"], p["card"], p["accent"]


# ------------------------------------------------------------------ fonts
_FONT_CACHE: dict = {}
_FAMILY = None
_FONT_SCALE = 1.0


def set_font_scale(value: float) -> float:
    """Grow or shrink every interface font. 1.0 is the normal size."""
    global _FONT_SCALE
    try:
        _FONT_SCALE = max(0.8, min(1.6, float(value)))
    except (TypeError, ValueError):
        _FONT_SCALE = 1.0
    _FONT_CACHE.clear()
    return _FONT_SCALE


def font_scale() -> float:
    return _FONT_SCALE


def family() -> str:
    global _FAMILY
    if _FAMILY is None:
        try:
            available = set(tkfont.families())
        except Exception:
            available = set()
        for name in ("Segoe UI Variable Display", "Segoe UI", "Inter", "Arial"):
            if name in available:
                _FAMILY = name
                break
        else:
            _FAMILY = "Arial"
    return _FAMILY


def font(size: int = 11, weight: str = "normal", slant: str = "roman") -> tuple:
    key = (size, weight, slant)
    if key not in _FONT_CACHE:
        scaled = max(6, int(round(size * _FONT_SCALE)))
        _FONT_CACHE[key] = (family(), scaled, weight, slant)
    return _FONT_CACHE[key]


# ------------------------------------------------------------------ weather text
def condition_color(code: int, is_day: bool = True) -> tuple[str, str]:
    """Return (top, bottom) gradient colours for the hero card."""
    if code is None:
        return ("#1B2C4A", "#101828")
    if code in (0, 1):
        return ("#1E4E86", "#12294D") if is_day else ("#1B2340", "#0C1226")
    if code in (2, 3):
        return ("#2B3A57", "#151E33") if is_day else ("#1B2336", "#0B1020")
    if code in (45, 48):
        return ("#3A4356", "#1A2030")
    if code in range(51, 68) or code in (80, 81, 82):
        return ("#1F3A5C", "#101D33")
    if code in (71, 73, 75, 77, 85, 86):
        return ("#29445F", "#132235")
    if code in (95, 96, 99):
        return ("#3A2A4E", "#171226")
    return ("#243248", "#111828")


def condition_text(code: int) -> str:
    if code is None:
        return "Unknown"
    table = {
        0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
        45: "Fog", 48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle",
        55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
        61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
        67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
        77: "Snow grains", 80: "Light showers", 81: "Showers", 82: "Heavy showers",
        85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
        96: "Thunderstorm with hail", 99: "Severe thunderstorm with hail",
    }
    return table.get(int(code), "Unknown")


_CONDITION_KEYS = {
    0: "cond.clear", 1: "cond.mainly_clear", 2: "cond.partly", 3: "cond.overcast",
    45: "cond.fog", 48: "cond.freezing_fog", 51: "cond.light_drizzle",
    53: "cond.drizzle", 55: "cond.heavy_drizzle", 56: "cond.freezing_drizzle",
    57: "cond.freezing_drizzle", 61: "cond.light_rain", 63: "cond.rain",
    65: "cond.heavy_rain", 66: "cond.freezing_rain", 67: "cond.freezing_rain",
    71: "cond.light_snow", 73: "cond.snow", 75: "cond.heavy_snow",
    77: "cond.snow_grains", 80: "cond.light_showers", 81: "cond.showers",
    82: "cond.heavy_showers", 85: "cond.snow_showers", 86: "cond.heavy_snow_showers",
    95: "cond.thunderstorm", 96: "cond.thunderstorm_hail",
    99: "cond.severe_thunderstorm_hail",
}


def condition_label(code) -> str:
    """Condition text for display, in the current UI language."""
    from . import i18n
    try:
        key = _CONDITION_KEYS.get(int(code))
    except (TypeError, ValueError):
        key = None
    return i18n.t(key or "cond.unknown")


def palette_label(key: str) -> str:
    """Theme name for display, in the current UI language."""
    from . import i18n
    return i18n.t(f"theme.{key}") if key in PALETTES else str(key)


def condition_kind(code: int) -> str:
    """Simple bucket used by the animated artwork."""
    if code is None:
        return "cloud"
    c = int(code)
    if c == 0:
        return "clear"
    if c == 1:
        return "mostly_clear"
    if c == 2:
        return "partly"
    if c == 3:
        return "cloud"
    if c in (45, 48):
        return "fog"
    if c in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67):
        return "rain"
    if c in (71, 73, 75, 77, 85, 86):
        return "snow"
    if c in (80, 81, 82):
        return "showers"
    if c == 95:
        return "storm"
    if c in (96, 99):
        return "hail"
    return "cloud"


def uv_label(uv) -> tuple[str, str]:
    if uv is None:
        return "--", MUTED
    if uv < 3:
        return "Low", OK
    if uv < 6:
        return "Moderate", WARN
    if uv < 8:
        return "High", SEVERE
    if uv < 11:
        return "Very high", EXTREME
    return "Extreme", PURPLE


def aqi_label(aqi) -> tuple[str, str]:
    if aqi is None:
        return "--", MUTED
    if aqi <= 20:
        return "Good", OK
    if aqi <= 40:
        return "Fair", "#9BE564"
    if aqi <= 60:
        return "Moderate", WARN
    if aqi <= 80:
        return "Poor", SEVERE
    if aqi <= 100:
        return "Very poor", EXTREME
    return "Hazardous", PURPLE
