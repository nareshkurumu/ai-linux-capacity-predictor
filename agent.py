"""Single writer and Prometheus endpoint. No outbound connections."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from capacity import history, measure, predict

DB = os.getenv("CAPACITY_DB", "capacity.sqlite")
PATHS = json.loads(os.getenv("CAPACITY_PATHS", '{"root":"/"}'))
INTERVAL = int(os.getenv("SAMPLE_SECONDS", "300"))
if not isinstance(PATHS, dict) or not PATHS or not 10 <= INTERVAL <= 1800:
    raise ValueError("Configure named mount paths and SAMPLE_SECONDS 10..1800")


def render(name, p, forecast):
    label = json.dumps(name, ensure_ascii=False)
    values = {"total_bytes": p.total, "used_bytes": p.used,
              "available_bytes": p.available, "last_sample_seconds": p.ts,
              "used_ratio": p.used / p.total,
              "growth_bytes_per_hour": forecast.rate,
              "hours_to_full": forecast.hours, "validation_mae_bytes": forecast.mae}
    lines = [f'disk_capacity_{k}{{volume={label}}} {v}'
             for k, v in values.items() if v is not None]
    lines.append(f'disk_capacity_state{{volume={label},state="{forecast.state}"}} 1')
    return lines


def collect(paths, db, now):
    lines = []
    ok = True
    for name, path in paths.items():
        try:
            p = measure(path, now)
            data = history(db, name, p)
            lines.extend(render(name, p, predict(data, now, INTERVAL*3)))
            success = 1
        except Exception as exc:
            print(f"{name}: {exc}", flush=True)
            ok, success = False, 0
        lines.append(f'disk_capacity_collection_success{{volume={json.dumps(name, ensure_ascii=False)}}} {success}')
    return ok, ("\n".join(lines)+"\n").encode()


class Endpoint(BaseHTTPRequestHandler):
    def do_GET(self):
        ok, stamp, metrics = self.server.snapshot
        if self.path == "/metrics":
            code, body = 200, metrics
        elif self.path == "/healthz":
            ready = ok and time.time() - stamp <= INTERVAL * 3
            code, body = (200, b"ok") if ready else (503, b"collection failed")
        else:
            code, body = 404, b"missing"
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((os.getenv("METRICS_HOST", "127.0.0.1"), 9108), Endpoint)
    server.snapshot = (False, 0, b"")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while True:
        now = int(time.time())
        healthy, payload = collect(PATHS, DB, now)
        server.snapshot = (healthy, now, payload)
        time.sleep(INTERVAL)
