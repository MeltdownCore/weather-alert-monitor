"""Offline checks for the pure-Python QR encoder and local phone view server.

Run with: python tools/check_phoneview.py
"""
from __future__ import annotations

import io
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from weather_monitor import phoneview, qr  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""))
    if not ok:
        failures.append(name)


def check_raises(func, *args) -> bool:
    try:
        func(*args)
    except ValueError:
        return True
    return False


# ------------------------------------------------------------------ QR encoder
for text in ("http://192.168.1.20:8765/?t=abc", "https://example.com/" + "a" * 80):
    matrix = qr.qr_matrix(text)
    size = len(matrix)
    check(f"QR matrix is square for {len(text)} chars",
          size in (21, 25, 29, 33, 37, 41, 45, 49, 53, 57)
          and all(len(row) == size for row in matrix), size)
    finder = (
        "1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"
    )
    for ox, oy in ((0, 0), (size - 7, 0), (0, size - 7)):
        ok = True
        for y in range(7):
            for x in range(7):
                expected = finder[y][x] == "1"
                if matrix[oy + y][ox + x] != expected:
                    ok = False
        check(f"QR finder at {ox},{oy} for {len(text)} chars", ok)
    timing = all(matrix[6][i] == (i % 2 == 0) for i in range(8, size - 8))
    check(f"QR timing pattern for {len(text)} chars", timing)
    # Dark module below the top-left separator.
    check(f"QR dark module for {len(text)} chars", matrix[size - 8][8] is True)

image = qr.qr_image("http://192.168.1.20:8765/?t=abc", box_size=4, border=2)
check("QR image is valid PNG-ready image",
      image.size[0] == image.size[1] and image.size[0] > 100 and image.mode == "L",
      image.size)
buffer = io.BytesIO()
image.save(buffer, format="PNG")
check("QR image saves as PNG", buffer.getvalue()[:8] == b"\x89PNG\r\n\x1a\n")

# ------------------------------------------------------------------ phone view server
snapshot = {
    "title": "Weather Alert <Monitor>",
    "place": "Marseille & Co",
    "current": {"temp": "12 °C", "condition": "Clear sky", "updated": "Updated just now"},
    "alerts": [{
        "title": "Dense Fog <Advisory>", "severity": "moderate", "place": "Marseille",
        "source": "Forecast analysis", "headline": "Visibility near 200 m",
    }],
    "places": [
        {"name": "Marseille", "temp": "12 °C", "alerts": 1},
        {"name": "Berlin", "temp": "4 °C", "alerts": 0},
    ],
}


def provider():
    return snapshot


server = phoneview.PhoneViewServer(provider, port=0, host="127.0.0.1")
server.start()
try:
    check("phone view server starts on port 0", server.is_running() and server.port > 0, server.port)
    base = f"http://127.0.0.1:{server.port}"

    def fetch(path: str):
        req = urllib.request.Request(base + path, headers={"User-Agent": "wam-check"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    status, _headers, _body = fetch("/")
    check("request without token is refused", status == 403, status)
    status, _headers, _body = fetch("/api/status")
    check("API without token is refused", status == 403, status)

    status, headers, body = fetch("/?t=" + server.token)
    text = body.decode("utf-8")
    check("request with token returns HTML", status == 200 and "text/html" in headers.get("Content-Type", ""),
          (status, headers.get("Content-Type")))
    check("dynamic HTML is escaped",
          "Weather Alert &lt;Monitor&gt;" in text and "Dense Fog &lt;Advisory&gt;" in text
          and "<Monitor>" not in text)
    check("page has alerts and places",
          "Active alerts" in text and "Saved places" in text and "Berlin" in text)
    check("page disables caching", headers.get("Cache-Control") == "no-store",
          headers.get("Cache-Control"))
    check("page sets auth cookie", "wam_phone=" in headers.get("Set-Cookie", ""))

    status, _headers, body = fetch("/api/status?t=" + server.token)
    data = __import__("json").loads(body.decode("utf-8"))
    check("API returns provider snapshot", status == 200 and data["place"] == "Marseille & Co", status)

    # Cookie-only access works after the first valid load.
    req = urllib.request.Request(base + "/", headers={
        "User-Agent": "wam-check",
        "Cookie": "wam_phone=" + server.token,
    })
    with urllib.request.urlopen(req, timeout=5) as resp:
        check("cookie access returns page", resp.status == 200, resp.status)

    status, _headers, _body = fetch("/nope?t=" + server.token)
    check("unknown path returns 404", status == 404, status)

    url = server.url("127.0.0.1")
    check("phone URL contains host, port and token",
          url.startswith(f"http://127.0.0.1:{server.port}/?t=") and server.token in url, url)
    png = server.qr_png()
    qr_img = Image.open(io.BytesIO(png))
    check("QR PNG from server is valid", qr_img.size[0] == qr_img.size[1] and qr_img.size[0] > 80,
          qr_img.size)
finally:
    server.stop()

check("server stops cleanly", not server.is_running())
check("QR encoder rejects text that is too long", check_raises(qr.qr_matrix, "x" * 400))

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
