"""Offline checks for the local automation trigger module."""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from weather_monitor import automation  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""))
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- validate_url
for url in ("http://127.0.0.1:8123/api/webhook/test", "https://home.example.local/hook",
            "http://192.168.1.20:9000/trigger"):
    ok, detail = automation.validate_url(url)
    check(f"valid url {url}", ok, detail)
for url in ("", "ftp://example.com/hook", "http://", "not a url", "file:///etc/passwd",
            "http://localhost:bad/hook"):
    ok, _detail = automation.validate_url(url)
    check(f"rejects url {url!r}", not ok)


# ---------------------------------------------------------------- payload
class FakeAlert:
    id = "alert-1"
    title = "High wind"
    category = "wind"
    severity = "severe"
    source = "Forecast analysis"
    headline = "Gusts near 90 km/h"
    description = "Strong wind expected."
    instruction = "Secure loose objects."
    onset = "2026-12-20T10:00"
    ends = "2026-12-20T16:00"


payload = automation.build_payload(FakeAlert(), {"name": "Berlin", "admin1": "Berlin",
                                                "country": "Germany"})
check("payload event", payload["event"] == "weather_alert", payload)
check("payload alert fields", payload["title"] == "High wind"
      and payload["category"] == "wind" and payload["severity"] == "severe"
      and payload["source"] == "Forecast analysis", payload)
check("payload place label", payload["place"] == "Berlin, Germany", payload["place"])
check("payload json safe", isinstance(json.loads(json.dumps(payload)), dict))
check("payload has no paths", "Users" not in json.dumps(payload) and "AppData" not in json.dumps(payload))
dict_payload = automation.build_payload({"title": "Test", "severity": "minor", "place": "Paris"})
check("dict alert payload", dict_payload["title"] == "Test"
      and dict_payload["place"] == "Paris", dict_payload)


# ---------------------------------------------------------------- local server
received: list[dict] = []
status_code = [200]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8")
        received.append({
            "path": self.path,
            "ua": self.headers.get("User-Agent"),
            "ct": self.headers.get("Content-Type"),
            "body": json.loads(body) if body else None,
        })
        self.send_response(status_code[0])
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
url = f"http://127.0.0.1:{server.server_address[1]}/hook"
try:
    ok, detail = automation.send_trigger(url, payload)
    check("send_trigger succeeds", ok and detail == "HTTP 200", (ok, detail))
    check("server received one request", len(received) == 1, received)
    if received:
        req = received[0]
        check("request path", req["path"] == "/hook", req["path"])
        check("request user agent", req["ua"] == "WeatherAlertMonitor", req["ua"])
        check("request content type", req["ct"] == "application/json", req["ct"])
        check("request body matches", req["body"] == payload, req["body"])

    ok, detail = automation.send_test(url)
    check("send_test succeeds", ok, detail)
    check("test payload event", len(received) == 2
          and received[-1]["body"].get("event") == "weather_alert_test", received[-1:])

    status_code[0] = 500
    ok, detail = automation.send_trigger(url, payload)
    check("HTTP 500 is reported", not ok and detail == "HTTP 500", (ok, detail))
    status_code[0] = 200

    ok, detail = automation.send_trigger("not a url", payload)
    check("invalid URL is refused without raising", not ok, (ok, detail))

    # Closed port: bind a socket, close it and use that port.
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    closed_port = sock.getsockname()[1]
    sock.close()
    ok, detail = automation.send_trigger(f"http://127.0.0.1:{closed_port}/hook", payload, timeout=1.0)
    check("connection error does not raise", not ok and bool(detail), (ok, detail))
except Exception as exc:  # pragma: no cover - test harness safety
    check("local server checks did not raise", False, repr(exc))

# ---------------------------------------------------------------- settings logic
sent: set[str] = set()
disabled = {"automation": {"enabled": False, "url": url}}
ok, detail = automation.trigger_for_alert(disabled, FakeAlert(), sent=sent)
check("disabled returns off", not ok and detail == "off", (ok, detail))

config_on = {"automation": {"enabled": True, "url": url, "min_severity": "moderate"}}
before = len(received)
ok, detail = automation.trigger_for_alert(config_on, FakeAlert(), sent=sent)
check("enabled triggers", ok and len(received) == before + 1, (ok, detail))
ok, detail = automation.trigger_for_alert(config_on, FakeAlert(), sent=sent)
check("same alert is not repeated", not ok and detail == "already sent", (ok, detail))
check("signature is remembered", "alert-1" in sent, sent)

below = {"automation": {"enabled": True, "url": url, "min_severity": "extreme"}}
ok, detail = automation.trigger_for_alert(below, FakeAlert(), sent=set())
check("minimum severity is respected", not ok and detail == "below minimum severity", (ok, detail))

direct = {"enabled": True, "url": url}
ok, detail = automation.trigger_for_alert(direct, FakeAlert(), sent=set())
check("direct automation dict works", ok, (ok, detail))

bad_url = {"automation": {"enabled": True, "url": "ftp://example.com"}}
ok, detail = automation.trigger_for_alert(bad_url, FakeAlert(), sent=set())
check("bad URL returns detail", not ok and bool(detail), (ok, detail))

server.shutdown()
server.server_close()

print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
