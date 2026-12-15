"""Speak alerts with the built-in Windows voice. No account, no network."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def speak(text: str, rate: int = 0, name: str = "") -> bool:
    """Read text aloud in a hidden PowerShell process.

    The text goes through a UTF-8 file, so quotes and non-English letters are
    safe. Returns False when the platform has no PowerShell.
    """
    text = (text or "").strip()
    if not text or os.name != "nt":
        return False
    try:
        folder = Path(tempfile.gettempdir())
        path = folder / f"wam_voice_{os.getpid()}.txt"
        path.write_text(text[:800], encoding="utf-8")
        rate = max(-5, min(5, int(rate)))
        select = f"$s.SelectVoice({_ps_quote(name)}); " if name else ""
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {rate}; " + select +
            f"$s.Speak([IO.File]::ReadAllText({_ps_quote(str(path))}, "
            "[Text.Encoding]::UTF8));"
        )
        flags = 0x08000000  # CREATE_NO_WINDOW
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        return True
    except Exception:
        return False


def list_voices() -> list[str]:
    """Names of the installed Windows voices. Empty on other systems."""
    if os.name != "nt":
        return []
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() "
        "| ForEach-Object { $_.VoiceInfo.Name }"
    )
    try:
        flags = 0x08000000
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=12, creationflags=flags,
        )
        return [line.strip() for line in (out.stdout or "").splitlines() if line.strip()]
    except Exception:
        return []


def test_line() -> str:
    return ("Weather Alert Monitor. This is a test of the voice alert. "
            "A severe thunderstorm is possible in your area. Stay indoors.")
