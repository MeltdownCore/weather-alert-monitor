"""Checks for the regional emergency tones."""
import math
import pathlib
import struct
import sys
import wave

sys.path.insert(0, ".")

from weather_monitor import config, sounds

FAILS = []


def check(name, ok, detail=""):
    print(("OK   " if ok else "FAIL ") + name + ((" -> " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


def stats(path):
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        data = wf.readframes(min(frames, rate))
    vals = struct.unpack("<%dh" % (len(data) // 2), data)
    cross = sum(1 for a, b in zip(vals, vals[1:]) if (a < 0) != (b < 0))
    peak = max((abs(v) for v in vals), default=0)
    return frames * 1000 / rate, peak, cross


# map sanity
seen = {}
for style, codes in sounds.EMERGENCY_REGIONS.items():
    for code in codes:
        if code in seen:
            check(f"duplicate {code}", False, f"{seen[code]} and {style}")
        seen[code] = style
check("no duplicate country", len(seen) == sum(len(v) for v in sounds.EMERGENCY_REGIONS.values()),
      len(seen))
check("coverage", len(seen) >= 170, f"{len(seen)} codes, {len(sounds.EMERGENCY_STYLES)} styles")

# every style produces a real, distinct sound
signatures = {}
for style in sounds.EMERGENCY_STYLES:
    code = next((c for c, s in seen.items() if s == style), "XX")
    path = sounds.emergency_tone(code)
    ms, peak, cross = stats(path)
    signatures[style] = (round(ms / 50), cross // 20)
    check(f"style {style}", 500 <= ms <= 9000 and peak > 8000,
          f"{ms:.0f} ms peak {peak} zcr {cross}")
dup = [k for k, v in signatures.items() if list(signatures.values()).count(v) > 1]
check("styles sound different", not dup, dup)

# a damaged cached tone is repaired
code = "ES"
style = sounds.style_for(code)
bad = config.SOUND_DIR / f"emergency_{code}_{style}.wav"
bad.write_bytes(b"RIFF")
repaired = sounds.emergency_tone(code)
check("truncated cache repaired", repaired is not None and repaired.stat().st_size > 2048,
      repaired.stat().st_size if repaired else None)

# US: the 853 Hz and 960 Hz tones must sound at the same time for 8 seconds
us = sounds.emergency_tone("US")
with wave.open(str(us), "rb") as wf:
    us_rate = wf.getframerate()
    head = wf.readframes(us_rate * 2)
us_vals = struct.unpack("<%dh" % (len(head) // 2), head)


def magnitude(freq):
    re = im = 0.0
    for i, v in enumerate(us_vals):
        a = 2 * math.pi * freq * i / us_rate
        re += v * math.cos(a)
        im += v * math.sin(a)
    return math.hypot(re, im) / max(1, len(us_vals))


m853, m960 = magnitude(853.0), magnitude(960.0)
check("US 853 and 960 together", m853 > 2000 and m960 > 2000, f"853={m853:.0f} 960={m960:.0f}")
check("US is 8 s", abs(sounds.probe_duration(us) - 8000) <= 100, sounds.probe_duration(us))

# a silent file with a valid header is rejected
silent = config.SOUND_DIR / f"emergency_IT_{sounds.style_for('IT')}_r4.wav"
with wave.open(str(silent), "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(22050)
    wf.writeframes(b"\x00\x00" * 22050 * 2)
rebuilt = sounds.emergency_tone("IT")
ms, peak, _ = stats(rebuilt)
check("silent cache rejected", peak > 8000, f"{ms:.0f} ms peak {peak}")

# stale files from older builds are removed even when the current tone exists
old1 = config.SOUND_DIR / "emergency_DE.wav"
old2 = config.SOUND_DIR / "emergency_DE_v2.wav"
old1.write_bytes(b"x")
old2.write_bytes(b"x")
sounds.emergency_tone("DE")
check("old cache removed", not old1.exists() and not old2.exists())

# every mapped country has a readable tone
missing = [c for c in seen if sounds.emergency_tone(c) is None]
check("all mapped tones build", not missing, missing[:5])

# leave only a few tones on disk (the app builds them on demand)
for extra in config.SOUND_DIR.glob("emergency_*.wav"):
    if not extra.name.startswith(("emergency_US", "emergency_DE", "emergency_JP")):
        extra.unlink(missing_ok=True)

print("\nFAILED:" if FAILS else "\nALL CHECKS PASSED", ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
