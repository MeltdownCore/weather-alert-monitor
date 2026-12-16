"""Update check and in-app install.

The app reads the latest public GitHub release and can install its exe:
download to the data folder, check the Windows file version, then a small
helper copy of the new exe waits for the old app to exit, replaces the old
file and starts the new version. Settings live in the data folder, so they
stay.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import config
from .api import NetworkError, get_json

UPDATE_DIR = config.DATA_DIR / "updates"
_CHUNK = 1 << 16
_LOG = config.LOG_DIR / "update.log"


class UpdateError(Exception):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(text or ""))
    return tuple(int(p) for p in parts[:4]) or (0,)


def is_newer(remote: str, local: str = config.VERSION) -> bool:
    a, b = parse_version(remote), parse_version(local)
    size = max(len(a), len(b))
    a = a + (0,) * (size - len(a))
    b = b + (0,) * (size - len(b))
    return a > b


def latest_release() -> dict | None:
    if not config.GITHUB_OWNER or not config.GITHUB_REPO:
        return None
    url = f"https://api.github.com/repos/{config.GITHUB_OWNER}/{config.GITHUB_REPO}/releases/latest"
    try:
        data = get_json(url, timeout=15, retries=1)
    except NetworkError:
        return None
    if not isinstance(data, dict) or not data.get("tag_name"):
        return None
    assets = []
    for item in data.get("assets") or []:
        if isinstance(item, dict) and item.get("browser_download_url"):
            assets.append({"name": item.get("name") or "", "url": item["browser_download_url"],
                           "size": item.get("size") or 0})
    return {
        "version": str(data.get("tag_name") or "").lstrip("vV"),
        "name": data.get("name") or "",
        "url": data.get("html_url") or config.GITHUB_URL,
        "published": data.get("published_at") or "",
        "assets": assets,
    }


def check() -> dict:
    """Return a small result for the Settings note."""
    release = latest_release()
    if release is None:
        return {"ok": False, "newer": False, "version": config.VERSION, "url": config.GITHUB_URL}
    return {"ok": True, "newer": is_newer(release["version"]), "release": release,
            "version": release["version"], "url": release["url"]}


# ------------------------------------------------------------------ install
def pick_installer(release: dict) -> dict | None:
    """Pick the app exe from a release. The screenshots zip is ignored."""
    assets = release.get("assets") or []
    for item in assets:
        if str(item.get("name") or "").lower() == "weatheralertmonitor.exe":
            return item
    for item in assets:
        name = str(item.get("name") or "").lower()
        if name.endswith(".exe") and "weather" in name:
            return item
    return None


def pick_checksum(release: dict) -> dict | None:
    """Pick the published SHA-256 list from a release."""
    for item in release.get("assets") or []:
        name = str(item.get("name") or "").lower()
        if name in ("sha256sums.txt", "sha256sums", "checksums.txt"):
            return item
    return None


def parse_checksums(text: str) -> dict[str, str]:
    """Parse lines like '<sha256>  WeatherAlertMonitor.exe'."""
    out: dict[str, str] = {}
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace(" *", "  ").split()
        if len(parts) < 2:
            continue
        digest, name = parts[0].lower(), " ".join(parts[1:]).lstrip("./")
        if re.fullmatch(r"[0-9a-f]{64}", digest):
            out[name.lower()] = digest
    return out


def fetch_checksum(release: dict, filename: str = "WeatherAlertMonitor.exe") -> str:
    """Download and read the published SHA-256 for the installer."""
    asset = pick_checksum(release or {})
    if asset is None:
        raise UpdateError("this release has no SHA256SUMS.txt file")
    dest = UPDATE_DIR / "SHA256SUMS.txt"
    try:
        path = download_asset(asset, dest)
        values = parse_checksums(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, UpdateError) as exc:
        raise UpdateError(f"could not read the release checksum: {exc}") from exc
    finally:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
    wanted = str(filename or "WeatherAlertMonitor.exe").lower()
    for name, digest in values.items():
        if name == wanted:
            return digest
    raise UpdateError("the release checksum has no entry for WeatherAlertMonitor.exe")


def _trusted_asset_url(url: str) -> bool:
    """Only accept a download from this repository's release pages."""
    if not config.GITHUB_OWNER or not config.GITHUB_REPO:
        return False
    parsed = urlparse(str(url or ""))
    prefix = f"/{config.GITHUB_OWNER}/{config.GITHUB_REPO}/releases/download/"
    return (parsed.scheme == "https" and (parsed.hostname or "").lower() == "github.com"
            and parsed.path.startswith(prefix))


def _download_file(url: str, dest: Path, progress=None, timeout: int = 60) -> Path:
    """Stream a file to dest, with a .part file until it is complete."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    done = total = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, part.open("wb") as fh:
            total = int(response.headers.get("Content-Length") or 0)
            while True:
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpdateError(str(getattr(exc, "reason", exc))) from exc
    if total and done != total:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpdateError("the download stopped early")
    os.replace(part, dest)
    return dest


def download_asset(asset: dict, dest: Path, progress=None) -> Path:
    url = str(asset.get("url") or "")
    if not _trusted_asset_url(url):
        raise UpdateError("untrusted download address")
    path = _download_file(url, dest, progress)
    expected = int(asset.get("size") or 0)
    if expected and path.stat().st_size != expected:
        try:
            path.unlink()
        except OSError:
            pass
        raise UpdateError("the file size does not match the release")
    return path


def file_version(path: str | Path) -> str:
    """Windows FileVersion of an exe, for example 1.2.4.0. Empty on failure."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        class FixedFileInfo(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD), ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD), ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD), ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD), ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD), ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD), ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                            wintypes.DWORD, ctypes.c_void_p]
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
        ver.VerQueryValueW.restype = wintypes.BOOL

        name = os.path.abspath(str(path))
        size = ver.GetFileVersionInfoSizeW(name, None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        block = ctypes.cast(buf, ctypes.c_void_p)
        if not ver.GetFileVersionInfoW(name, 0, size, block):
            return ""
        pointer = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ver.VerQueryValueW(block, "\\", ctypes.byref(pointer), ctypes.byref(length)):
            return ""
        info = ctypes.cast(pointer, ctypes.POINTER(FixedFileInfo)).contents
        ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return ""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_exe(path: Path, version: str, expected_size: int = 0,
               expected_sha256: str = "") -> tuple[bool, str]:
    """Check the file, version, size and (when given) the published SHA-256."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, str(exc)
    if expected_size and size != int(expected_size):
        return False, "the file size does not match the release"
    if size < 1_000_000:
        return False, "the file is too small"
    try:
        with path.open("rb") as fh:
            if fh.read(2) != b"MZ":
                return False, "the file is not a Windows program"
    except OSError as exc:
        return False, str(exc)
    found = file_version(path)
    if not found:
        return False, "the file has no version information"
    if parse_version(found)[:3] != parse_version(version)[:3]:
        return False, f"the file is version {found}"
    if expected_sha256:
        try:
            actual = file_sha256(path)
        except OSError as exc:
            return False, str(exc)
        if actual.lower() != str(expected_sha256).strip().lower():
            return False, "the file checksum does not match the release"
    return True, found


def exe_path() -> Path | None:
    """Path of the running exe, or None when the app runs from source."""
    if not config.is_frozen():
        return None
    try:
        return Path(sys.executable).resolve()
    except OSError:
        return None


def can_replace(target: Path) -> bool:
    """True when the folder of the target lets the app write the new file."""
    try:
        probe = target.with_name(target.name + ".write-test")
        probe.write_bytes(b"x")
        probe.unlink()
        return True
    except OSError:
        return False


def start_apply(downloaded: Path, target: Path | None = None) -> None:
    """Start the new exe in helper mode. It waits, replaces and starts the app."""
    target = Path(target or exe_path() or "")
    downloaded = Path(downloaded)
    if not downloaded.is_file():
        raise UpdateError("the new file is missing")
    subprocess.Popen(
        [str(downloaded), "--apply-update", str(target)],
        cwd=str(downloaded.parent), close_fds=True,
        creationflags=(getattr(subprocess, "DETACHED_PROCESS", 0)
                       | getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )


def _log(text: str) -> None:
    try:
        _LOG.parent.mkdir(parents=True, exist_ok=True)
        with _LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass


def log_event(text: str) -> None:
    """Write a line to logs/update.log."""
    _log(str(text))


def apply_helper(target: Path, start: bool = True, source: Path | None = None,
                 timeout: float = 120.0) -> int:
    """Wait for the old app to exit, replace its exe and start it again.

    Runs in the downloaded copy, so the target file is not in use by it.
    """
    target = Path(target)
    source = Path(source or sys.executable)
    _log(f"apply start: {source} -> {target}")
    if not target.parent.is_dir():
        _log(f"apply failed: missing folder {target.parent}")
        return 1
    temp = target.with_name(target.name + ".new")
    try:
        shutil.copy2(source, temp)
    except OSError as exc:
        _log(f"apply failed: copy {exc}")
        if start and target.is_file():
            _start(target)
        return 1
    backup = target.with_name(target.name + ".old")
    try:
        if target.is_file():
            shutil.copy2(target, backup)
        else:
            backup = None
    except OSError:
        backup = None
    deadline = time.time() + max(5.0, float(timeout))
    last = ""
    while True:
        try:
            os.replace(temp, target)
            break
        except OSError as exc:
            last = str(exc)
            if time.time() >= deadline:
                _log(f"apply failed: replace {last}")
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
                if backup is not None:
                    try:
                        backup.unlink(missing_ok=True)
                    except OSError:
                        pass
                if start:
                    _start(target)
                return 1
            time.sleep(0.35)
    _log(f"apply done: {target}")
    if start and not _start(target):
        if backup is not None and backup.is_file():
            try:
                os.replace(backup, target)
                _start(target)
                _log("restored the old exe")
            except OSError as exc:
                _log(f"restore failed: {exc}")
    return 0


def _start(target: Path) -> bool:
    try:
        subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        return True
    except OSError as exc:
        _log(f"start failed: {exc}")
        return False


def cleanup_old_copy() -> None:
    """Remove app.exe.old after the new version has started."""
    path = exe_path()
    if path is None:
        return
    try:
        path.with_name(path.name + ".old").unlink(missing_ok=True)
    except OSError:
        pass


def cleanup_update_dir(folder: Path | None = None) -> None:
    """Remove old downloads. The copy that is running now is left alone."""
    folder = Path(folder or UPDATE_DIR)
    try:
        files = (list(folder.glob("*.exe")) + list(folder.glob("*.part"))
                 + list(folder.glob("SHA256SUMS*")))
    except OSError:
        return
    running = Path(sys.executable).resolve() if config.is_frozen() else None
    for item in files:
        try:
            if running is not None and item.resolve() == running:
                continue
            item.unlink()
        except OSError:
            pass
