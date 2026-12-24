"""Turn official feeds and forecast data into one alert model.

Two sources of truth:
  * Official products (US NWS, GDACS) - used verbatim when available.
  * Local analysis of Open-Meteo forecast data - gives worldwide coverage,
    because many countries have no free alert API.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime

from .theme import SEVERITY_RANK


@dataclass
class Alert:
    id: str
    title: str
    category: str = "other"
    severity: str = "moderate"
    source: str = "Forecast analysis"
    headline: str = ""
    description: str = ""
    instruction: str = ""
    area: str = ""
    onset: str = ""
    ends: str = ""
    link: str = ""
    distance_km: float | None = None
    derived: bool = False
    place: str = ""
    sound: str = "generic"
    icon: str = "alert"
    extra: dict = field(default_factory=dict)

    @property
    def rank(self) -> int:
        return SEVERITY_RANK.get(self.severity, 1)

    def signature(self) -> str:
        return self.id or hashlib.sha1(
            f"{self.title}|{self.onset}|{self.area}".encode("utf-8")
        ).hexdigest()[:16]


CATEGORY_META = {
    "tornado": ("Tornado", "tornado"),
    "thunderstorm": ("Severe thunderstorm", "thunderstorm"),
    "flood": ("Flood", "flood"),
    "tsunami": ("Tsunami", "wave"),
    "hurricane": ("Tropical cyclone", "hurricane"),
    "wind": ("High wind", "wind"),
    "heat": ("Extreme heat", "heat"),
    "cold": ("Extreme cold", "cold"),
    "snow": ("Winter weather", "snow"),
    "ice": ("Ice", "snow"),
    "fog": ("Fog", "fog"),
    "rain": ("Heavy rain", "rain"),
    "fire": ("Wildfire", "fire"),
    "dust": ("Dust", "dust"),
    "uv": ("UV radiation", "uv"),
    "air": ("Air quality", "fog"),
    "pollen": ("Pollen", "sun"),
    "change": ("Forecast change", "forecast"),
    "event": ("Event weather", "clock"),
    "lightning": ("Lightning", "bolt"),
    "space": ("Space weather", "sparkle"),
    "smoke": ("Wildfire smoke", "fire"),
    "river": ("River flood", "flood"),
    "tide": ("Coastal flood", "wave"),
    "asthma": ("Thunderstorm asthma", "fog"),
    "soil": ("Soil and garden", "sun"),
    "solar": ("Solar output", "sun"),
    "other": ("Weather alert", "alert"),
}

SOUND_FOR_CATEGORY = {
    "tornado": "tornado",
    "thunderstorm": "thunderstorm",
    "flood": "flood",
    "tsunami": "tsunami",
    "hurricane": "hurricane",
    "lightning": "thunderstorm",
}


def categorize(event: str, description: str = "") -> str:
    name = (event or "").lower()
    text = f"{event} {description[:400]}".lower()
    if "tornado" in name or "tornado" in text:
        return "tornado"
    if "tsunami" in name or "tsunami" in text:
        return "tsunami"
    # Snow squalls, blizzards and lake-effect snow must win over the generic
    # "squall" or "winter" keywords below.
    if ("thunderstorm" in name or "tstm" in name
            or ("squall" in name and "snow" not in name)):
        return "thunderstorm"
    if any(w in name for w in ("hurricane", "typhoon", "cyclone", "tropical storm")):
        return "hurricane"
    if any(w in name for w in ("ice storm", "freezing rain", "freezing drizzle", "sleet",
                               "icy roads", "ice warning", "ice advisory")):
        return "ice"
    if any(w in name for w in ("snow", "blizzard", "winter storm", "winter weather",
                               "snowfall", "avalanche", "freezing spray", "lake effect")):
        return "snow"
    if "smoke" in name:
        return "smoke"
    if "flash flood" in text or "flood" in text or "inundation" in text or "storm surge" in text:
        return "flood"
    if "thunderstorm" in text or "tstm" in text:
        return "thunderstorm"
    if any(w in text for w in ("hurricane", "typhoon", "cyclone", "tropical storm")):
        return "hurricane"
    if ("ice storm" in text or "freezing rain" in text or "freezing drizzle" in text
            or "sleet" in text or "icy roads" in text):
        return "ice"
    if any(w in text for w in ("snow", "blizzard", "winter storm", "winter weather", "snowfall",
                               "avalanche", "freezing spray", "lake effect")):
        return "snow"
    if "smoke" in text:
        return "smoke"
    if "fog" in text or "visibility" in text:
        return "fog"
    if any(w in text for w in ("heat", "hot", "high temperature", "high-temperature")):
        return "heat"
    if any(w in text for w in ("cold", "freeze", "frost", "chill", "low temperature",
                               "low-temperature")):
        return "cold"
    if "wind" in text or "gale" in text:
        return "wind"
    if "fire" in text:
        return "fire"
    if "dust" in text or "sand" in text:
        return "dust"
    if "rain" in text or "precipitation" in text:
        return "rain"
    if "uv" in text or "radiation" in text:
        return "uv"
    return "other"


def sound_for(category: str) -> str:
    return SOUND_FOR_CATEGORY.get(category, "generic")


# ------------------------------------------------------------------ official
def from_nws(raw: dict) -> Alert:
    event = raw.get("event") or "Weather alert"
    desc = raw.get("description") or ""
    category = categorize(event, desc)
    severity = (raw.get("severity") or "Moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    title = event if event.lower().startswith("weather") else event
    return Alert(
        id=raw.get("id") or f"nws-{category}-{title}",
        title=title,
        category=category,
        severity=severity,
        source="National Weather Service",
        headline=raw.get("headline") or event,
        description=desc,
        instruction=raw.get("instruction") or "",
        area=raw.get("area") or "",
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("url") or "https://www.weather.gov",
        sound=sound_for(category),
        derived=False,
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
        extra={"references": [str(ref) for ref in (raw.get("references") or []) if ref]},
    )


def from_gdacs(raw: dict) -> Alert:
    etype = (raw.get("type") or "").upper()
    level = (raw.get("alertlevel") or "Green").lower()
    severity = {"red": "extreme", "orange": "severe", "green": "moderate"}.get(level, "moderate")
    category = {"TC": "hurricane", "FL": "flood", "WF": "fire", "TS": "tsunami",
                "DR": "other"}.get(etype, "other")
    dist = raw.get("distance_km")
    where = f"{dist:.0f} km away" if isinstance(dist, (int, float)) else ""
    name = raw.get("name") or raw.get("event") or "Disaster"
    return Alert(
        id=raw.get("id") or f"gdacs-{name}",
        title=f"{CATEGORY_META.get(category, CATEGORY_META['other'])[0]}: {name}",
        category=category,
        severity=severity,
        source="GDACS (worldwide)",
        headline=raw.get("description") or name,
        description=raw.get("description") or "",
        area=where,
        onset=str(raw.get("from") or ""),
        ends=str(raw.get("to") or ""),
        link=raw.get("url") or "https://www.gdacs.org",
        distance_km=dist if isinstance(dist, (int, float)) else None,
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


DWD_GROUP_CATEGORY = {
    "FOG": "fog", "WIND": "wind", "FROST": "cold", "THUNDERSTORM": "thunderstorm",
    "RAIN": "rain", "SNOWFALL": "snow", "SNOW": "snow", "ICE": "ice",
    "GLATTEIS": "ice", "HEAT": "heat", "UV": "uv", "HAIL": "thunderstorm",
}
DWD_SEVERITY = {"minor": "minor", "moderate": "moderate", "severe": "severe",
                "extreme": "extreme"}


def from_dwd(raw: dict) -> Alert:
    """Official German DWD warning from the public WFS CAP layer."""
    event = (raw.get("event") or "Weather warning").strip()
    description = raw.get("description") or ""
    group = str(raw.get("group") or "").upper()
    category = DWD_GROUP_CATEGORY.get(group) or categorize(event, description)
    severity = DWD_SEVERITY.get(str(raw.get("severity") or "").lower(), "moderate")
    return Alert(
        id=raw.get("id") or f"dwd-{category}-{event}",
        title=raw.get("headline") or event,
        category=category,
        severity=severity,
        source="Deutscher Wetterdienst (DWD)",
        headline=raw.get("headline") or event,
        description=description,
        instruction=raw.get("instruction") or "",
        area=raw.get("area") or "Germany",
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("link") or "https://www.dwd.de/DE/wetter/warnungen_aktuell/warnanwendung_node.html",
        sound=sound_for(category),
        derived=False,
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


def from_meteoalarm(raw: dict) -> Alert:
    """Official MeteoAlarm warning from a European national weather service."""
    event = (raw.get("event") or "Weather warning").strip()
    area = raw.get("area") or ""
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    category = categorize(event)
    return Alert(
        id=raw.get("id") or f"meteoalarm-{category}-{event}",
        title=event,
        category=category,
        severity=severity,
        source="MeteoAlarm (Europe)",
        headline=raw.get("headline") or (f"{event} - {area}" if area else event),
        description=raw.get("description") or (f"{event}. {area}." if area else event),
        instruction=raw.get("instruction") or "",
        area=area,
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("link") or "https://meteoalarm.org",
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


def from_bom(raw: dict) -> Alert:
    """Official Australian Bureau of Meteorology state warning."""
    event = (raw.get("event") or "Weather warning").strip()
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    category = categorize(event, raw.get("description") or "")
    return Alert(
        id=raw.get("id") or f"bom-{category}-{event}",
        title=event,
        category=category,
        severity=severity,
        source="Bureau of Meteorology (Australia)",
        headline=raw.get("headline") or event,
        description=raw.get("description") or event,
        instruction=raw.get("instruction") or "",
        area=raw.get("area") or "Australia",
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("link") or "https://www.bom.gov.au/weather-and-climate/warnings-and-alerts",
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


def from_hko(raw: dict) -> Alert:
    """Official Hong Kong Observatory warning."""
    event = (raw.get("event") or "Weather warning").strip()
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    category = str(raw.get("category") or "").strip() or categorize(event, raw.get("description") or "")
    return Alert(
        id=raw.get("id") or f"hko-{category}-{event}",
        title=event,
        category=category,
        severity=severity,
        source="Hong Kong Observatory",
        headline=raw.get("headline") or event,
        description=raw.get("description") or event,
        instruction=raw.get("instruction") or "",
        area=raw.get("area") or "Hong Kong",
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("link") or "https://data.gov.hk/en-data/dataset/hk-hko-rss-weather-warning-information",
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


def from_inmet(raw: dict) -> Alert:
    """Official INMET (Brazil) warning. Text stays in Portuguese."""
    event = (raw.get("event") or "Aviso meteorológico").strip()
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    category = str(raw.get("category") or "").strip() or categorize(event, raw.get("description") or "")
    return Alert(
        id=raw.get("id") or f"inmet-{category}-{event}",
        title=event,
        category=category,
        severity=severity,
        source="INMET (Brazil)",
        headline=raw.get("headline") or event,
        description=raw.get("description") or event,
        instruction=raw.get("instruction") or "",
        area=raw.get("area") or "Brasil",
        onset=raw.get("onset") or "",
        ends=raw.get("ends") or "",
        link=raw.get("link") or "https://portal.inmet.gov.br/avisos",
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


def from_spc(raw: dict) -> Alert:
    """US Storm Prediction Center Day 1 outlook (official)."""
    label = (raw.get("label") or "SLGT").upper()
    names = {"SLGT": "Slight", "ENH": "Enhanced", "MDT": "Moderate", "HIGH": "High"}
    name = raw.get("name") or f"{names.get(label, label)} Risk"
    severity = "extreme" if label in ("MDT", "HIGH") else "severe"
    stamp = (raw.get("valid") or "")[:10] or time.strftime("%Y-%m-%d")
    return Alert(
        id=f"spc-{label}-{stamp}",
        title=f"Storm risk: {names.get(label, label)}",
        category="thunderstorm",
        severity=severity,
        source="Storm Prediction Center",
        headline=f"{name} for your area today",
        description=f"The Storm Prediction Center shows a {name} of severe thunderstorms "
                    f"for your area. This is an outlook, not a warning. Strong wind, hail "
                    f"and tornadoes are possible if storms form.",
        instruction="Review your severe weather plan. Check the SPC outlook for details.",
        area="SPC Day 1 outlook",
        onset=raw.get("valid") or "",
        ends=raw.get("expire") or "",
        link="https://www.spc.noaa.gov/products/outlook/",
        derived=False,
        sound="thunderstorm",
        icon="thunderstorm",
    )


def from_eccc(raw: dict) -> Alert:
    """Environment Canada weather alert (official)."""
    event = (raw.get("alert_name_en") or "Weather alert").strip()
    text = raw.get("alert_text_en") or ""
    category = categorize(event, text)
    risk = (raw.get("risk_colour_en") or "").lower()
    severity = {"red": "extreme", "orange": "severe", "yellow": "moderate"}.get(risk)
    if severity is None:
        atype = (raw.get("alert_type") or "").lower()
        severity = "severe" if atype == "warning" else "moderate" if atype == "watch" else "minor"
    area = " ".join(p for p in (raw.get("feature_name_en"), raw.get("province")) if p)
    return Alert(
        id=f"eccc-{raw.get('feature_id') or ''}-{raw.get('alert_code') or ''}-{raw.get('publication_datetime') or ''}",
        title=event.title(),
        category=category,
        severity=severity,
        source="Environment Canada",
        headline=area or event.title(),
        description=text,
        instruction="",
        area=area,
        onset=raw.get("publication_datetime") or "",
        ends=raw.get("expiration_datetime") or "",
        link="https://weather.gc.ca/warnings/index_e.html",
        derived=False,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
    )


# ------------------------------------------------------------------ derived
def _mk(title, category, severity, headline, description, instruction="", onset="", ends="", key=""):
    digest = hashlib.sha1(f"{category}|{headline}|{onset}".encode("utf-8")).hexdigest()[:12]
    stamp = (onset or "")[:10] or time.strftime("%Y-%m-%d")
    return Alert(
        id=f"fc-{category}-{stamp}-{digest}",
        title=title,
        category=category,
        severity=severity,
        source="Forecast analysis",
        headline=headline,
        description=description,
        instruction=instruction,
        onset=onset,
        ends=ends,
        derived=True,
        sound=sound_for(category),
        icon=CATEGORY_META.get(category, CATEGORY_META["other"])[1],
        extra={"key": key},
    )


def _max_window(values: list, window: int) -> tuple[float, int]:
    best, index = 0.0, 0
    vals = [v if isinstance(v, (int, float)) else 0.0 for v in values]
    for i in range(max(0, len(vals) - window + 1)):
        total = sum(vals[i:i + window])
        if total > best:
            best, index = total, i
    return best, index


def _pick(values: list, index: int):
    try:
        return values[min(index, len(values) - 1)]
    except (IndexError, TypeError):
        return None


def derive_alerts(weather: dict, place: dict) -> list[Alert]:
    out: list[Alert] = []
    hourly = weather.get("hourly") or {}
    current = weather.get("current") or {}
    times = hourly.get("time") or []
    if not times:
        return out
    window = 24

    def clip(key):
        return (hourly.get(key) or [])[:window]

    precip = clip("precip")
    snow = clip("snow")
    gust = clip("gust")
    feels = clip("feels")
    temp = clip("temp")
    code = clip("code")
    vis = clip("visibility")
    cape = clip("cape")

    def when(i):
        return times[i] if 0 <= i < len(times) else ""

    def end_at(i, hours=3):
        j = min(len(times) - 1, i + hours)
        return times[j] if 0 <= j < len(times) else ""

    # --- thunderstorm -------------------------------------------------
    storm_idx = [i for i, c in enumerate(code) if isinstance(c, (int, float)) and c >= 95]
    if storm_idx:
        i = storm_idx[0]
        g = _pick(gust, i) or 0
        p = _pick(precip, i) or 0
        c = _pick(code, i) or 95
        hard = g >= 90 or p >= 15 or c >= 96
        if hard:
            out.append(_mk(
                "Severe Thunderstorm Warning", "thunderstorm", "severe",
                f"Severe storms possible from {when(i)[11:16]}",
                f"Forecast model shows thunderstorm activity with wind gusts near {g:.0f} km/h "
                f"and rain of about {p:.1f} mm in an hour.",
                "Move indoors and stay away from windows. Delay outdoor plans. Expect lightning, "
                "heavy rain and sudden strong wind.",
                onset=when(i), ends=end_at(storm_idx[-1], 2), key="storm",
            ))
        else:
            out.append(_mk(
                "Thunderstorm Advisory", "thunderstorm", "minor",
                f"Thunderstorms possible around {when(i)[11:16]}",
                f"Scattered thunderstorms are in the forecast with gusts near {g:.0f} km/h.",
                "Keep an eye on the sky and have a plan to move indoors.",
                onset=when(i), ends=end_at(storm_idx[-1], 2), key="storm",
            ))

    # --- rain / flood -------------------------------------------------
    best1, i1 = _max_window(precip, 1)
    best3, i3 = _max_window(precip, 3)
    total24 = sum(v for v in precip if isinstance(v, (int, float)))
    if best1 >= 20 or best3 >= 40:
        i = min([i1, i3]) if best1 >= 20 and best3 >= 40 else (i1 if best1 >= 20 else i3)
        out.append(_mk(
            "Flash Flood Warning", "flood", "severe",
            f"Very heavy rain expected near {when(i)[11:16]}",
            f"Up to {max(best1, best3):.0f} mm of rain is possible in a short period. "
            "Small rivers, underpasses and low roads can flood quickly.",
            "Do not drive through flooded roads. Move away from streams and low ground. "
            "Turn around, don't drown.",
            onset=when(i), ends=end_at(i, 6), key="flashflood",
        ))
    elif total24 >= 60:
        out.append(_mk(
            "Flood Watch", "flood", "moderate",
            f"Wet period: {total24:.0f} mm of rain in 24 h",
            "Sustained rain may cause river and surface flooding in low areas.",
            "Check local rivers and avoid low roads during heavy bursts.",
            onset=times[0] if times else "", ends=end_at(min(23, len(times) - 1)), key="flood",
        ))

    # --- wind ---------------------------------------------------------
    best_gust, ig = _max_window(gust, 1)
    if best_gust >= 100:
        out.append(_mk(
            "High Wind Warning", "wind", "severe",
            f"Damaging gusts near {best_gust:.0f} km/h",
            f"Wind gusts may reach {best_gust:.0f} km/h around {when(ig)[11:16]}. "
            "Loose objects can be thrown and branches can break.",
            "Secure loose items outside. Avoid trees and scaffolding. Delay high-sided vehicle trips.",
            onset=when(ig), ends=end_at(ig, 6), key="wind",
        ))
    elif best_gust >= 75:
        out.append(_mk(
            "Wind Advisory", "wind", "moderate",
            f"Strong gusts up to {best_gust:.0f} km/h",
            "It will be windy with strong gusts in exposed places.",
            "Tie down light objects and take care when driving high-sided vehicles.",
            onset=when(ig), ends=end_at(ig, 6), key="wind",
        ))

    # --- heat / cold --------------------------------------------------
    hottest = max((v for v in feels if isinstance(v, (int, float))), default=None)
    if hottest is not None and hottest >= 40:
        idx = next((i for i, v in enumerate(feels) if isinstance(v, (int, float)) and v == hottest), 0)
        out.append(_mk(
            "Extreme Heat Warning", "heat", "severe",
            f"Feels like {hottest:.0f}°C",
            f"Apparent temperature may reach {hottest:.0f}°C around {when(idx)[11:16]}. "
            "Heat illness is likely with long exposure.",
            "Drink water often, avoid the sun at midday and check on older people and pets.",
            onset=when(idx), ends=end_at(idx, 8), key="heat",
        ))
    elif hottest is not None and hottest >= 35:
        out.append(_mk(
            "Heat Advisory", "heat", "moderate",
            f"Hot: feels like {hottest:.0f}°C",
            "High heat and humidity for this location.",
            "Take breaks in the shade and keep hydrated.",
            onset=times[0], ends=end_at(min(23, len(times) - 1)), key="heat",
        ))

    coldest = min((v for v in feels if isinstance(v, (int, float))), default=None)
    if coldest is not None and coldest <= -25:
        idx = next((i for i, v in enumerate(feels) if isinstance(v, (int, float)) and v == coldest), 0)
        out.append(_mk(
            "Extreme Cold Warning", "cold", "severe",
            f"Feels like {coldest:.0f}°C",
            "Frostbite can occur on exposed skin in a short time.",
            "Cover all skin, limit time outside and keep pets indoors.",
            onset=when(idx), ends=end_at(idx, 10), key="cold",
        ))
    elif coldest is not None and coldest <= -15:
        out.append(_mk(
            "Cold Advisory", "cold", "moderate",
            f"Very cold: feels like {coldest:.0f}°C",
            "Low apparent temperatures are expected.",
            "Dress in layers and watch for icy patches.",
            onset=times[0], ends=end_at(min(23, len(times) - 1)), key="cold",
        ))

    # --- snow / ice ---------------------------------------------------
    try:
        from . import snow as snow_mod
        sr = snow_mod.report(weather)
    except Exception:
        sr = {}
    snow24 = float(sr.get("next_24h_cm") or 0.0)
    snow6 = float(sr.get("next_6h_cm") or 0.0)
    snow12 = float(sr.get("next_12h_cm") or 0.0)
    peak1 = float(sr.get("peak_1h_cm") or 0.0)
    gust_snow = sr.get("peak_gust_snow_kmh")
    min_vis_snow = sr.get("min_vis_snow_m")

    def snow_index(threshold=0.1):
        for i, value in enumerate(snow[:24]):
            if isinstance(value, (int, float)) and value >= threshold:
                return i
        return min(23, max(0, len(times) - 1))

    last_snow = 0
    for i in range(min(24, len(snow)) - 1, -1, -1):
        if isinstance(snow[i], (int, float)) and snow[i] >= 0.1:
            last_snow = i
            break
    first_snow = snow_index()

    # Freezing rain / freezing drizzle.
    snow_block_start = len(out)
    fr_idx = next((i for i, c in enumerate(code)
                   if isinstance(c, (int, float)) and c in (56, 57, 66, 67)), None)
    if fr_idx is not None:
        ice_heavy = any(isinstance(c, (int, float)) and c in (66, 67) for c in code)
        p_at = _pick(precip, fr_idx) or 0
        if p_at >= 1.0:
            ice_heavy = True
        out.append(_mk(
            "Ice Storm Warning" if ice_heavy else "Freezing Rain Advisory",
            "ice", "severe" if ice_heavy else "moderate",
            "Freezing rain expected" if ice_heavy else "Freezing drizzle possible",
            ("Freezing rain can glaze roads, steps, trees and power lines. "
             "Icy surfaces are likely."),
            "Avoid driving and walking on untreated surfaces. Charge your phone in case of power cuts.",
            onset=when(fr_idx), ends=end_at(fr_idx, 6), key="ice",
        ))

    # Black ice / icy roads advisory when there is no freezing-rain alert.
    black_ice = sr.get("black_ice_risk") or "none"
    if fr_idx is None and black_ice in ("moderate", "high"):
        ice_i = 0
        for i in range(min(24, len(temp))):
            t = temp[i]
            p = precip[i] if i < len(precip) else None
            c = code[i] if i < len(code) else None
            s = snow[i] if i < len(snow) else None
            if (isinstance(c, (int, float)) and c in (56, 57, 66, 67)) or (
                    isinstance(t, (int, float)) and t <= 0.5
                    and ((isinstance(p, (int, float)) and p >= 0.3)
                         or (isinstance(s, (int, float)) and s >= 0.5))):
                ice_i = i
                break
        out.append(_mk(
            "Black Ice Advisory", "ice", "moderate" if black_ice == "moderate" else "severe",
            "Icy roads and paths possible",
            "Rain, wet snow or melting snow can freeze on roads, bridges and paths near or "
            "below 0 °C.",
            "Slow down and leave extra distance. Watch for ice on bridges and shaded roads. "
            "Treat steps and paths if you can.",
            onset=when(ice_i), ends=end_at(ice_i, 6), key="ice-black",
        ))

    # Main snow alert: blizzard, winter storm, squall, advisory or light snow.
    if sr.get("blizzard"):
        out.append(_mk(
            "Blizzard Warning", "snow", "severe",
            f"Blizzard conditions: {snow24:.0f} cm of snow, gusts near {gust_snow:.0f} km/h",
            "Heavy snow with strong wind and very low visibility can make travel dangerous.",
            "Avoid travel. If you must go out, carry warm clothes, water and a phone charger. "
            "Check on neighbours and keep heating fuel ready.",
            onset=when(first_snow), ends=end_at(last_snow, 3), key="snow",
        ))
    elif snow24 >= 10 or snow6 >= 5 or snow12 >= 7:
        out.append(_mk(
            "Winter Storm Warning", "snow", "severe",
            f"Heavy snow: {snow24:.0f} cm in 24 h",
            f"Snowfall near {snow24:.0f} cm is possible in the next 24 hours. Travel can become difficult.",
            "Delay unnecessary travel. Carry warm clothes and a phone charger if you must drive.",
            onset=when(first_snow), ends=end_at(last_snow, 3), key="snow",
        ))
    elif sr.get("squall"):
        out.append(_mk(
            "Snow Squall Warning", "snow", "severe",
            f"Sudden heavy snow: {peak1:.0f} cm in 1 h with gusts near {gust_snow:.0f} km/h",
            "A brief burst of intense snow can drop visibility to near zero and coat roads in minutes.",
            "Delay travel until the squall passes. Slow down, use low-beam lights and keep a wide gap.",
            onset=when(first_snow), ends=end_at(last_snow, 2), key="snow-squall",
        ))
    elif snow24 >= 4:
        headline = f"Snowfall up to {snow24:.0f} cm"
        if sr.get("blowing_snow_risk") == "high" and isinstance(gust_snow, (int, float)):
            headline += f" · blowing snow gusts {gust_snow:.0f} km/h"
        out.append(_mk(
            "Snow Advisory", "snow", "moderate",
            headline,
            "Moderate snow may make roads slippery and reduce visibility.",
            "Allow extra travel time, clear paths and watch for ice on bridges.",
            onset=when(first_snow), ends=end_at(last_snow, 3), key="snow",
        ))
    elif snow24 >= 2 or peak1 >= 1.0 or snow6 >= 1.5:
        out.append(_mk(
            "Snow Advisory", "snow", "moderate",
            f"Snowfall up to {snow24:.0f} cm" + (f" ({peak1:.1f} cm in 1 h)" if peak1 >= 1.0 else ""),
            "Light to moderate snow may make roads slippery.",
            "Allow extra travel time and watch for ice on bridges.",
            onset=when(first_snow), ends=end_at(last_snow, 2), key="snow",
        ))
    elif snow24 >= 0.5 or snow12 >= 0.3 or peak1 >= 0.3:
        out.append(_mk(
            "Light Snow Advisory", "snow", "minor",
            f"Light snow: up to {snow24:.1f} cm in 24 h",
            "A dusting to light snow can make roads and paths slick, especially overnight.",
            "Watch for icy patches on bridges and steps. Allow a little extra travel time.",
            onset=when(first_snow), ends=end_at(last_snow, 2), key="snow-light",
        ))
    elif sr.get("blowing_snow_risk") in ("moderate", "high"):
        blow_gust = sr.get("blowing_snow_gust_kmh")
        out.append(_mk(
            "Blowing Snow Advisory", "snow", "moderate" if sr.get("blowing_snow_risk") == "high" else "minor",
            (f"Blowing snow with gusts near {blow_gust:.0f} km/h"
             if isinstance(blow_gust, (int, float)) else "Blowing snow possible"),
            "Strong wind can lift snow from the ground and make visibility drop quickly on roads.",
            "Slow down, use low-beam lights and watch for sudden whiteout conditions.",
            onset=times[0] if times else "", ends=end_at(min(23, max(0, len(times) - 1)), 6),
            key="snow-blowing",
        ))
    has_winter_alert = any(a.category in ("snow", "ice") for a in out[snow_block_start:])
    if not has_winter_alert and (sr.get("risk") in ("low", "moderate", "severe", "extreme")
                                 or (sr.get("depth_now_cm") or 0) >= 1.0):
        # Snow is already on the ground or briefly possible: still report it.
        depth = sr.get("depth_now_cm") or 0
        next_snow = float(sr.get("next_48h_cm") or 0.0)
        if next_snow >= 0.1 or depth >= 1.0:
            bits = []
            if next_snow >= 0.1:
                bits.append(f"{next_snow:.1f} cm expected in 48 h")
            if depth >= 1.0:
                bits.append(f"depth {depth:.0f} cm")
            out.append(_mk(
                "Snow Report", "snow", "minor", " · ".join(bits),
                "Snow is forecast or lying on the ground near this place.",
                "Check the Snow report on the Outdoors page and watch for icy patches.",
                onset=times[0] if times else "", ends=end_at(min(23, max(0, len(times) - 1)), 6),
                key="snow-report",
            ))

    # --- fog ----------------------------------------------------------
    vis_vals = [v for v in vis if isinstance(v, (int, float))]
    if vis_vals and min(vis_vals) <= 400:
        i = next(i for i, v in enumerate(vis) if isinstance(v, (int, float)) and v <= 400)
        out.append(_mk(
            "Dense Fog Advisory", "fog", "moderate",
            f"Visibility near {min(vis_vals):.0f} m",
            "Dense fog can reduce visibility quickly, especially near water and in valleys.",
            "Use low-beam lights, slow down and keep a large gap to the car in front.",
            onset=when(i), ends=end_at(i, 4), key="fog",
        ))

    # --- UV -----------------------------------------------------------
    uv_max = (weather.get("daily", {}).get("uv_max") or [None])[0]
    if isinstance(uv_max, (int, float)) and uv_max >= 11:
        out.append(_mk(
            "Extreme UV Alert", "uv", "moderate",
            f"UV index {uv_max:.0f}",
            "UV radiation is extreme at midday. Skin can burn quickly.",
            "Use sunscreen, a hat and sunglasses. Stay in shade near midday.",
            onset=times[0], ends="", key="uv",
        ))

    # --- cyclone hint from pressure ----------------------------------
    pressure = current.get("pressure")
    gust_now = current.get("gust") or 0
    if isinstance(pressure, (int, float)) and pressure <= 975 and gust_now >= 110:
        out.append(_mk(
            "Storm Warning", "hurricane", "extreme",
            f"Very low pressure: {pressure:.0f} hPa",
            "A deep low pressure system with storm-force gusts is nearby.",
            "Stay indoors, keep away from windows and follow local authority advice.",
            onset=times[0], ends=end_at(min(12, len(times) - 1)), key="storm",
        ))

    # keep the strongest of each category, cap at 4 to stay useful
    out.sort(key=lambda a: (-a.rank, a.title))
    seen, final = set(), []
    for alert in out:
        if alert.category in seen:
            continue
        seen.add(alert.category)
        final.append(alert)
    return final[:4]


# ------------------------------------------------------------------ health
POLLEN_FIELDS = ("grass_pollen", "birch_pollen", "alder_pollen", "olive_pollen",
                 "ragweed_pollen", "mugwort_pollen")


def derive_health_alerts(air: dict | None, allergens: list | None = None) -> list[Alert]:
    """Air quality and pollen alerts from the free Open-Meteo air feed.

    ``allergens`` limits pollen alerts to the selected pollen types. None means
    all pollen types; an empty list turns pollen alerts off.
    """
    out: list[Alert] = []
    if not air or air.get("unavailable") or air.get("stale"):
        return out
    cur = air.get("current") or {}
    us = cur.get("us_aqi")
    eu = cur.get("european_aqi")

    def make(title, category, severity, headline, description, instruction):
        digest = hashlib.sha1(f"{title}|{headline}|{onset}".encode("utf-8")).hexdigest()[:12]
        stamp = time.strftime("%Y-%m-%d")
        return Alert(
            id=f"air-{category}-{stamp}-{digest}", title=title, category=category,
            severity=severity, source="Air quality (Open-Meteo)", headline=headline,
            description=description, instruction=instruction, onset=onset, ends="",
            derived=True, sound="generic", icon=CATEGORY_META[category][1],
        )

    onset = cur.get("time") or ""
    if isinstance(us, (int, float)):
        if us >= 200:
            out.append(make("Air quality: very unhealthy", "air", "extreme",
                            f"US AQI {us:.0f}",
                            "Air pollution is very high. Long exposure is risky for everyone.",
                            "Stay indoors with windows closed. Use a filter if you have one."))
        elif us >= 150:
            out.append(make("Air quality: unhealthy", "air", "severe",
                            f"US AQI {us:.0f}",
                            "Air pollution is high. Everyone may feel effects; sensitive people feel more.",
                            "Reduce long or hard activity outside. Move exercise indoors."))
        elif us >= 100:
            out.append(make("Air quality: poor", "air", "moderate",
                            f"US AQI {us:.0f}",
                            "Air pollution is raised. Sensitive people may feel effects.",
                            "Sensitive people should take breaks and reduce hard exercise outside."))
    elif isinstance(eu, (int, float)):
        if eu >= 80:
            sev, title = "severe", "Air quality: very poor"
        elif eu >= 60:
            sev, title = "moderate", "Air quality: poor"
        elif eu >= 40:
            sev, title = "minor", "Air quality: moderate"
        else:
            sev = None
        if sev:
            out.append(make(title, "air", sev, f"European AQI {eu:.0f}",
                            "Air pollution is raised for this place.",
                            "Check local advice and reduce hard exercise outside if you are sensitive."))

    allowed = None if allergens is None else {str(k) for k in allergens}
    pollens = {k: cur.get(k) for k in POLLEN_FIELDS
               if isinstance(cur.get(k), (int, float))
               and (allowed is None or k in allowed)}
    if pollens:
        label, top = max(pollens.items(), key=lambda kv: kv[1])
        if top >= 50:
            names = {"grass_pollen": "Grass", "birch_pollen": "Birch", "alder_pollen": "Alder",
                     "olive_pollen": "Olive", "ragweed_pollen": "Ragweed", "mugwort_pollen": "Mugwort"}
            sev = "severe" if top >= 200 else "moderate"
            out.append(make("High pollen", "pollen", sev, f"{names.get(label, label)} pollen is high",
                            f"Pollen count is {top:.0f} grains/m3. Dry, windy weather raises it.",
                            "Keep windows closed in the morning. Shower after time outside."))
    return out


POLLEN_NAMES = {
    "grass_pollen": "Grass", "birch_pollen": "Birch", "alder_pollen": "Alder",
    "olive_pollen": "Olive", "ragweed_pollen": "Ragweed", "mugwort_pollen": "Mugwort",
}


def thunderstorm_asthma_risk(weather: dict | None, air: dict | None,
                             allergens: list | None = None) -> dict | None:
    """Pollen plus forecast thunderstorms: thunderstorm asthma risk."""
    if not weather or not isinstance(air, dict) or air.get("unavailable") or air.get("stale"):
        return None
    cur_air = air.get("current") or {}
    allowed = None if allergens is None else {str(k) for k in allergens}
    pollens = {k: cur_air.get(k) for k in POLLEN_FIELDS
               if isinstance(cur_air.get(k), (int, float))
               and (allowed is None or k in allowed)}
    if not pollens:
        return None
    label, top = max(pollens.items(), key=lambda kv: kv[1])
    if top < 15:
        return None
    hourly = weather.get("hourly") or {}
    times = hourly.get("time") or []
    code = hourly.get("code") or []
    cape = hourly.get("cape") or []
    precip = hourly.get("precip") or []
    storm_i = None
    storm_hard = False
    for i in range(min(24, len(times))):
        c = code[i] if i < len(code) else None
        cap = cape[i] if i < len(cape) else None
        rain = precip[i] if i < len(precip) else None
        thunder = isinstance(c, (int, float)) and c >= 95
        unstable = (isinstance(cap, (int, float)) and cap >= 800
                    and isinstance(rain, (int, float)) and rain >= 0.1)
        if thunder or unstable:
            storm_i = i
            storm_hard = thunder or (isinstance(cap, (int, float)) and cap >= 1000)
            break
    if storm_i is None:
        return None
    high = bool(top >= 50 and storm_hard)
    onset = str(times[storm_i]) if storm_i < len(times) else ""
    hhmm = onset[11:16] if len(onset) >= 16 else ""
    headline = f"{POLLEN_NAMES.get(label, label)} pollen {top:.0f} with thunderstorms"
    if hhmm:
        headline += f" from {hhmm}"
    return {"risk": "high" if high else "moderate", "pollen": top,
            "pollen_name": POLLEN_NAMES.get(label, label), "onset": onset,
            "storm_index": storm_i, "headline": headline}


def derive_asthma_alerts(weather: dict | None, air: dict | None,
                         allergens: list | None = None) -> list[Alert]:
    info = thunderstorm_asthma_risk(weather, air, allergens=allergens)
    if not info:
        return []
    times = ((weather or {}).get("hourly") or {}).get("time") or []
    end_i = min(len(times) - 1, int(info.get("storm_index") or 0) + 4) if times else 0
    ends = str(times[end_i]) if 0 <= end_i < len(times) else ""
    return [_mk(
        "Thunderstorm Asthma Alert", "asthma",
        "severe" if info["risk"] == "high" else "moderate",
        info["headline"],
        ("Thunderstorms can burst pollen grains into the air and push them to ground level. "
         "People with asthma or hay fever can have sudden breathing problems."),
        ("Stay indoors with windows closed before and during the storm. Keep your reliever "
         "inhaler near you, follow your asthma action plan and seek help for breathing trouble."),
        onset=info["onset"], ends=ends, key="asthma",
    )]


# ------------------------------------------------------------------ custom rules
def derive_custom_alerts(weather: dict, place: dict, rules: dict | None,
                         station: dict | None = None) -> list[Alert]:
    """Alerts from limits set by the user, not from a fixed forecast rule.

    Fresh readings from a home weather station are checked first. If the
    station is off or not fresh, the forecast is used as before.
    """
    rules = rules or {}
    if not rules.get("enabled"):
        return []
    hourly = weather.get("hourly") or {}
    times = hourly.get("time") or []
    if not times:
        return []
    out: list[Alert] = []

    def series(key):
        return (hourly.get(key) or [])[:24]

    def first_index(values, test):
        for i, value in enumerate(values):
            if isinstance(value, (int, float)) and test(value):
                return i, float(value)
        return None, None

    def when(i):
        return times[i] if 0 <= i < len(times) else ""

    def add(title, category, severity, when_text, headline, description, key):
        alert = _mk(title, category, severity, headline, description, onset=when_text, key=key)
        alert.source = "Your rule"
        alert.id = f"rule-{key}-{when_text[:10]}"
        alert.icon = CATEGORY_META.get(category, CATEGORY_META["other"])[1]
        out.append(alert)

    # A fresh home station can hit the limits with measured values. Only use
    # values whose timestamp is not older than 30 minutes.
    station_cfg = None
    if isinstance(station, dict):
        station_cfg = station
        fresh = bool(station.get("ok", True))
        stamp = str(station.get("observed_at") or station.get("fetched_at") or "")
        if fresh and stamp:
            try:
                from datetime import timezone as _tz
                observed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if observed.tzinfo is None:
                    observed = observed.replace(tzinfo=_tz.utc)
                if time.time() - observed.timestamp() > 1800:
                    fresh = False
            except (ValueError, TypeError, OSError):
                pass
        if not fresh:
            station_cfg = None
    now_stamp = time.strftime("%Y-%m-%dT%H:%M")

    def station_number(key):
        if not isinstance(station_cfg, dict):
            return None
        value = station_cfg.get(key)
        return float(value) if isinstance(value, (int, float)) else None

    wind = float(rules.get("wind") or 0)
    if wind > 0:
        station_wind = None
        for key in ("gust_kmh", "wind_kmh"):
            candidate = station_number(key)
            if candidate is not None and candidate >= wind:
                station_wind = candidate
                break
        if station_wind is not None:
            severe = station_wind >= wind * 1.5
            add("Your wind limit reached", "wind", "severe" if severe else "moderate",
                now_stamp, f"Station wind {station_wind:.0f} km/h",
                f"Your home station measures at or above your limit of {wind:.0f} km/h. "
                "Secure loose objects outside and take care near trees and buildings.", "wind")
        else:
            i, value = first_index(series("gust"), lambda v: v >= wind)
            if i is None:
                i, value = first_index(series("wind"), lambda v: v >= wind)
            if i is not None:
                severe = value >= wind * 1.5
                add("Your wind limit reached", "wind", "severe" if severe else "moderate",
                    when(i), f"Wind near {value:.0f} km/h around {when(i)[11:16]}",
                    f"This is at or above your limit of {wind:.0f} km/h. Secure loose objects "
                    "outside and take care near trees and buildings.", "wind")

    rain = float(rules.get("rain") or 0)
    if rain > 0:
        station_rain = station_number("rain_mm")
        if station_rain is not None and station_rain >= rain:
            severe = station_rain >= rain * 1.5
            add("Your rain limit reached", "rain", "severe" if severe else "moderate",
                now_stamp, f"Station rain {station_rain:.1f} mm",
                f"Your home station measures at or above your limit of {rain:.1f} mm. "
                "Check drains and take care on low roads.", "rain")
            i, value = (None, None)
        else:
            i, value = first_index(series("precip"), lambda v: v >= rain)
        if i is not None:
            severe = value >= rain * 1.5
            add("Your rain limit reached", "rain", "severe" if severe else "moderate",
                when(i), f"Rain near {value:.1f} mm in one hour around {when(i)[11:16]}",
                f"This is at or above your limit of {rain:.1f} mm in one hour. "
                "Check drains and take care on low roads.", "rain")

    heat = float(rules.get("heat") or 0)
    if heat > 0:
        station_temp = station_number("temp_c")
        if station_temp is not None and station_temp >= heat:
            severe = station_temp >= heat + 4
            add("Your heat limit reached", "heat", "severe" if severe else "moderate",
                now_stamp, f"Station temperature {station_temp:.0f} °C",
                f"Your home station measures at or above your limit of {heat:.0f} °C. "
                "Drink water, use shade and check on people who are alone.", "heat")
            i, value = (None, None)
        else:
            i, value = first_index(series("temp"), lambda v: v >= heat)
        if i is not None:
            severe = value >= heat + 4
            add("Your heat limit reached", "heat", "severe" if severe else "moderate",
                when(i), f"Temperature near {value:.0f} °C around {when(i)[11:16]}",
                f"This is at or above your limit of {heat:.0f} °C. Drink water, "
                "use shade and check on people who are alone.", "heat")

    cold = float(rules.get("cold") or 0)
    if cold != 0:
        station_temp = station_number("temp_c")
        if station_temp is not None and station_temp <= cold:
            severe = station_temp <= cold - 5
            add("Your cold limit reached", "cold", "severe" if severe else "moderate",
                now_stamp, f"Station temperature {station_temp:.0f} °C",
                f"Your home station measures at or below your limit of {cold:.0f} °C. "
                "Protect plants, pipes and anyone who sleeps outside.", "cold")
            i, value = (None, None)
        else:
            i, value = first_index(series("temp"), lambda v: v <= cold)
        if i is not None:
            severe = value <= cold - 5
            add("Your cold limit reached", "cold", "severe" if severe else "moderate",
                when(i), f"Temperature near {value:.0f} °C around {when(i)[11:16]}",
                f"This is at or below your limit of {cold:.0f} °C. Protect plants, "
                "pipes and anyone who sleeps outside.", "cold")

    drop_limit = float(rules.get("pressure_drop") or 0)
    if drop_limit > 0 and not any(a.category == "wind" for a in out):
        drop = weather.get("current", {}).get("pressure_drop_3h")
        if isinstance(drop, (int, float)) and drop >= drop_limit:
            add("Fast pressure drop", "wind", "severe" if drop >= drop_limit * 1.5 else "moderate",
                when(0), f"Pressure fell {drop:.1f} hPa in three hours",
                    "A fast drop often comes before strong wind or a storm. "
                    "Check the forecast and secure loose objects outside.", "pressure")
    return out


# ------------------------------------------------------------------ combine
def from_plain_alert(raw: dict, place: dict | None = None) -> Alert:
    """Convert plain dictionaries from the lightning and space modules."""
    category = str(raw.get("category") or "other")
    severity = str(raw.get("severity") or "moderate").lower()
    if severity not in SEVERITY_RANK:
        severity = "moderate"
    title = str(raw.get("title") or CATEGORY_META.get(category, CATEGORY_META["other"])[0])
    onset = str(raw.get("onset") or "")
    key = str(raw.get("key") or "")
    digest = hashlib.sha1(f"{category}|{title}|{onset}|{raw.get('headline') or ''}".encode("utf-8")).hexdigest()[:10]
    stamp = onset[:10] or time.strftime("%Y-%m-%d")
    alert_id = str(raw.get("id") or f"{category}-{key or 'alert'}-{stamp}-{digest}")
    extra = {k: v for k, v in raw.items()
             if k not in ("id", "title", "category", "severity", "source", "headline",
                          "description", "instruction", "onset", "ends", "link")}
    return Alert(
        id=alert_id, title=title, category=category, severity=severity,
        source=str(raw.get("source") or CATEGORY_META.get(category, CATEGORY_META["other"])[0]),
        headline=str(raw.get("headline") or ""),
        description=str(raw.get("description") or ""),
        instruction=str(raw.get("instruction") or ""),
        area=str(raw.get("area") or ""), onset=onset, ends=str(raw.get("ends") or ""),
        link=str(raw.get("link") or "https://open-meteo.com"),
        derived=bool(raw.get("derived", True)),
        sound=str(raw.get("sound") or sound_for(category)),
        icon=str(raw.get("icon") or CATEGORY_META.get(category, CATEGORY_META["other"])[1]),
        extra=extra,
    )


def forecast_snapshot(weather: dict | None) -> dict:
    """Save the first seven daily forecast values for later comparison."""
    daily = (weather or {}).get("daily") or {}
    dates = daily.get("time") or []
    out = {}
    for i, day in enumerate(dates[:7]):
        def pick(name):
            values = daily.get(name) or []
            value = values[i] if i < len(values) else None
            return value if isinstance(value, (int, float)) else None
        out[str(day)[:10]] = {
            "tmax": pick("tmax"), "tmin": pick("tmin"),
            "rain": pick("precip_sum"), "prob": pick("prob_max"),
            "gust": pick("gust_max"),
        }
    return out


def diff_forecast(previous: dict | None, current: dict | None) -> list[dict]:
    """Find meaningful forecast changes between two snapshots."""
    if not isinstance(previous, dict) or not isinstance(current, dict):
        return []
    changes = []
    for day in sorted(set(previous) & set(current)):
        old, new = previous.get(day) or {}, current.get(day) or {}
        for field, limit, kind in (("tmax", 5.0, "temp_high"), ("tmin", 5.0, "temp_low"),
                                   ("prob", 30.0, "rain_chance"), ("rain", 10.0, "rain_amount"),
                                   ("gust", 20.0, "wind_gust")):
            a, b = old.get(field), new.get(field)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(b - a) >= limit:
                changes.append({"date": day, "field": field, "kind": kind,
                                "old": a, "new": b})
    return changes


def merge_forecast_changes(existing: dict | None, new_changes: list[dict],
                           today: str) -> dict:
    """Keep current changes until their day ends.

    ``new_changes`` is the full change list for the current forecast compared
    with the saved first forecast of each day. A day that has changes is
    replaced, so a reverted forecast removes its old alert.
    """
    grouped: dict[str, list[dict]] = {}
    for change in new_changes or []:
        if not isinstance(change, dict):
            continue
        day = str(change.get("date") or "")
        if not day or day < today:
            continue
        rows = grouped.setdefault(day, [])
        rows[:] = [r for r in rows if r.get("kind") != change.get("kind")]
        rows.append(dict(change))
    return {day: rows for day, rows in grouped.items() if rows}


def forecast_change_alerts(place: dict | None, changes_by_day: dict | None) -> list[Alert]:
    """Make one alert for each stored forecast change."""
    out = []
    fields = (("temp_high", "High temperature", "°C", "{old:.0f}°C to {new:.0f}°C"),
              ("temp_low", "Low temperature", "°C", "{old:.0f}°C to {new:.0f}°C"),
              ("rain_chance", "Rain chance", "%", "{old:.0f}% to {new:.0f}%"),
              ("rain_amount", "Rain amount", "mm", "{old:.0f} mm to {new:.0f} mm"),
              ("wind_gust", "Wind gust", "km/h", "{old:.0f} to {new:.0f} km/h"))
    for day, rows in sorted((changes_by_day or {}).items()):
        for change in rows or []:
            kind = str(change.get("kind") or "")
            match = next((item for item in fields if item[0] == kind), None)
            if not match:
                continue
            old, new = change.get("old"), change.get("new")
            if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
                continue
            name = match[1]
            if kind.startswith("temp"):
                direction = "rose" if new > old else "fell"
            elif kind.startswith("rain") or kind == "wind_gust":
                direction = "rose" if new > old else "fell"
            else:
                direction = "changed"
            try:
                headline = f"{day}: {name.lower()} {direction} from {match[3].format(old=old, new=new)}"
            except (ValueError, KeyError):
                headline = f"{day}: {name} changed"
            digest = hashlib.sha1(f"{day}|{kind}|{round(float(new), 1)}".encode()).hexdigest()[:10]
            out.append(Alert(
                id=f"change-{day}-{kind}-{digest}",
                title=f"Forecast changed: {day} {name.lower()}",
                category="change", severity="moderate", source="Forecast watch",
                headline=headline,
                description=(f"The forecast for {day} changed since the last check. "
                             f"{name}: {match[3].format(old=old, new=new)}."),
                instruction="Check the updated forecast and adjust outdoor plans.",
                onset=day, ends=day, link="https://open-meteo.com", derived=True,
                sound="generic", icon="forecast", extra={"kind": kind, "field": match[0],
                                                           "old": old, "new": new},
            ))
    return out


def event_alerts(rows: list[dict] | None, places: dict | None = None) -> list[Alert]:
    """Turn risky event assessments into alerts."""
    out = []
    places = places or {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        level = str(row.get("level") or "watch")
        reasons = row.get("reasons") or []
        name = str(row.get("name") or "Event")
        day = str(row.get("date") or "")
        start = str(row.get("start") or "")
        end = str(row.get("end") or "")
        place_key = str(row.get("place_key") or "")
        place_name = str(row.get("place_name") or (places.get(place_key) or {}).get("name") or "")
        severity = "severe" if level == "poor" else "moderate"
        reason_text = ", ".join(str(r) for r in reasons) or "weather risk"
        event_id = str(row.get("id") or f"{name}-{day}")
        out.append(Alert(
            id=f"event-{event_id}-{level}-{day}",
            title=f"Event weather: {name}", category="event", severity=severity,
            source="Event watch",
            headline=f"{name} on {day} {start}–{end}: {level.title()} weather ({reason_text})",
            description=(f"Your planned event at {place_name or 'your place'} may have "
                         f"weather problems. Watch items: {reason_text}."),
            instruction="Check the event forecast again before you go. Have a dry or indoor backup.",
            area=place_name, onset=f"{day}T{start}" if day and start else day,
            ends=f"{day}T{end}" if day and end else day,
            link="https://open-meteo.com", derived=True, sound="generic", icon="clock",
            extra={"event_id": event_id, "level": level, "reasons": list(reasons),
                   "place_key": place_key},
        ))
    return out


def build_alerts(weather: dict | None, place: dict, nws: list | None = None,
                 gdacs: list | None = None, spc: dict | None = None,
                 eccc: list | None = None, air: dict | None = None,
                 settings=None, regional: list | None = None,
                 lightning: dict | None = None, space: dict | None = None,
                 station: dict | None = None, extra_alerts: list | None = None,
                 river: dict | None = None, tides: dict | None = None,
                 cyclones: dict | None = None, smoke: dict | None = None,
                 solar: dict | None = None) -> list[Alert]:
    alerts: list[Alert] = []
    for raw in nws or []:
        try:
            alerts.append(from_nws(raw))
        except Exception:
            continue
    for raw in regional or []:
        try:
            feed = str(raw.get("feed") or "").lower()
            if feed == "dwd":
                alerts.append(from_dwd(raw))
            elif feed == "meteoalarm":
                alerts.append(from_meteoalarm(raw))
            elif feed == "bom":
                alerts.append(from_bom(raw))
            elif feed == "hko":
                alerts.append(from_hko(raw))
            elif feed == "inmet":
                alerts.append(from_inmet(raw))
        except Exception:
            continue
    for raw in gdacs or []:
        try:
            alerts.append(from_gdacs(raw))
        except Exception:
            continue
    if spc:
        try:
            alerts.append(from_spc(spc))
        except Exception:
            pass
    for raw in eccc or []:
        try:
            alerts.append(from_eccc(raw))
        except Exception:
            continue
    if weather:
        try:
            alerts.extend(derive_alerts(weather, place))
        except Exception:
            pass
        if settings is not None:
            try:
                alerts.extend(derive_custom_alerts(
                    weather, place, settings.get("custom_rules", {}) or {}, station=station))
            except Exception:
                pass
    if isinstance(air, dict) and not air.get("unavailable") and not air.get("stale"):
        try:
            allergens = settings.get("allergens") if settings is not None else None
            alerts.extend(derive_health_alerts(air, allergens=allergens))
            alerts.extend(derive_asthma_alerts(weather, air, allergens=allergens))
        except Exception:
            pass
    if isinstance(lightning, dict):
        try:
            from . import lightning as lightning_mod
            radius = 25.0
            if settings is not None:
                radius = float(settings.get("lightning_radius_km", 25) or 25)
            for raw in lightning_mod.derive_alerts(lightning, place, radius_km=radius):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if isinstance(space, dict):
        try:
            from . import space as space_mod
            for raw in space_mod.derive_alerts(space, place):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    river_cfg = (settings.get("river", {}) if settings is not None else {}) or {}
    coast_cfg = (settings.get("coast", {}) if settings is not None else {}) or {}
    smoke_cfg = (settings.get("smoke", {}) if settings is not None else {}) or {}
    garden_cfg = (settings.get("garden", {}) if settings is not None else {}) or {}
    solar_cfg = (settings.get("solar", {}) if settings is not None else {}) or {}
    if isinstance(river, dict):
        try:
            from . import river as river_mod
            for raw in river_mod.derive_alerts(river, place,
                                               rise_m=float(river_cfg.get("rise_m", 0.5) or 0.5)):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if isinstance(tides, dict):
        try:
            from . import tides as tides_mod
            for raw in tides_mod.derive_alerts(tides, place):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if isinstance(cyclones, dict):
        try:
            from . import cyclones as cyclones_mod
            for raw in cyclones_mod.derive_alerts(cyclones, place):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if isinstance(smoke, dict):
        try:
            from . import smoke as smoke_mod
            for raw in smoke_mod.derive_alerts(
                    smoke, place, pm25_limit=float(smoke_cfg.get("pm25_limit", 35) or 35)):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if weather:
        try:
            from . import garden as garden_mod
            garden_data = garden_mod.analyze(
                weather, soil_min_pct=float(garden_cfg.get("soil_min_pct", 15) or 15))
            for raw in garden_mod.derive_alerts(
                    garden_data, place,
                    soil_min_pct=float(garden_cfg.get("soil_min_pct", 15) or 15)):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    if isinstance(solar, dict) and solar_cfg.get("enabled", True):
        try:
            from . import solar as solar_mod
            for raw in solar_mod.derive_alerts(
                    solar, place, low_kwh=float(solar_cfg.get("low_kwh", 1.0) or 0.0)):
                alerts.append(from_plain_alert(raw, place))
        except Exception:
            pass
    for extra in extra_alerts or []:
        if isinstance(extra, Alert):
            alerts.append(extra)

    # de-duplicate: official wins over derived for the same category. A user
    # rule can replace the general forecast alert with the same category, but
    # only when the rule is at least as severe. A lower limit must never hide
    # a more serious built-in forecast alert.
    official_cats = {a.category for a in alerts if not a.derived}
    custom_rank: dict[str, int] = {}
    builtin_rank: dict[str, int] = {}
    for alert in alerts:
        if alert.source == "Your rule":
            custom_rank[alert.category] = max(custom_rank.get(alert.category, 0), alert.rank)
        elif alert.derived:
            builtin_rank[alert.category] = max(builtin_rank.get(alert.category, 0), alert.rank)
    merged: list[Alert] = []
    for alert in alerts:
        if alert.derived and alert.category in official_cats:
            continue
        if alert.source == "Your rule" and builtin_rank.get(alert.category, -1) > alert.rank:
            continue
        if (alert.source != "Your rule" and alert.derived
                and custom_rank.get(alert.category, -1) >= alert.rank):
            continue
        merged.append(alert)
    merged.sort(key=lambda a: (-a.rank, a.title.lower()))
    return merged


def in_quiet_hours(settings, now=None) -> bool:
    rule = settings.get("quiet_hours", {}) or {}
    if not rule.get("enabled"):
        return False
    start = str(rule.get("start") or "22:00")
    end = str(rule.get("end") or "07:00")
    current = (now or datetime.now()).strftime("%H:%M")
    if start <= end:
        return start <= current < end
    return current >= start or current < end


def _decision_state(settings, cooldowns: dict | None = None) -> dict:
    return {
        "enabled": bool(settings.get("notifications", True)),
        "snoozed": float(settings.get("snooze_until", 0) or 0) > time.time(),
        "floor": SEVERITY_RANK.get(settings.get("notify_min_severity", "minor"), 0),
        "types": settings.get("notify_types", {}) or {},
        "mutes": settings.get("mutes", {}) or {},
        "today": datetime.now().date().isoformat(),
        "quiet": in_quiet_hours(settings),
        "quiet_allow": (settings.get("quiet_hours", {}) or {}).get("allow_extreme", True),
        "official": bool(settings.get("notify_official", True)),
        "derived": bool(settings.get("notify_derived", True)),
        "cooldowns": (settings.get("alert_cooldowns", {}) or {}) if cooldowns is None else cooldowns,
        "cooldown_seconds": max(0, int(settings.get("notify_cooldown_minutes", 30) or 0)) * 60,
        "now": time.time(),
    }


def _cooldown_key(alert: Alert) -> str:
    return f"{alert.extra.get('place_key', '')}|{alert.category}"


def notification_reason(alert: Alert, state: dict) -> str:
    """One decision table for both sending and explaining notifications."""
    if not state["enabled"]:
        return "off"
    if state["snoozed"]:
        return "snooze"
    if alert.rank < state["floor"]:
        return "severity"
    if not state["types"].get(alert.category, True):
        return "type"
    if str(state["mutes"].get(alert.category) or "") >= state["today"]:
        return "mute"
    if state["quiet"] and not (state["quiet_allow"] and alert.rank >= 3):
        return "quiet"
    if alert.derived and not state["derived"]:
        return "forecast"
    if not alert.derived and not state["official"]:
        return "official"
    # A short pause for small alerts of the same type at the same place.
    # Severe and extreme alerts always pass.
    if alert.rank < 2 and state["cooldown_seconds"] > 0:
        last = float(state["cooldowns"].get(_cooldown_key(alert), 0) or 0)
        if last and state["now"] - last < state["cooldown_seconds"]:
            return "cooldown"
    return "sent"


def filter_for_notifications(alerts: list[Alert], settings) -> list[Alert]:
    state = _decision_state(settings)
    fresh = [a for a in alerts if notification_reason(a, state) == "sent"]
    if state["snoozed"] or not state["enabled"]:
        return []
    return [a for a in fresh if not settings.was_seen(a.signature())
            and not settings.was_acknowledged(a.signature())]


def should_ack(alert: Alert, settings=None) -> bool:
    """True when an alert asks for an acknowledgement button."""
    if getattr(alert, "rank", 0) < 2:
        return False
    if settings is None:
        return True
    cfg = settings.get("alert_ack", {}) or {}
    return bool(cfg.get("enabled", True))


def ack_repeat_interval(settings) -> float:
    cfg = (settings.get("alert_ack", {}) if settings is not None else {}) or {}
    try:
        minutes = int(cfg.get("repeat_minutes", 5) or 5)
    except (TypeError, ValueError):
        minutes = 5
    return max(30.0, minutes * 60.0)


def ack_repeat_due(settings, now: float, last_sent: float, repeats: int,
                   rank: int) -> bool:
    """Pure decision helper for repeating an unacknowledged alert."""
    if rank < 2:
        return False
    cfg = (settings.get("alert_ack", {}) if settings is not None else {}) or {}
    if not cfg.get("enabled", True):
        return False
    try:
        max_repeats = int(cfg.get("max_repeats", 0) or 0)
    except (TypeError, ValueError):
        max_repeats = 0
    # Zero means repeat until the alert is acknowledged or no longer active.
    if max_repeats > 0 and int(repeats or 0) >= max_repeats:
        return False
    return float(now) - float(last_sent or 0) >= ack_repeat_interval(settings)


def explain_notifications(alerts: list[Alert], settings, cooldowns: dict | None = None) -> list[dict]:
    """Say why each active alert will or will not send a Windows popup."""
    state = _decision_state(settings, cooldowns=cooldowns)
    out = []
    for alert in alerts:
        reason = notification_reason(alert, state)
        if reason == "sent" and (settings.was_seen(alert.signature())
                                  or settings.was_acknowledged(alert.signature())):
            reason = "seen"
        out.append({"alert": alert, "reason": reason, "sent": reason == "sent"})
    return out


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="minutes")
