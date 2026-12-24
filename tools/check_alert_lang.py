"""Validate one alert text catalog file: python tools/check_alert_lang.py es

Checks that weather_monitor/alert_lang_<code>.py has a T dict with every
English key from alert_text.EN_KEYS, no unknown keys, a non-empty translation
that is not identical to English, and the same {0} placeholders as the key.
"""
import importlib
import re
import sys

sys.path.insert(0, ".")
from weather_monitor import alert_text  # noqa: E402

PLACEHOLDER = re.compile(r"\{(\d)\}")


def check(code: str) -> list[str]:
    errors: list[str] = []
    try:
        module = importlib.import_module(f"weather_monitor.alert_lang_{code}")
    except Exception as exc:  # noqa: BLE001
        return [f"cannot import alert_lang_{code}: {exc}"]
    table = getattr(module, "T", None)
    if not isinstance(table, dict):
        return [f"alert_lang_{code}.T is missing or not a dict"]
    expected = list(alert_text.EN_KEYS)
    missing = [k for k in expected if k not in table]
    extra = [k for k in table if k not in set(expected)]
    if missing:
        errors.append(f"{len(missing)} missing keys, e.g. {missing[:3]}")
    if extra:
        errors.append(f"{len(extra)} unknown keys, e.g. {extra[:3]}")
    dupes = len(expected) != len(set(expected))
    if dupes:
        errors.append("EN_KEYS has duplicate entries")
    for key in expected:
        if key not in table:
            continue
        value = table[key]
        if not isinstance(value, str) or not value.strip():
            errors.append(f"empty translation: {key!r}")
            continue
        if value.strip() == key.strip():
            errors.append(f"still English: {key!r}")
            continue
        want = sorted(set(PLACEHOLDER.findall(key)))
        got = sorted(set(PLACEHOLDER.findall(value)))
        if want != got:
            errors.append(f"placeholders {want} != {got}: {key!r}")
        for leftover in re.findall(r"\{[^}]*\}", value):
            if not PLACEHOLDER.fullmatch(leftover):
                errors.append(f"bad brace {leftover!r} in {key!r}")
    return errors


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    bad = 0
    for code in sys.argv[1:]:
        errors = check(code)
        if errors:
            bad += 1
            print(f"[FAIL] {code}: {len(errors)} problem(s)")
            for err in errors[:40]:
                print("   -", err)
        else:
            print(f"[OK] {code}: {len(alert_text.EN_KEYS)} keys valid")
    sys.exit(1 if bad else 0)
