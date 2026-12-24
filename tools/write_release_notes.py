"""Write the GitHub release notes for a version tag.

Reads the matching version section from CHANGELOG.md and adds the trailer,
logo, install steps, the exe size and SHA-256, the asset list and the license.

Run with: python tools/write_release_notes.py --tag v1.3.4 --output release-notes.md
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAILER_URL = "https://youtu.be/ok2LnOS86Jk"
THUMB_URL = "https://i.ytimg.com/vi/ok2LnOS86Jk/maxresdefault.jpg"
LOGO_URL = "https://raw.githubusercontent.com/MeltdownCore/weather-alert-monitor/main/assets/logo.png"
CHANGELOG_URL = "https://github.com/MeltdownCore/weather-alert-monitor/blob/main/CHANGELOG.md"
LICENCE_URL = "https://github.com/MeltdownCore/weather-alert-monitor/blob/main/LICENCE.txt"
EXE_NAME = "WeatherAlertMonitor.exe"


def changelog_section(changelog: str, version: str) -> str:
    """Return the changelog section for one version, or an empty string."""
    text = str(changelog or "").replace("\r\n", "\n").replace("\r", "\n")
    pattern = re.compile(rf"^## {re.escape(version)} - [^\n]*\n.*?(?=^## |\Z)", re.M | re.S)
    match = pattern.search(text)
    if not match:
        return ""
    section = match.group(0).strip()
    return re.sub(rf"^## {re.escape(version)} - [^\n]*",
                  f"## What is new in {version}", section, count=1, flags=re.M)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_notes(version: str, changelog: str, exe_size: int, exe_sha256: str) -> str:
    """Build the Markdown body for a release."""
    section = changelog_section(changelog, version)
    if not section:
        section = "See CHANGELOG.md for the changes in this version."
    lines = [
        "## Watch the trailer",
        "",
        f"[![Watch the Weather Alert Monitor trailer on YouTube]({THUMB_URL})]({TRAILER_URL})",
        "",
        f"[Watch the trailer on YouTube]({TRAILER_URL})",
        "",
        f'<p align="center"><img src="{LOGO_URL}" width="96" alt="Weather Alert Monitor icon"></p>',
        "",
        section,
        "",
        "## Install",
        "",
        f"Download `{EXE_NAME}` below and run it. Windows 10 or 11, 64-bit.",
        "",
        "To install with **Settings > Windows and app > Updates**, right-click the tray icon "
        "and select **Quit** first so the old exe can be replaced. The new version starts "
        "with your places and settings.",
        "",
        "The exe is unsigned and does not use UPX compression, so SmartScreen or some "
        "antivirus tools may show a warning. If an antivirus tool flags the file and its "
        "SHA-256 matches the value below, the alert is a false positive: submit the exe "
        "to Microsoft as a false positive and see the README for the steps. SHA-256 "
        "verification detects a changed download, but it does not prove who built the "
        "file.",
        "",
        f"SHA-256 of `{EXE_NAME}` ({int(exe_size):,} bytes):",
        "",
        f"`{exe_sha256}`",
        "",
        "Assets in this release:",
        "",
        f"- `{EXE_NAME}` - the app",
        "- `SHA256SUMS.txt` - the checksum used by the in-app updater",
        "- `LICENCE.txt` - the license",
        f"- `WeatherAlertMonitor-{version}-screenshots.zip` - app screenshots",
        "",
        "## License",
        "",
        "Weather Alert Monitor is licensed under the "
        f"[Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International License]({LICENCE_URL}) "
        "(CC BY-NC-ND 4.0).",
        "",
        "- **Personal use is free.** Use it yourself, at home or at work.",
        "- **No commercial use.** You may not sell the app or make money from it.",
        "- **No changed versions.** You may not share a modified copy.",
        "- **Credit the author.** Keep the name MeltdownCore with any copy you share.",
        "",
        f"Change log: {CHANGELOG_URL}",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", required=True, help="version tag, for example v1.3.4")
    parser.add_argument("--output", required=True, help="Markdown file to write")
    parser.add_argument("--exe", default=str(ROOT / "dist" / EXE_NAME),
                        help="built exe used for the size and SHA-256")
    parser.add_argument("--changelog", default=str(ROOT / "CHANGELOG.md"),
                        help="changelog with the version section")
    args = parser.parse_args(argv)
    version = str(args.tag).strip().lstrip("vV")
    exe = Path(args.exe)
    changelog_path = Path(args.changelog)
    if not version:
        print("missing version tag", file=sys.stderr)
        return 1
    if not exe.is_file():
        print(f"built exe not found: {exe}", file=sys.stderr)
        return 1
    if not changelog_path.is_file():
        print(f"changelog not found: {changelog_path}", file=sys.stderr)
        return 1
    notes = build_notes(version, changelog_path.read_text(encoding="utf-8"),
                        exe.stat().st_size, sha256_file(exe))
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(notes, encoding="utf-8", newline="\n")
    print(f"Wrote {out} for {version} ({len(notes)} characters)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
