"""Offline checks for the personal weather station input module.

Run with: python tools/check_station.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.gettempdir()) / "wam_station_check"
if TMP.exists():
    shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir(parents=True)
os.environ["WAM_DATA_DIR"] = str(TMP / "appdata")
sys.path.insert(0, str(ROOT))

from weather_monitor import station  # noqa: E402

failures: list[str] = []


def check(name: str, ok, detail="") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail not in ("", None) else ""),
          flush=True)
    if not ok:
        failures.append(name)


def close(a, b, tol=0.06) -> bool:
    return isinstance(a, (int, float)) and abs(float(a) - float(b)) <= tol


# 1. generic flat JSON, metric and imperial
flat = station.parse_payload({
    "temp_c": 12.3, "humidity": 80, "wind_kmh": 8, "gust_kmh": 16,
    "rain_mm": 0.2, "pressure_hpa": 998, "observed_at": "2026-12-20T10:00:00Z",
})
check("flat metric readings", close(flat.get("temp_c"), 12.3)
      and close(flat.get("humidity"), 80) and close(flat.get("wind_kmh"), 8)
      and close(flat.get("gust_kmh"), 16) and close(flat.get("rain_mm"), 0.2)
      and close(flat.get("pressure_hpa"), 998)
      and flat.get("observed_at") == "2026-12-20T10:00:00Z", flat)
imperial = station.parse_payload({"temp_f": 68.0, "wind_mph": 10.0, "gust_mph": 20.0,
                                  "humidity": "55%", "rain_mm": "0.5 mm"})
check("flat imperial conversion", close(imperial.get("temp_c"), 20.0)
      and close(imperial.get("wind_kmh"), 16.09, 0.1)
      and close(imperial.get("gust_kmh"), 32.19, 0.1)
      and close(imperial.get("humidity"), 55) and close(imperial.get("rain_mm"), 0.5), imperial)
check("normalized payload with only one value", station.parse_payload({"temp_c": "7.5"}) == {"temp_c": 7.5})
check("unknown payload returns empty dict", station.parse_payload({"foo": "bar"}) == {})
check("non-dict payload returns empty dict", station.parse_payload([1, 2]) == {})

# 2. Ecowitt get_livedata_info payload
eco = {
    "common_list": [
        {"id": "0x02", "val": "26.8", "unit": "C"},
        {"id": "0x07", "val": "62%"},
        {"id": "0x08", "val": "1008.0 hPa"},
        {"id": "0x09", "val": "1012.4 hPa"},
        {"id": "0x0B", "val": "2.3 m/s"},
        {"id": "0x0C", "val": "4.1 m/s"},
    ],
    "rain": [
        {"id": "0x0D", "val": "0.8 mm"},
        {"id": "0x0E", "val": "1.5 mm/Hr"},
    ],
    "wh25": [
        {"intemp": "15.2", "unit": "C", "inhumi": "55%",
         "abs": "1012.4 hPa", "rel": "1013.1 hPa"},
    ],
}
e = station.parse_payload(eco)
check("Ecowitt common_list and rain", close(e.get("temp_c"), 26.8)
      and close(e.get("humidity"), 62) and close(e.get("wind_kmh"), 8.28)
      and close(e.get("gust_kmh"), 14.76) and close(e.get("pressure_hpa"), 1012.4)
      and close(e.get("rain_mm"), 1.5), e)
eco_imp = {
    "common_list": [
        {"id": "0x02", "val": "58.8", "unit": "F"},
        {"id": "0x07", "val": "88%"},
        {"id": "0x0B", "val": "2.68 mph"},
        {"id": "0x0C", "val": "6.6 mph"},
        {"id": "0x09", "val": "30.01 inHg"},
    ],
    "piezoRain": [{"id": "0x0E", "val": "0.25 in/Hr"}],
    "wh25": [{"intemp": "74.8", "unit": "F", "inhumi": "49%"}],
}
ei = station.parse_payload(eco_imp)
check("Ecowitt imperial values and indoor fallback", close(ei.get("temp_c"), 14.89, 0.1)
      and close(ei.get("humidity"), 88) and close(ei.get("wind_kmh"), 4.31, 0.1)
      and close(ei.get("gust_kmh"), 10.62, 0.1)
      and close(ei.get("rain_mm"), 6.35, 0.1)
      and close(ei.get("pressure_hpa"), 1016.2, 0.2), ei)
wh_only = station.parse_payload({"wh25": [{"intemp": "21.0", "unit": "C", "inhumi": "48%",
                                          "abs": "1004.0 hPa"}]})
check("Ecowitt wh25 fallback", close(wh_only.get("temp_c"), 21.0)
      and close(wh_only.get("humidity"), 48) and close(wh_only.get("pressure_hpa"), 1004.0),
      wh_only)

# 3. WeatherFlow Tempest dict and UDP list forms
tempest = {"obs": [{
    "timestamp": 1766238000, "air_temperature": 21.5, "relative_humidity": 55,
    "wind_avg": 3.0, "wind_gust": 5.0, "rain_rate": 1.2,
    "station_pressure": 1008.4,
}]}
t = station.parse_payload(tempest)
check("Tempest dict obs", close(t.get("temp_c"), 21.5)
      and close(t.get("humidity"), 55) and close(t.get("wind_kmh"), 10.8)
      and close(t.get("gust_kmh"), 18.0) and close(t.get("rain_mm"), 1.2)
      and close(t.get("pressure_hpa"), 1008.4)
      and str(t.get("observed_at", "")).startswith("2025-12-20T13:40:00"), t)
udp_row = [1766238000, 0.5, 3.0, 5.0, 180, 1008.4, 1012.0, 55, 21.5, 12.0]
tempest_udp = {"obs": [udp_row]}
tu = station.parse_payload(tempest_udp)
check("Tempest UDP list obs", close(tu.get("temp_c"), 21.5)
      and close(tu.get("wind_kmh"), 10.8) and close(tu.get("gust_kmh"), 18.0)
      and close(tu.get("pressure_hpa"), 1008.4), tu)

# 4. fetch from a local JSON file, freshness and failures
good_file = TMP / "station.json"
good_file.write_text(json.dumps({"temp_c": 11.5, "wind_kmh": 6.0, "rain_mm": 0.4}),
                     encoding="utf-8")
loaded = station.fetch_station(str(good_file))
check("file fetch succeeds", loaded.get("ok") is True and close(loaded.get("temp_c"), 11.5)
      and close(loaded.get("wind_kmh"), 6.0) and loaded.get("source") == str(good_file)
      and isinstance(loaded.get("fetched_at"), (int, float)) and loaded.get("error") == "", loaded)
check("fresh sample is fresh", station.is_fresh(loaded) is True)
stale = dict(loaded, fetched_at=time.time() - 4000)
check("old sample is stale", station.is_fresh(stale, 1800) is False)
check("failed sample is not fresh", station.is_fresh({"ok": False, "fetched_at": time.time()}) is False)

bad_file = TMP / "bad.json"
bad_file.write_text("{not json", encoding="utf-8")
bad = station.fetch_station(str(bad_file))
check("invalid JSON returns ok False", bad.get("ok") is False and "Invalid JSON" in bad.get("error", ""), bad)
missing = station.fetch_station(str(TMP / "missing.json"))
check("missing file returns ok False", missing.get("ok") is False and missing.get("error"), missing)
unknown_file = TMP / "unknown.json"
unknown_file.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
unknown = station.fetch_station(str(unknown_file))
check("payload with no readings returns ok False", unknown.get("ok") is False
      and "No station readings" in unknown.get("error", ""), unknown)
bad_scheme = station.fetch_station("ftp://example.test/station.json")
check("unsupported URL scheme returns ok False", bad_scheme.get("ok") is False
      and "Only http(s)" in bad_scheme.get("error", ""), bad_scheme)
empty = station.fetch_station("")
check("empty source returns ok False", empty.get("ok") is False and empty.get("error"), empty)

# 5. fetch from a local HTTP URL and check the User-Agent header
seen_headers = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        seen_headers.update({k.lower(): v for k, v in self.headers.items()})
        body = json.dumps({"temp_c": 9.0, "humidity": 70, "wind_kmh": 4.0}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    url = f"http://127.0.0.1:{server.server_address[1]}/get_livedata_info"
    http_loaded = station.fetch_station(url, timeout=3.0)
    check("HTTP fetch succeeds", http_loaded.get("ok") is True
          and close(http_loaded.get("temp_c"), 9.0) and close(http_loaded.get("humidity"), 70),
          http_loaded)
    check("HTTP fetch sends the WeatherAlertMonitor User-Agent",
          str(seen_headers.get("user-agent", "")).startswith("WeatherAlertMonitor"),
          seen_headers.get("user-agent", ""))
finally:
    server.shutdown()
    server.server_close()

summary = station.station_summary(loaded)
check("station summary uses display units", "°C" in summary and "6 km/h" in summary and "0.4 mm" in summary,
      summary)
summary_f = station.station_summary(loaded, temp_unit="f", wind_unit="mph")
check("station summary can use Fahrenheit and mph", "°F" in summary_f and "mph" in summary_f, summary_f)

shutil.rmtree(TMP, ignore_errors=True)
print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")
