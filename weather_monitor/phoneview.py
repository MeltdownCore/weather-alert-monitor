"""Optional read-only phone view on the local Wi-Fi network.

The server is only created when the user turns the phone view on. It serves
a tiny dark HTML page and a JSON status endpoint. Every request needs the
random token from the URL or a cookie set after a valid load.
"""
from __future__ import annotations

import html
import io
import json
import secrets
import socket
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import i18n, qr


class _Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def lan_ip() -> str:
    """Best-effort private IPv4 address for this computer."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.3)
            sock.connect(("192.0.2.1", 80))  # No packet is sent for UDP connect.
            address = sock.getsockname()[0]
            if address and not address.startswith("127."):
                return address
        finally:
            sock.close()
    except OSError:
        pass
    try:
        address = socket.gethostbyname(socket.gethostname())
        if address and not address.startswith("127."):
            return address
    except OSError:
        pass
    return "127.0.0.1"


def _escape(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _render_page(snapshot: dict) -> str:
    title = snapshot.get("title") or "Weather Alert Monitor"
    place = snapshot.get("place") or i18n.t("phone.your_place")
    current = snapshot.get("current") or {}
    alerts = snapshot.get("alerts") or []
    places = snapshot.get("places") or []

    details = []
    if isinstance(current, dict):
        temp = current.get("temp")
        temp_text = f"{temp}" if temp not in (None, "") else "--"
        condition = current.get("condition") or ""
        updated = current.get("updated") or ""
        if current.get("feels") not in (None, ""):
            details.append(i18n.t("phone.feels", value=current.get('feels')))
        if current.get("humidity") not in (None, ""):
            details.append(f"{i18n.t('dash.humidity')} {current.get('humidity')}%")
        if current.get("wind") not in (None, ""):
            details.append(f"{i18n.t('dash.wind')} {current.get('wind')}")
        if current.get("gust") not in (None, ""):
            details.append(i18n.t("phone.gusts", value=current.get('gust')))
        if current.get("snow") not in (None, ""):
            details.append(str(current.get("snow")))
    else:
        temp_text, condition, updated = str(current), "", ""
    details_html = (f'<div class="details">{_escape(" · ".join(details))}</div>'
                    if details else "")

    alert_html = []
    for alert in alerts:
        if not isinstance(alert, dict):
            continue
        sev = str(alert.get("severity") or "moderate").lower()
        sev_class = sev if sev in ("minor", "moderate", "severe", "extreme") else "moderate"
        alert_html.append(
            '<article class="alert {cls}">'
            '<div class="row"><strong>{title}</strong><span class="sev">{sev}</span></div>'
            '<div class="meta">{place} · {source}</div>'
            '<div class="headline">{headline}</div>'
            '</article>'.format(
                cls=sev_class,
                title=_escape(alert.get("title") or "Weather alert"),
                sev=_escape(sev.upper()),
                place=_escape(alert.get("place") or ""),
                source=_escape(alert.get("source") or ""),
                headline=_escape(alert.get("headline") or ""),
            )
        )
    if not alert_html:
        alert_html.append('<p class="clear">' + _escape(i18n.t("phone.no_alerts")) + '</p>')

    place_rows = []
    for item in places:
        if not isinstance(item, dict):
            continue
        name = _escape(item.get("name") or i18n.t("phone.place"))
        temperature = _escape(item.get("temp") or "--")
        count = item.get("alerts") or 0
        place_rows.append(
            f'<div class="place"><span>{name}</span><span>{temperature}'
            f'<em>{_escape(i18n.t("phone.alerts_count", count=count))}</em></span></div>'
        )
    places_html = "".join(place_rows) or ('<p class="clear">'
                                          + _escape(i18n.t("phone.no_places")) + '</p>')

    return f"""<!DOCTYPE html>
<html lang="{_escape(i18n.language())}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>{_escape(title)}</title>
<style>
:root {{ color-scheme: dark; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #0a0c10; color: #e9edf5;
  font: 16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 640px; margin: 0 auto; padding: 20px 16px 40px; }}
header {{ display: flex; justify-content: space-between; align-items: baseline;
  gap: 12px; border-bottom: 1px solid #232a36; padding-bottom: 12px; }}
h1 {{ font-size: 18px; margin: 0; }}
.place-name {{ color: #4da3ff; font-weight: 700; }}
.now {{ background: #13161c; border: 1px solid #232a36; border-radius: 18px;
  padding: 20px; margin: 16px 0; }}
.temp {{ font-size: 52px; font-weight: 800; line-height: 1; }}
.condition {{ font-size: 18px; margin-top: 8px; }}
.updated {{ color: #8a93a3; font-size: 12px; margin-top: 6px; }}
.details {{ color: #b8c0cc; font-size: 13px; margin-top: 8px; line-height: 1.5; }}
h2 {{ font-size: 13px; letter-spacing: .08em; text-transform: uppercase;
  color: #8a93a3; margin: 24px 0 8px; }}
.alert {{ background: #13161c; border: 1px solid #232a36; border-left: 4px solid #ffc857;
  border-radius: 12px; padding: 12px 14px; margin: 8px 0; }}
.alert.severe {{ border-left-color: #ff8a3d; }}
.alert.extreme {{ border-left-color: #ff4d6d; }}
.alert.minor {{ border-left-color: #5fd3c4; }}
.row {{ display: flex; justify-content: space-between; gap: 12px; }}
.sev {{ font-size: 11px; font-weight: 800; color: #ffc857; }}
.meta {{ color: #8a93a3; font-size: 12px; margin-top: 2px; }}
.headline {{ margin-top: 8px; }}
.clear {{ color: #8a93a3; }}
.place {{ display: flex; justify-content: space-between; padding: 10px 0;
  border-bottom: 1px solid #1a202b; }}
.place em {{ display: block; color: #8a93a3; font-style: normal; font-size: 12px;
  text-align: right; }}
footer {{ color: #5f6a7a; font-size: 12px; margin-top: 24px; }}
</style>
</head>
<body>
<main>
<header><h1>{_escape(title)}</h1><span class="place-name">{_escape(place)}</span></header>
<section class="now">
  <div class="temp">{_escape(temp_text)}</div>
  <div class="condition">{_escape(condition)}</div>
  {details_html}
  <div class="updated">{_escape(updated)}</div>
</section>
<h2>{_escape(i18n.t("alerts.active"))}</h2>
{''.join(alert_html)}
<h2>{_escape(i18n.t("phone.saved_places"))}</h2>
{places_html}
<footer>{_escape(i18n.t("phone.footer"))}</footer>
</main>
</body>
</html>"""


class PhoneViewServer:
    """Read-only HTTP server with a random token in the URL."""

    def __init__(self, provider, port: int = 8765, host: str = "0.0.0.0"):
        self.provider = provider
        self.host = host
        self._requested_port = int(port)
        self.token = secrets.token_urlsafe(12)
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self.error = ""

    @property
    def port(self) -> int:
        if self._server is not None:
            return int(self._server.server_address[1])
        return self._requested_port

    def is_running(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        if self._server is not None:
            return
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "WAMPhoneView/1.0"
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:
                return

            def _authorised(self) -> bool:
                parts = urlsplit(self.path)
                token = (parse_qs(parts.query).get("t") or [""])[0]
                if secrets.compare_digest(token, outer.token):
                    return True
                cookie = SimpleCookie()
                try:
                    cookie.load(self.headers.get("Cookie") or "")
                except Exception:
                    return False
                morsel = cookie.get("wam_phone")
                return bool(morsel and secrets.compare_digest(morsel.value, outer.token))

            def _send(self, status: int, body: bytes, content_type: str,
                      extra_headers: dict | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def do_HEAD(self) -> None:  # noqa: N802
                self.do_GET()

            def do_GET(self) -> None:  # noqa: N802
                parts = urlsplit(self.path)
                if parts.path not in ("/", "/api/status"):
                    self._send(404, b"Not found", "text/plain; charset=utf-8")
                    return
                if not self._authorised():
                    self._send(403, b"Forbidden", "text/plain; charset=utf-8")
                    return
                try:
                    snapshot = outer.provider() or {}
                except Exception:
                    self._send(500, b"Snapshot error", "text/plain; charset=utf-8")
                    return
                if parts.path == "/api/status":
                    body = json.dumps(snapshot, ensure_ascii=False, default=str).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                    return
                body = _render_page(snapshot).encode("utf-8")
                headers = {}
                token = (parse_qs(parts.query).get("t") or [""])[0]
                if token:
                    headers["Set-Cookie"] = (
                        f"wam_phone={outer.token}; Path=/; HttpOnly; SameSite=Lax"
                    )
                self._send(200, body, "text/html; charset=utf-8", headers)

        try:
            self.error = ""
            self._server = _Server((self.host, self._requested_port), Handler)
        except OSError as exc:
            self.error = str(exc)
            self._server = None
            raise
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.2},
            name="wam-phone-view", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is None:
            return
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
        if thread is not None:
            thread.join(timeout=3.0)

    def lan_ip(self) -> str:
        return lan_ip()

    def url(self, host: str | None = None) -> str:
        host = host or self.lan_ip()
        return f"http://{host}:{self.port}/?t={self.token}"

    def qr_png(self) -> bytes:
        image = qr.qr_image(self.url(), box_size=6, border=2)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
