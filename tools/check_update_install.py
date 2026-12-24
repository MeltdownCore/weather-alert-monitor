"""Check the in-app update: download, file checks and the replace helper."""
import hashlib
import http.server
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor import config, updater

TMP = pathlib.Path(tempfile.gettempdir()) / "wam_update_install_check"
if TMP.exists():
    import shutil
    shutil.rmtree(TMP)
TMP.mkdir(parents=True)
EXE = ROOT / "dist" / "WeatherAlertMonitor.exe"
failures = []


def check(name, result, detail=""):
    print(("PASS " if result else "FAIL ") + name + (f" ({detail})" if detail else ""))
    if not result:
        failures.append(name)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


check("built exe exists", EXE.is_file(), str(EXE))
check("version is the built exe version", (EXE.is_file()
      and updater.file_version(EXE) == config.VERSION + ".0"),
      updater.file_version(EXE) if EXE.is_file() else "missing")
digest = sha256(EXE) if EXE.is_file() else "0" * 64
sums_text = digest + "  WeatherAlertMonitor.exe\n"
if EXE.is_file():
    ok, detail = updater.verify_exe(EXE, config.VERSION, EXE.stat().st_size, digest)
    check("verify accepts the real exe with its SHA-256", ok, detail)
    ok, _ = updater.verify_exe(EXE, config.VERSION, EXE.stat().st_size,
                               "0" * 64)
    check("verify rejects a wrong SHA-256", not ok)
    ok, _ = updater.verify_exe(EXE, "9.9.9")
    check("verify rejects another version", not ok)
    ok, _ = updater.verify_exe(EXE, config.VERSION, EXE.stat().st_size + 1)
    check("verify rejects a wrong size", not ok)
    sums = ROOT / "dist" / "SHA256SUMS.txt"
    values = updater.parse_checksums(sums.read_text(encoding="utf-8")) if sums.is_file() else {}
    check("dist/SHA256SUMS.txt lists the exe", values.get("weatheralertmonitor.exe") == digest,
          str(sums))
try:
    updater.fetch_checksum({"assets": []})
    check("fetch_checksum fails without a checksum asset", False)
except updater.UpdateError as exc:
    check("fetch_checksum fails without a checksum asset", "SHA256SUMS" in str(exc), str(exc))

original_download = updater.download_asset

def fake_download(asset, dest, progress=None):
    dest = pathlib.Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(sums_text, encoding="utf-8")
    return dest

try:
    updater.download_asset = fake_download
    got = updater.fetch_checksum({"assets": [{"name": "SHA256SUMS.txt",
                                                "url": "https://github.com/x/y/releases/download/v1/x"}]})
    check("fetch_checksum returns the exe SHA-256", got == sums_text.split()[0], got)
finally:
    updater.download_asset = original_download

small = TMP / "small.exe"
small.write_bytes(b"MZ" + b"0" * 100)
ok, _ = updater.verify_exe(small, config.VERSION)
check("verify rejects a small file", not ok)

release = {"assets": [
    {"name": "WeatherAlertMonitor-1.2.4-screenshots.zip", "url": "https://example.com/a.zip",
     "size": 10},
    {"name": "WeatherAlertMonitor.exe", "url": "https://example.com/a.exe", "size": 10},
]}
picked = updater.pick_installer(release)
check("pick_installer picks the exe", bool(picked) and picked["name"].endswith(".exe"))
check("pick_installer ignores other files", updater.pick_installer(
    {"assets": [{"name": "shots.zip", "url": "https://example.com/a.zip"}]}) is None)
try:
    updater.download_asset({"url": "https://evil.example.com/a.exe"}, TMP / "nope.exe")
    check("download rejects another host", False)
except updater.UpdateError:
    check("download rejects another host", True)

# Local server: stream the real exe and compare the bytes.
serve = TMP / "serve"
serve.mkdir()
served = serve / "WeatherAlertMonitor.exe"
if EXE.is_file():
    import shutil
    shutil.copy2(EXE, served)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


if served.is_file():
    handler = lambda *a, **k: Quiet(*a, directory=str(serve), **k)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    seen = []
    dest = TMP / "downloaded.exe"
    url = f"http://127.0.0.1:{httpd.server_port}/WeatherAlertMonitor.exe"
    try:
        updater._download_file(url, dest, lambda done, total: seen.append((done, total)))
        check("download keeps the bytes", sha256(dest) == sha256(served))
        check("download reports progress", bool(seen) and seen[-1][0] == served.stat().st_size,
              f"{len(seen)} updates")
        ok, detail = updater.verify_exe(dest, config.VERSION, served.stat().st_size)
        check("downloaded exe passes verify", ok, detail)
        check("no .part file remains", not dest.with_name(dest.name + ".part").exists())
    finally:
        httpd.shutdown()

# The helper must wait for a locked target, then replace it.
target = TMP / "target.exe"
target.write_bytes(b"old file")
source = TMP / "source.exe"
source.write_bytes(b"new file bytes")
check("can_replace finds a writable folder", updater.can_replace(target))
handle = open(target, "r+b")
result = {}
worker = threading.Thread(
    target=lambda: result.update(code=updater.apply_helper(
        target, start=False, source=source, timeout=10)))
worker.start()
time.sleep(1.0)
check("helper waits while the file is locked", target.read_bytes() == b"old file")
handle.close()
worker.join(15)
check("helper replaces after unlock", target.read_bytes() == b"new file bytes",
      target.read_bytes()[:20].decode("latin-1"))
check("helper returns 0", result.get("code") == 0)
check("helper leaves no .new file", not target.with_name(target.name + ".new").exists())
check("helper keeps a backup", target.with_name(target.name + ".old").is_file())

# The real exe must apply an update through its hidden helper mode.
if EXE.is_file():
    cli_target = TMP / "cli target with space.exe"
    cli_target.write_bytes(b"old")
    proc = subprocess.run([str(EXE), "--apply-update", str(cli_target), "--apply-no-start"],
                          capture_output=True, timeout=60)
    check("frozen helper exits 0", proc.returncode == 0, str(proc.returncode))
    check("frozen helper replaces the exe",
          cli_target.is_file() and sha256(cli_target) == sha256(EXE))

folder = TMP / "updates"
folder.mkdir()
(folder / "old.exe").write_bytes(b"x")
(folder / "old.part").write_bytes(b"x")
(folder / "SHA256SUMS.txt").write_text("old", encoding="utf-8")
updater.cleanup_update_dir(folder)
check("cleanup removes old downloads", not list(folder.iterdir()))

print("failures:", len(failures))
raise SystemExit(0 if not failures else 1)
