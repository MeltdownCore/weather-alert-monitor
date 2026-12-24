"""Display-time translation of alert text written by the app.

Official alerts (NWS, DWD, MeteoAlarm, ...) stay in their source language.
Derived alerts (forecast analysis, health, garden, river, ...) are created
and stored in English, so IDs, hashes and history stay stable. At display
time ``localize()`` maps that text through the catalog of the current
language: exact sentences first, then templates with ``{0}`` placeholders.
Text without a catalog entry stays in English. Placeholders keep the same
number in every language.

Catalogs live in ``alert_lang_<code>.py``. Each file holds ``T``, a dict from
the English key (one entry of ``EN_KEYS`` below) to the translated text.
"""
from __future__ import annotations

import copy
import importlib
import re
from functools import lru_cache

from . import i18n

EN_KEYS = [
    # ----- source labels
    "Forecast analysis",
    "Air quality (Open-Meteo)",
    "Your rule",
    "Forecast watch",
    "Event watch",
    "Garden watch (Open-Meteo)",
    "Solar forecast (Open-Meteo)",
    # ----- forecast analysis: titles
    "Severe Thunderstorm Warning",
    "Thunderstorm Advisory",
    "Flash Flood Warning",
    "Flood Watch",
    "High Wind Warning",
    "Wind Advisory",
    "Extreme Heat Warning",
    "Heat Advisory",
    "Extreme Cold Warning",
    "Cold Advisory",
    "Ice Storm Warning",
    "Freezing Rain Advisory",
    "Black Ice Advisory",
    "Blizzard Warning",
    "Winter Storm Warning",
    "Snow Squall Warning",
    "Snow Advisory",
    "Light Snow Advisory",
    "Blowing Snow Advisory",
    "Snow Report",
    "Dense Fog Advisory",
    "Extreme UV Alert",
    "Storm Warning",
    # ----- forecast analysis: headlines
    "Severe storms possible from {0}",
    "Thunderstorms possible around {0}",
    "Very heavy rain expected near {0}",
    "Wet period: {0} mm of rain in 24 h",
    "Damaging gusts near {0} km/h",
    "Strong gusts up to {0} km/h",
    "Feels like {0}°C",
    "Hot: feels like {0}°C",
    "Very cold: feels like {0}°C",
    "Freezing rain expected",
    "Freezing drizzle possible",
    "Icy roads and paths possible",
    "Blizzard conditions: {0} cm of snow, gusts near {1} km/h",
    "Heavy snow: {0} cm in 24 h",
    "Sudden heavy snow: {0} cm in 1 h with gusts near {1} km/h",
    "Snowfall up to {0} cm",
    "Snowfall up to {0} cm ({1} cm in 1 h)",
    "blowing snow gusts {0} km/h",
    "Light snow: up to {0} cm in 24 h",
    "Blowing snow with gusts near {0} km/h",
    "Blowing snow possible",
    "{0} cm expected in 48 h",
    "depth {0} cm",
    "Visibility near {0} m",
    "UV index {0}",
    "Very low pressure: {0} hPa",
    # ----- forecast analysis: descriptions
    "Forecast model shows thunderstorm activity with wind gusts near {0} km/h and rain of about {1} mm in an hour.",
    "Scattered thunderstorms are in the forecast with gusts near {0} km/h.",
    "Up to {0} mm of rain is possible in a short period.",
    "Small rivers, underpasses and low roads can flood quickly.",
    "Sustained rain may cause river and surface flooding in low areas.",
    "Wind gusts may reach {0} km/h around {1}.",
    "Loose objects can be thrown and branches can break.",
    "It will be windy with strong gusts in exposed places.",
    "Apparent temperature may reach {0}°C around {1}.",
    "Heat illness is likely with long exposure.",
    "High heat and humidity for this location.",
    "Frostbite can occur on exposed skin in a short time.",
    "Low apparent temperatures are expected.",
    "Freezing rain can glaze roads, steps, trees and power lines.",
    "Icy surfaces are likely.",
    "Rain, wet snow or melting snow can freeze on roads, bridges and paths near or below 0 °C.",
    "Heavy snow with strong wind and very low visibility can make travel dangerous.",
    "Snowfall near {0} cm is possible in the next 24 hours.",
    "Travel can become difficult.",
    "A brief burst of intense snow can drop visibility to near zero and coat roads in minutes.",
    "Moderate snow may make roads slippery and reduce visibility.",
    "Light to moderate snow may make roads slippery.",
    "A dusting to light snow can make roads and paths slick, especially overnight.",
    "Strong wind can lift snow from the ground and make visibility drop quickly on roads.",
    "Snow is forecast or lying on the ground near this place.",
    "Dense fog can reduce visibility quickly, especially near water and in valleys.",
    "UV radiation is extreme at midday.",
    "Skin can burn quickly.",
    "A deep low pressure system with storm-force gusts is nearby.",
    # ----- forecast analysis: instructions
    "Move indoors and stay away from windows.",
    "Delay outdoor plans.",
    "Expect lightning, heavy rain and sudden strong wind.",
    "Keep an eye on the sky and have a plan to move indoors.",
    "Do not drive through flooded roads.",
    "Move away from streams and low ground.",
    "Turn around, don't drown.",
    "Check local rivers and avoid low roads during heavy bursts.",
    "Secure loose items outside.",
    "Avoid trees and scaffolding.",
    "Delay high-sided vehicle trips.",
    "Tie down light objects and take care when driving high-sided vehicles.",
    "Drink water often, avoid the sun at midday and check on older people and pets.",
    "Take breaks in the shade and keep hydrated.",
    "Cover all skin, limit time outside and keep pets indoors.",
    "Dress in layers and watch for icy patches.",
    "Avoid driving and walking on untreated surfaces.",
    "Charge your phone in case of power cuts.",
    "Slow down and leave extra distance.",
    "Watch for ice on bridges and shaded roads.",
    "Treat steps and paths if you can.",
    "Avoid travel.",
    "If you must go out, carry warm clothes, water and a phone charger.",
    "Check on neighbours and keep heating fuel ready.",
    "Delay unnecessary travel.",
    "Carry warm clothes and a phone charger if you must drive.",
    "Delay travel until the squall passes.",
    "Slow down, use low-beam lights and keep a wide gap.",
    "Allow extra travel time, clear paths and watch for ice on bridges.",
    "Allow extra travel time and watch for ice on bridges.",
    "Watch for icy patches on bridges and steps.",
    "Allow a little extra travel time.",
    "Slow down, use low-beam lights and watch for sudden whiteout conditions.",
    "Check the Snow report on the Outdoors page and watch for icy patches.",
    "Use low-beam lights, slow down and keep a large gap to the car in front.",
    "Use sunscreen, a hat and sunglasses.",
    "Stay in shade near midday.",
    "Stay indoors, keep away from windows and follow local authority advice.",
    # ----- pollen names and other values
    "Grass",
    "Birch",
    "Alder",
    "Olive",
    "Ragweed",
    "Mugwort",
    "high temperature",
    "low temperature",
    "rain chance",
    "rain amount",
    "wind gust",
    "Watch",
    "Poor",
    "your place",
    # ----- tropical cyclone classes
    "Tropical Depression",
    "Tropical Storm",
    "Hurricane",
    "Major Hurricane",
    "Post-Tropical Cyclone",
    "Subtropical Depression",
    "Subtropical Storm",
    "Disturbance",
    "Low",
    "Extratropical Cyclone",
    "Tropical cyclone",
    # ----- air quality, pollen, asthma
    "Air quality: very unhealthy",
    "Air quality: unhealthy",
    "Air quality: poor",
    "Air quality: very poor",
    "Air quality: moderate",
    "High pollen",
    "Thunderstorm Asthma Alert",
    "US AQI {0}",
    "European AQI {0}",
    "{0} pollen is high",
    "{0} pollen {1} with thunderstorms",
    "{0} pollen {1} with thunderstorms from {2}",
    "Air pollution is very high.",
    "Long exposure is risky for everyone.",
    "Stay indoors with windows closed.",
    "Use a filter if you have one.",
    "Air pollution is high.",
    "Everyone may feel effects; sensitive people feel more.",
    "Reduce long or hard activity outside.",
    "Move exercise indoors.",
    "Air pollution is raised.",
    "Sensitive people may feel effects.",
    "Sensitive people should take breaks and reduce hard exercise outside.",
    "Air pollution is raised for this place.",
    "Check local advice and reduce hard exercise outside if you are sensitive.",
    "Pollen count is {0} grains/m3.",
    "Dry, windy weather raises it.",
    "Keep windows closed in the morning.",
    "Shower after time outside.",
    "Thunderstorms can burst pollen grains into the air and push them to ground level.",
    "People with asthma or hay fever can have sudden breathing problems.",
    "Stay indoors with windows closed before and during the storm.",
    "Keep your reliever inhaler near you, follow your asthma action plan and seek help for breathing trouble.",
    # ----- custom rules
    "Your wind limit reached",
    "Your rain limit reached",
    "Your heat limit reached",
    "Your cold limit reached",
    "Fast pressure drop",
    "Station wind {0} km/h",
    "Wind near {0} km/h around {1}",
    "Station rain {0} mm",
    "Rain near {0} mm in one hour around {1}",
    "Station temperature {0} °C",
    "Temperature near {0} °C around {1}",
    "Pressure fell {0} hPa in three hours",
    "Your home station measures at or above your limit of {0} km/h.",
    "Your home station measures at or above your limit of {0} mm.",
    "Your home station measures at or above your limit of {0} °C.",
    "Your home station measures at or below your limit of {0} °C.",
    "This is at or above your limit of {0} km/h.",
    "This is at or above your limit of {0} mm in one hour.",
    "This is at or above your limit of {0} °C.",
    "This is at or below your limit of {0} °C.",
    "Secure loose objects outside and take care near trees and buildings.",
    "Check drains and take care on low roads.",
    "Drink water, use shade and check on people who are alone.",
    "Protect plants, pipes and anyone who sleeps outside.",
    "A fast drop often comes before strong wind or a storm.",
    "Check the forecast and secure loose objects outside.",
    # ----- forecast change
    "Forecast changed: {0} high temperature",
    "Forecast changed: {0} low temperature",
    "Forecast changed: {0} rain chance",
    "Forecast changed: {0} rain amount",
    "Forecast changed: {0} wind gust",
    "{0}: high temperature rose from {1}°C to {2}°C",
    "{0}: high temperature fell from {1}°C to {2}°C",
    "{0}: low temperature rose from {1}°C to {2}°C",
    "{0}: low temperature fell from {1}°C to {2}°C",
    "{0}: rain chance rose from {1}% to {2}%",
    "{0}: rain chance fell from {1}% to {2}%",
    "{0}: rain amount rose from {1} mm to {2} mm",
    "{0}: rain amount fell from {1} mm to {2} mm",
    "{0}: wind gust rose from {1} to {2} km/h",
    "{0}: wind gust fell from {1} to {2} km/h",
    "The forecast for {0} changed since the last check.",
    "High temperature: {0}°C to {1}°C.",
    "Low temperature: {0}°C to {1}°C.",
    "Rain chance: {0}% to {1}%.",
    "Rain amount: {0} mm to {1} mm.",
    "Wind gust: {0} to {1} km/h.",
    "Check the updated forecast and adjust outdoor plans.",
    # ----- events
    "Event weather: {0}",
    "{0} on {1} {2}–{3}: {4} weather ({5})",
    "Your planned event at {0} may have weather problems.",
    "Watch items: {0}.",
    "Check the event forecast again before you go.",
    "Have a dry or indoor backup.",
    # ----- river
    "River Flood Warning",
    "River Flood Advisory",
    "River Flood Watch",
    "River Level Rising",
    "Forecast {0} flooding at {1}: {2} m",
    "Forecast {0} flooding at {1}",
    "{0} at {1} m ({2} flooding)",
    "{0}: {1} flooding",
    "NOAA river gauge {0} near {1} reports or forecasts {2} flooding.",
    "The minor flood stage is {0} m.",
    "Forecast stage: {0} m.",
    "River levels can change quickly.",
    "Move people and valuables away from low river banks and underpasses.",
    "Follow local emergency advice.",
    "{0} rose {1} m",
    "{0} rose {1} m to {2} m",
    "Gauge {0} near {1} is rising faster than your {2} m alert limit.",
    "Flooding can follow.",
    "Watch river levels and local warnings.",
    "Keep away from fast water and move items away from low banks.",
    # ----- tides
    "High Tide Flood Risk",
    "Predicted high tide {0} m at {1}",
    "Predicted high tide {0} m at {1} ({2} m vs MHHW)",
    "NOAA tide station {0} predicts a high tide above the local Mean Higher High Water level.",
    "Astronomical tide only: onshore wind, waves and low pressure can raise water further.",
    "Move valuables away from low waterfront areas and avoid low coastal roads near high tide.",
    "Check local coastal flood advice and wind/wave forecasts.",
    # ----- cyclones
    "Forecast track within {0} km in about {1} h",
    "winds {0} km/h",
    "{0} {1}: {2} km away",
    "{0} {1} from NOAA NHC.",
    "pressure {0} hPa",
    "moving {0} at {1} km/h",
    "now {0} km from the place",
    "Follow NOAA NHC advisories and local emergency orders.",
    "Charge phones, store water, food and medicine for three days and know your nearest shelter or evacuation route.",
    # ----- lightning
    "Lightning very close",
    "Lightning nearby",
    "Nearest strike {0} km {1}",
    "Nearest strike {0} km",
    "{0} lightning flash detected near the place in the last {1} minutes.",
    "{0} lightning flashes detected near the place in the last {1} minutes.",
    "The nearest is {0} km {1}.",
    "The nearest is {0} km away.",
    "The last strike was about {0} minutes ago.",
    "The last strike was about {0} minute ago.",
    "The last strike was less than one minute ago.",
    "Wait at least 30 minutes after the last thunder or strike before going outside again.",
    # ----- space weather
    "Severe geomagnetic storm",
    "Geomagnetic storm",
    "Active space weather",
    "Aurora possible",
    "Kp index {0} ({1})",
    "A strong geomagnetic storm is active.",
    "Aurora can reach low latitudes.",
    "GPS, high-frequency radio and power grids may have problems at high latitudes.",
    "Expect possible GPS and radio problems.",
    "Follow local power and aviation advice and protect sensitive electronics.",
    "A geomagnetic storm is active.",
    "Aurora is possible at high latitudes.",
    "GPS and radio signals can be less stable.",
    "Expect possible GPS and radio problems at high latitudes and follow local power advice.",
    "Space weather is active.",
    "High-latitude aurora is possible and weak geomagnetic effects can occur.",
    "Aurora watchers should look for clear dark sky.",
    "No special action is needed for most people.",
    "Aurora chance {0}% near the place",
    "During the current geomagnetic storm the NOAA aurora model shows a chance to see aurora from this area.",
    "Look for clear, dark sky away from city lights.",
    "Check the night cloud forecast before you go out.",
    "Space weather: {0}",
    "NOAA SWPC reports: {0}.",
    "Radio, GPS and aurora conditions can change during this event.",
    "Follow NOAA SWPC updates.",
    "GPS and high-frequency radio can be less reliable during space weather events.",
    # ----- garden
    "Garden Watering Advisory",
    "Dry Soil Watch",
    "Garden Frost Warning",
    "Garden Frost Advisory",
    "Soil moisture {0}%",
    "limit {1}%",
    "rain next 24 h {2} mm",
    "limit {1} µg/m³",
    "Soil moisture near the surface is below your garden limit and little rain is expected.",
    "Evapotranspiration can dry beds further.",
    "Water deeply in the early morning or evening.",
    "Add mulch to keep moisture in the soil and check young plants.",
    "Low near {0} °C in the next 24 h",
    "Frost expected in the next 24 h",
    "Cold air can damage tender plants, seedlings and flowers near the ground.",
    "Bring pots inside or cover plants before evening.",
    "Protect seedlings and check greenhouse vents.",
    # ----- wildfire smoke
    "Wildfire Smoke Warning",
    "Wildfire Smoke Advisory",
    "PM2.5 {0} µg/m³",
    "Smoke from a nearby wildfire may reach this place",
    "Fine smoke particles from wildfires can reach the place and lower air quality.",
    "PM2.5 is the main smoke pollutant.",
    "The nearest fire upwind is about {0} km away to the {1}.",
    "Close windows and doors.",
    "Use an air filter or clean filter if you have one.",
    "Reduce hard outdoor activity, especially for children, older people and people with breathing or heart problems.",
    "Follow local air quality advice.",
    # ----- solar
    "Low Solar Output Forecast",
    "{0}: {1} kWh (limit {2} kWh)",
    "Cloud, short days or snow cover can lower the output of your solar panels below the limit you set.",
    "Plan heavy electricity use for sunnier hours, charge batteries while the sun shines and check the panels for snow or dirt.",
    # ----- misc
    "Open the app for details.",
]

_PLACEHOLDER = re.compile(r"\{(\d)\}")
_PUNCT_SPACE = re.compile(r"([A-Za-z]{1,6})\.$")
_ABBREV = {"st", "ft", "mt", "mr", "mrs", "ms", "dr", "ste", "no", "vs", "approx",
           "gen", "col", "lt", "sgt", "jr", "sr"}
_PART_SEP = " · "
_FIELDS = ("title", "headline", "description", "instruction", "source")
# Cyclone class labels that start a stored alert title ("Tropical Storm Ana").
_CYCLONE_LABELS = (
    "Post-Tropical Cyclone", "Subtropical Depression", "Subtropical Storm",
    "Extratropical Cyclone", "Tropical Depression", "Major Hurricane", "Tropical Storm",
    "Tropical cyclone", "Hurricane", "Disturbance", "Low",
)


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences without breaking "St. Louis" and similar."""
    pieces: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?](?=\s)", text):
        before = _PUNCT_SPACE.search(text[max(0, match.start() - 8):match.start() + 1])
        if before is not None and before.group(1).lower() in _ABBREV:
            continue
        piece = text[start:match.end()].strip()
        if piece:
            pieces.append(piece)
        start = match.end()
        while start < len(text) and text[start].isspace():
            start += 1
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces


@lru_cache(maxsize=16)
def _catalog(lang: str):
    """Return (exact dict, compiled template list) for a language."""
    try:
        module = importlib.import_module(f".alert_lang_{lang}", __package__)
        table = getattr(module, "T", {}) or {}
    except Exception:
        table = {}
    exact: dict[str, str] = {}
    templates: list = []
    if isinstance(table, dict):
        for key, target in table.items():
            if not isinstance(key, str) or not isinstance(target, str):
                continue
            target = target.strip()
            if not target or target == key:
                continue
            if _PLACEHOLDER.search(key):
                pattern, literal = _compile(key)
                templates.append((pattern, target, literal))
            else:
                exact[key] = target
    templates.sort(key=lambda item: -item[2])
    return exact, templates


def _compile(template: str):
    parts = ["^"]
    pos = 0
    literal = 0
    for match in _PLACEHOLDER.finditer(template):
        chunk = template[pos:match.start()]
        parts.append(re.escape(chunk))
        literal += len(chunk)
        parts.append(f"(?P<p{match.group(1)}>.+)")
        pos = match.end()
    tail = template[pos:]
    literal += len(tail)
    parts.append(re.escape(tail))
    parts.append("$")
    return re.compile("".join(parts), re.S), literal


# Words that the app puts into templates as values (flood stages).
_TERMS = {
    "es": {"minor": "menor", "moderate": "moderada", "major": "grave", "action": "acción"},
    "de": {"minor": "gering", "moderate": "mäßig", "major": "schwer", "action": "Vorwarnstufe"},
    "fr": {"minor": "mineure", "moderate": "modérée", "major": "majeure", "action": "vigilance"},
    "pt": {"minor": "menor", "moderate": "moderada", "major": "grave", "action": "ação"},
    "it": {"minor": "minore", "moderate": "moderata", "major": "grave", "action": "allerta"},
    "nl": {"minor": "gering", "moderate": "matig", "major": "ernstig", "action": "waarschuwing"},
    "pl": {"minor": "mniejsze", "moderate": "umiarkowane", "major": "poważne", "action": "ostrzeżenie"},
}


def _render(pattern, target: str, text: str, exact: dict, lang: str):
    match = pattern.match(text)
    if not match:
        return None
    terms = _TERMS.get(lang, {})
    out = target
    for name, value in match.groupdict().items():
        value = value.strip()
        value = exact.get(value) or terms.get(value.lower(), value)
        out = out.replace("{" + name[1:] + "}", value)
    return out


def _lookup(text: str, lang: str):
    exact, templates = _catalog(lang)
    hit = exact.get(text)
    if hit is not None:
        return hit
    for pattern, target, _literal in templates:
        hit = _render(pattern, target, text, exact, lang)
        if hit is not None:
            return hit
    return None


def _segment(text: str, lang: str, depth: int = 0) -> str:
    exact, _templates = _catalog(lang)
    hit = exact.get(text)
    if hit is not None:
        return hit
    if depth >= 3 or len(text) < 2:
        return text
    # Split labels and sentences before templates, so a template never
    # spans a sentence boundary.
    if _PART_SEP in text:
        parts = [_segment(part, lang, depth + 1) for part in text.split(_PART_SEP)]
        return _PART_SEP.join(parts)
    pieces = _split_sentences(text)
    if len(pieces) > 1:
        return " ".join(_segment(piece, lang, depth + 1) for piece in pieces)
    hit = _lookup(text, lang)
    if hit is not None:
        return hit
    # A sentence piece can keep its final punctuation from a composed text.
    if len(text) > 1 and text[-1] in ".!?" and not text[:-1].endswith(" "):
        hit = _lookup(text[:-1], lang)
        if hit is not None:
            return hit + text[-1]
    return text


def localize(text, lang: str | None = None) -> str:
    """Translate app-written alert text for display. Unknown text is kept."""
    if not isinstance(text, str) or not text.strip():
        return text
    code = (lang or i18n.language() or "en").lower()
    if code == "en":
        return text
    stripped = text.strip()
    hit = _segment(stripped, code)
    if hit == stripped:
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return lead + hit + trail


def localized(alert, lang: str | None = None):
    """Return a display copy of a derived Alert with localized text.

    Official alerts and English mode return the original object.
    """
    if alert is None or not getattr(alert, "derived", False):
        return alert
    code = (lang or i18n.language() or "en").lower()
    if code == "en":
        return alert
    changes = {}
    for name in _FIELDS:
        value = getattr(alert, name, "")
        if not isinstance(value, str) or not value.strip():
            continue
        new = localize(value, code)
        if name == "title" and getattr(alert, "category", "") == "hurricane":
            # Stored titles start with a class label: "Tropical Storm Ana".
            for label in _CYCLONE_LABELS:
                if value.startswith(label + " "):
                    translated = localize(label, code)
                    if translated != label:
                        new = translated + value[len(label):]
                    break
        if new != value:
            changes[name] = new
    if not changes:
        return alert
    view = copy.copy(alert)
    for name, value in changes.items():
        try:
            setattr(view, name, value)
        except Exception:
            pass
    return view
