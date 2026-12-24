"""Alert sounds: user .mp3 files first, generated fallback tones second.

Playback uses the Windows MCI API, so no extra audio library is needed
and the .exe stays small.
"""
from __future__ import annotations

import array
import ctypes
import math
import random
import struct
import threading
import wave
from pathlib import Path

from . import config

_MCI_ALIAS = "wam_audio"
_lock = threading.Lock()
_playing: str | None = None


def _mci(command: str) -> tuple[int, str]:
    if not hasattr(ctypes, "windll"):
        return 1, "no winmm"
    buf = ctypes.create_unicode_buffer(512)
    code = ctypes.windll.winmm.mciSendStringW(ctypes.c_wchar_p(command), buf, 511, 0)
    return code, buf.value


def _quote(path: Path) -> str:
    return '"' + str(path).replace('"', "'") + '"'


# ---------------------------------------------------------------- playback
class SoundPlayer:
    """Plays one alert sound at a time."""

    def __init__(self, volume: int = 85):
        self.volume = volume
        self._lock = threading.Lock()

    def stop(self) -> None:
        global _playing
        with self._lock:
            _mci(f"stop {_MCI_ALIAS}")
            _mci(f"close {_MCI_ALIAS}")
            _playing = None
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    def play_file(self, path: Path, loop: bool = False, volume: int | None = None) -> bool:
        if not path or not Path(path).exists():
            return False
        self.stop()
        path = Path(path)
        kind = "waveaudio" if path.suffix.lower() == ".wav" else "mpegvideo"
        with self._lock:
            global _playing
            code, err = _mci(f"open {_quote(path)} type {kind} alias {_MCI_ALIAS}")
            if code:
                # retry without a type hint
                code, err = _mci(f"open {_quote(path)} alias {_MCI_ALIAS}")
                if code:
                    return False
            vol = self.volume if volume is None else volume
            try:
                _mci(f"setaudio {_MCI_ALIAS} volume to {max(0, min(1000, int(vol * 10)))}")
            except Exception:
                pass
            cmd = f"play {_MCI_ALIAS} from 0" + (" repeat" if loop else "")
            code, _ = _mci(cmd)
            if code:
                _mci(f"close {_MCI_ALIAS}")
                if path.suffix.lower() == ".wav":
                    # MCI can refuse on some audio drivers: the stdlib player is reliable
                    try:
                        import winsound
                        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
                        if loop:
                            flags |= winsound.SND_LOOP
                        winsound.PlaySound(str(path), flags)
                        _playing = str(path)
                        return True
                    except Exception:
                        return False
                return False
            _playing = str(path)
            return True

    def play(self, key: str, settings=None, loop: bool = False, volume: int | None = None) -> bool:
        path = resolve_sound(key, settings)
        if path is None:
            return False
        if path.suffix.lower() == ".wav" and not Path(path).exists():
            generate_default(key, overwrite=True)
        return self.play_file(path, loop=loop, volume=volume)


_player = SoundPlayer()


def player() -> SoundPlayer:
    return _player


# ---------------------------------------------------------------- resolution
def user_sound_path(key: str, settings) -> Path | None:
    raw = (settings.get(f"sounds.{key}", "") if settings is not None else "") or ""
    if not raw:
        return None
    p = Path(raw)
    return p if p.exists() else None


def fallback_path(key: str) -> Path:
    return config.SOUND_DIR / f"{key}.wav"


def resolve_sound(key: str, settings=None, country: str | None = None) -> Path | None:
    if settings is not None and not settings.get("sound_enabled", True):
        return None
    custom = user_sound_path(key, settings)
    if custom:
        return custom
    override = ""
    if settings is not None:
        override = str(settings.get("tone_override", "") or "").upper()[:2]
    code = override or (country or "") or ((settings.place.get("country_code", "") if settings is not None else ""))
    if (key in config.EMERGENCY_KEYS and settings is not None
            and settings.get("emergency_tone", True)):
        tone = emergency_tone(code)
        if tone is not None:
            return tone
    path = fallback_path(key) if key in config.SOUND_KEYS else config.SOUND_DIR / "generic.wav"
    if not path.exists():
        generate_default(key)
    return path if path.exists() else None


def probe_duration(path: Path) -> int:
    """Length of an audio file in milliseconds, or 0 when Windows cannot play it."""
    if not hasattr(ctypes, "windll"):
        return 1
    path = Path(path)
    if not path.exists():
        return 0
    alias = "wam_probe"
    code, _ = _mci(f"close {alias}")
    code, _ = _mci(f"open {_quote(path)} alias {alias}")
    if code:
        code, _ = _mci(f"open {_quote(path)} type mpegvideo alias {alias}")
    if code:
        return 0
    code, text = _mci(f"status {alias} length")
    _mci(f"close {alias}")
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def import_sound(src: str, key: str) -> Path:
    """Copy and validate a user-chosen audio file, then store it in the app folder."""
    src_path = Path(src)
    ext = src_path.suffix.lower()
    from . import i18n
    if ext not in (".mp3", ".wav"):
        raise ValueError(i18n.t("sound.err_format"))
    if probe_duration(src_path) <= 0:
        raise ValueError(i18n.t("sound.err_decode"))
    target = config.SOUND_DIR / f"user_{key}{ext}"
    target.write_bytes(src_path.read_bytes())
    return target


# ---------------------------------------------------------------- generation
def _write_wav(path: Path, samples: list[float], rate: int = 22050) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = bytearray()
    for s in samples:
        v = int(max(-1.0, min(1.0, s)) * 32000)
        frames += struct.pack("<h", v)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))


def _tone(freq, seconds, rate=22050, amp=0.5, shape="sine", fade=0.02):
    out = []
    n = int(seconds * rate)
    for i in range(n):
        t = i / rate
        if shape == "square":
            base = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
        elif shape == "saw":
            base = 2 * ((freq * t) % 1.0) - 1.0
        else:
            base = math.sin(2 * math.pi * freq * t)
        env = min(1.0, t / fade, (seconds - t) / fade)
        out.append(base * amp * max(0.0, env))
    return out


def _siren(rate=22050):
    """Tornado-style rising and falling siren."""
    out = []
    seconds = 3.2
    n = int(seconds * rate)
    for i in range(n):
        t = i / rate
        cycle = (t * 1.6) % 1.0
        freq = 620 + 520 * (1 - abs(2 * cycle - 1))
        env = min(1.0, t / 0.05, (seconds - t) / 0.15)
        out.append(math.sin(2 * math.pi * freq * t) * 0.55 * max(0.0, env))
    return out


def _rumble(rate=22050):
    """Thunder crack plus low rumble."""
    rnd = random.Random(7)
    out = []
    seconds = 3.0
    n = int(seconds * rate)
    prev = 0.0
    for i in range(n):
        t = i / rate
        white = rnd.uniform(-1, 1)
        prev = prev * 0.985 + white * 0.015
        env = min(1.0, t / 0.01) * math.exp(-t * 0.9)
        crack = white * 0.5 * math.exp(-t * 12)
        rumble = prev * 18 * env
        out.append(max(-1.0, min(1.0, crack + rumble)))
    return out


def _beeps(rate=22050):
    """Urgent three-tone flood warning."""
    out = []
    for freq, dur in ((880, 0.22), (1175, 0.22), (880, 0.22), (1175, 0.34)):
        out.extend(_tone(freq, dur, rate, amp=0.45, shape="square"))
        out.extend([0.0] * int(0.06 * rate))
    return out


def _chime(rate=22050):
    out = []
    out.extend(_tone(660, 0.22, rate, amp=0.4))
    out.extend(_tone(990, 0.32, rate, amp=0.35))
    return out


# ---------------------------------------------------------------- emergency tones
def _alert_chime(rate=22050, notes=((988.0, 0.42), (740.0, 0.42), (587.0, 0.62)), amp=0.5):
    out = []
    for freq, dur in notes:
        out.extend(_tone(freq, dur, rate, amp=amp))
    return out


def _gap(rate, seconds):
    return [0.0] * int(seconds * rate)


def _sweep(rate, seconds, f0, f1, amp=0.45, shape="sine"):
    """A tone that glides from f0 to f1 (a siren wail)."""
    out = []
    n = max(1, int(seconds * rate))
    phase = 0.0
    for i in range(n):
        t = i / rate
        freq = f0 + (f1 - f0) * (i / (n - 1))
        phase += 2 * math.pi * freq / rate
        base = math.sin(phase)
        if shape == "square":
            base = 1.0 if base >= 0 else -1.0
        env = min(1.0, t / 0.05, (seconds - t) / 0.08)
        out.append(base * amp * max(0.0, env))
    return out


# ---- patterns (each region gets a distinct rhythm, not one shared tone) ----
def _style_eas(rate):
    # United States EAS/WEA attention signal (47 CFR 11.31): 853 Hz and 960 Hz
    # sounded together for eight seconds. The 107 Hz beat gives the familiar buzz.
    seconds = 8.0
    n = int(seconds * rate)
    out = []
    for i in range(n):
        t = i / rate
        value = (math.sin(2 * math.pi * 853.0 * t)
                 + math.sin(2 * math.pi * 960.0 * t)) * 0.225
        env = min(1.0, t / 0.02, (seconds - t) / 0.02)
        out.append(value * max(0.0, env))
    return out


def _style_japan(rate):
    return _alert_chime(rate, ((1046.0, 0.50), (784.0, 0.50), (523.0, 0.72)))


def _style_sews(rate):
    out = []
    for _ in range(3):
        out += _sweep(rate, 0.55, 500, 1000)
        out += _gap(rate, 0.15)
    return out


def _style_german(rate):
    return _sweep(rate, 1.4, 300, 1100) + _gap(rate, 0.10) + _sweep(rate, 1.4, 1100, 320)


def _style_britain(rate):
    out = []
    for _ in range(2):
        out += _sweep(rate, 0.55, 600, 1050)
        out += _sweep(rate, 0.55, 1050, 600)
        out += _gap(rate, 0.12)
    return out


def _style_hilo(rate):
    out = []
    for i in range(12):
        out += _tone(960 if i % 2 == 0 else 770, 0.15, rate, amp=0.42, shape="square")
    return out


def _style_french(rate):
    out = []
    for _ in range(2):
        out += _sweep(rate, 0.65, 420, 900)
        out += _sweep(rate, 0.65, 900, 420)
    return out


def _style_nordic(rate):
    out = []
    for _ in range(3):
        out += _sweep(rate, 0.85, 480, 900)
        out += _gap(rate, 0.35)
    return out


def _style_airraid(rate):
    return (_tone(500, 0.9, rate, amp=0.42) + _sweep(rate, 0.9, 500, 950)
            + _sweep(rate, 0.9, 950, 500) + _tone(500, 0.7, rate, amp=0.42))


def _style_med(rate):
    out = []
    for _ in range(3):
        out += _tone(650, 0.32, rate, amp=0.45)
        out += _tone(850, 0.32, rate, amp=0.45)
    return out


def _style_asia(rate):
    out = []
    for freq in (700, 820, 950, 820):
        out += _tone(freq, 0.20, rate, amp=0.5)
        out += _gap(rate, 0.08)
    return out


def _style_latam(rate):
    out = []
    for i in range(14):
        out += _tone(900 if i % 2 == 0 else 680, 0.12, rate, amp=0.42, shape="square")
    return out


def _style_mena(rate):
    return (_tone(700, 0.75, rate, amp=0.45) + _gap(rate, 0.15)
            + _tone(950, 0.75, rate, amp=0.45))


def _style_africa(rate):
    # deep drum-like double pulse, then one high note
    out = []
    for _ in range(2):
        out += _sweep(rate, 0.32, 290, 520, amp=0.55)
        out += _gap(rate, 0.10)
    out += _tone(900, 0.45, rate, amp=0.45)
    return out


def _style_south_asia(rate):
    out = _sweep(rate, 1.2, 480, 1000)
    for _ in range(3):
        out += _tone(1100, 0.14, rate, amp=0.5)
        out += _gap(rate, 0.10)
    return out


def _style_seasia(rate):
    out = []
    for freq in (880, 880, 660, 990):
        out += _tone(freq, 0.24, rate, amp=0.5)
        out += _gap(rate, 0.06)
    return out


def _style_pacific(rate):
    out = []
    for freq in (523, 659, 784, 1046):
        out += _tone(freq, 0.22, rate, amp=0.45)
        out += _gap(rate, 0.04)
    return out


def _style_default(rate):
    out = []
    for freq in (620, 780, 940):
        out += _tone(freq, 0.30, rate, amp=0.5)
        out += _gap(rate, 0.08)
    return out


# key -> (builder, label shown in the UI)
EMERGENCY_STYLES = {
    "eas": (_style_eas, "EAS attention signal (853+960 Hz, 8 s)"),
    "japan": (_style_japan, "descending chime"),
    "sews": (_style_sews, "three rising wails"),
    "britain": (_style_britain, "double siren"),
    "hilo": (_style_hilo, "fast hi-lo"),
    "german": (_style_german, "long siren wail"),
    "french": (_style_french, "double wail"),
    "nordic": (_style_nordic, "three siren pulses"),
    "airraid": (_style_airraid, "air-raid siren"),
    "med": (_style_med, "short two-tone"),
    "asia": (_style_asia, "four-note rise"),
    "latam": (_style_latam, "fast warble"),
    "mena": (_style_mena, "long tone pair"),
    "africa": (_style_africa, "low double pulse"),
    "south_asia": (_style_south_asia, "wail and three beeps"),
    "seasia": (_style_seasia, "four-note echo"),
    "pacific": (_style_pacific, "rising arpeggio"),
    "default": (_style_default, "three rising notes"),
}

# style -> country codes
EMERGENCY_REGIONS = {
    "eas": {"US", "CA", "PR", "GU", "VI", "AS", "MP"},
    "japan": {"JP"},
    "sews": {"AU", "NZ"},
    "britain": {"GB", "IE"},
    "hilo": {"NL"},
    "german": {"DE", "AT", "CH", "LI"},
    "french": {"FR", "MC", "LU", "BE"},
    "nordic": {"SE", "NO", "DK", "FI", "IS", "EE", "LV", "LT", "GL", "FO", "AX"},
    "airraid": {"RU", "UA", "BY", "PL", "CZ", "SK", "HU", "RO", "BG", "MD",
                "RS", "HR", "SI", "BA", "MK", "AL", "ME", "XK", "GE", "AM", "AZ",
                "KZ", "UZ", "KG", "TJ", "TM", "AF"},
    "med": {"IT", "ES", "PT", "GR", "CY", "MT", "TR"},
    "asia": {"CN", "HK", "MO", "TW", "KR", "KP", "MN"},
    "south_asia": {"IN", "PK", "BD", "LK", "NP", "BT", "MV"},
    "seasia": {"ID", "PH", "VN", "TH", "MY", "SG", "MM", "KH", "LA", "BN", "TL"},
    "pacific": {"FJ", "PG", "WS", "TO", "VU", "SB", "NC", "PF", "PW", "FM", "MH",
                "KI", "TV", "NR", "CK", "NU"},
    "latam": {"BR", "AR", "CL", "CO", "PE", "VE", "EC", "BO", "PY", "UY", "MX",
              "GT", "HN", "SV", "NI", "CR", "PA", "CU", "DO", "HT", "JM", "TT",
              "BS", "BB", "BZ", "GD", "LC", "VC", "AG", "DM", "KN", "SR", "GY"},
    "mena": {"SA", "AE", "QA", "KW", "BH", "OM", "EG", "JO", "LB", "SY", "IQ",
             "IR", "IL", "PS", "MA", "DZ", "TN", "LY", "YE", "SD", "SS", "MR",
             "SO", "DJ", "ER", "KM"},
    "africa": {"ZA", "NG", "KE", "GH", "TZ", "UG", "ET", "SN", "CI", "CM", "ZW",
               "ZM", "MZ", "AO", "BW", "NA", "RW", "MU", "SC", "MG", "SZ", "LS",
               "MW", "BJ", "BF", "BI", "CV", "CF", "TD", "CG", "CD", "GQ", "GA",
               "GM", "GN", "GW", "LR", "ML", "NE", "SL", "TG", "ST", "RE", "YT"},
}


TONE_SAMPLES = {
    "eas": "US", "japan": "JP", "sews": "AU", "britain": "GB", "hilo": "NL",
    "german": "DE", "french": "FR", "nordic": "SE", "airraid": "PL",
    "med": "IT", "asia": "CN", "south_asia": "IN", "seasia": "TH",
    "pacific": "FJ", "latam": "BR", "mena": "SA", "africa": "ZA",
    "default": "XX",
}


def tone_options() -> list[dict]:
    """Every built-in tone with a sample country code for the picker."""
    out = []
    for style in EMERGENCY_STYLES:
        code = TONE_SAMPLES.get(style, "XX")
        out.append({"style": style, "code": code, "label": style_label(style)})
    return out


def effective_tone_country(settings) -> str:
    override = str(settings.get("tone_override", "") or "").upper()[:2]
    if override:
        return override
    return (settings.place.get("country_code", "") or "").upper()


def style_for(country: str | None) -> str:
    code = (country or "").upper()[:2]
    for key, codes in EMERGENCY_REGIONS.items():
        if code in codes:
            return key
    return "default"


def style_label(style: str) -> str:
    """Translated display label for one built-in tone style."""
    from . import i18n
    return i18n.t(f"tone.style_{style}") if style in EMERGENCY_STYLES else str(style)


def tone_style(country: str | None) -> str:
    """Human label for the tone that this country uses."""
    return style_label(style_for(country))


def _emergency_pattern(country: str | None):
    return EMERGENCY_STYLES[style_for(country)][0]


def _clear_old_tones():
    """Remove tone files from older builds so every app version sounds the same."""
    try:
        for old in config.SOUND_DIR.glob("emergency_*.wav"):
            if "_r4" not in old.name:
                old.unlink(missing_ok=True)
    except OSError:
        pass


def _tone_ok(path: Path, min_ms: int = 400) -> bool:
    """Reject a cached file that is truncated, not a WAV, or silent."""
    try:
        if path.stat().st_size < 2048:
            return False
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 1
            if frames * 1000 / rate < min_ms:
                return False
            data = wf.readframes(min(frames, rate * 10))
        if not data:
            return False
        peak = max(abs(v) for v in array.array("h", data[: len(data) // 2 * 2]))
        return peak > 800
    except (OSError, wave.Error, EOFError):
        return False


def emergency_tone(country: str | None) -> Path | None:
    """Built-in emergency tone for a country. Generated once, then cached."""
    code = (country or "XX").upper()[:2]
    if not code.isalpha():
        code = "XX"
    style = style_for(code)
    path = config.SOUND_DIR / f"emergency_{code}_{style}_r4.wav"
    try:
        _clear_old_tones()
        for old in config.SOUND_DIR.glob(f"emergency_{code}_*.wav"):
            if old != path:
                old.unlink(missing_ok=True)
        if path.exists() and _tone_ok(path):
            return path
        if path.exists():
            path.unlink(missing_ok=True)
        samples = _emergency_pattern(code)(22050)
        _write_wav(path, samples)
        if not _tone_ok(path):
            path.unlink(missing_ok=True)
            return None
        return path
    except OSError:
        return None


def generate_default(key: str, overwrite: bool = False) -> Path | None:
    path = config.SOUND_DIR / f"{key}.wav"
    if path.exists() and not overwrite:
        return path
    try:
        if key == "tornado":
            samples = _siren()
        elif key == "thunderstorm":
            samples = _rumble()
        elif key == "flood":
            samples = _beeps()
        elif key == "tsunami":
            samples = _alert_chime()
        else:
            samples = _chime()
        _write_wav(path, samples)
        return path
    except OSError:
        return None


def ensure_defaults() -> None:
    for key in (*config.SOUND_KEYS, "generic"):
        generate_default(key)


def sound_status(settings) -> dict:
    status = {}
    for key in config.SOUND_KEYS:
        custom = user_sound_path(key, settings)
        status[key] = {"custom": bool(custom), "path": str(custom) if custom else str(fallback_path(key))}
    return status
