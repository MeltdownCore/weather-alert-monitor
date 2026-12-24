"""Check that the built exe bundles the modules imported by name at runtime.

Run after a build: python tools/check_bundle.py [dist/WeatherAlertMonitor.exe]

Checks:
  * winrt runtime pyd and the projection tables (native toasts)
  * the 7 weather_monitor.alert_lang_* catalogs (loaded with importlib)
  * weather_monitor.crash, alert_text, i18n_extra and toasts code modules
"""
import os
import sys
import tempfile

from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader

LANGS = ("es", "de", "fr", "pt", "it", "nl", "pl")


def check(exe: str) -> list[str]:
    errors: list[str] = []
    if not os.path.exists(exe):
        return [f"{exe} not found"]
    arc = CArchiveReader(exe)
    toc = list(arc.toc.keys())
    for name in toc:
        if "winrt" in name.lower() and name.lower().endswith(".pyd"):
            break
    else:
        errors.append("winrt runtime pyd is not in the exe")
    tables = [n for n in toc if n.lower().endswith(".pywinrt")]
    for expected in ("ui\\notifications", "data\\xml\\dom", "foundation\\collections",
                     "foundation\\_table", "storage\\streams"):
        if not any(expected in n.lower() for n in tables):
            errors.append(f"winrt table missing: {expected}")
    pyz_names = [n for n in toc if n.endswith(".pyz")]
    if not pyz_names:
        return errors + ["PYZ archive not found in the exe"]
    tmp = tempfile.mkdtemp(prefix="wam-bundle-")
    pyz_path = os.path.join(tmp, "app.pyz")
    with open(pyz_path, "wb") as handle:
        handle.write(arc.extract(pyz_names[0]))
    names = set(ZlibArchiveReader(pyz_path).toc.keys())
    for code in LANGS:
        module = f"weather_monitor.alert_lang_{code}"
        if module not in names:
            errors.append(f"missing module {module}")
    for module in ("weather_monitor.crash", "weather_monitor.alert_text",
                   "weather_monitor.i18n_extra", "weather_monitor.toasts",
                   "weather_monitor.official"):
        if module not in names:
            errors.append(f"missing module {module}")
    return errors


def main() -> int:
    exe = sys.argv[1] if len(sys.argv) > 1 else "dist/WeatherAlertMonitor.exe"
    errors = check(exe)
    if errors:
        print(f"[FAIL] bundle check for {exe}:")
        for error in errors:
            print("   -", error)
        return 1
    print(f"[OK] bundle check: {exe} has winrt, 7 alert catalogs and the runtime modules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
