#!/usr/bin/env python3
"""The home page's API.

On 127.0.0.1:9000 (Caddy forwards /api/* here):
  GET /api/services  every service in the list with whether it's responding

Standard library only, so it runs on Raspberry Pi OS with nothing to install.
"""

import http.client
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HOST = os.environ.get("HOME_PAGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("HOME_PAGE_PORT", "9000"))
SERVICES_FILE = Path(os.environ.get("HOME_PAGE_SERVICES", "/etc/pinest/generated/home.json"))

STATUS_CACHE_FOR = 10     # seconds to reuse service checks
CHECK_TIMEOUT = 2.0       # seconds before a service counts as down


# ── Services ──────────────────────────────────────────────────────────────

def ask_door(path, timeout):
    """The status of an app, through the only way into its network. None when it doesn't answer."""
    door = http.client.HTTPConnection("app", timeout=timeout)
    try:
        door.sock = socket.socket(socket.AF_UNIX)
        door.sock.settimeout(timeout)
        door.sock.connect(path)
        door.request("GET", "/", headers={"User-Agent": "pinest"})
        return door.getresponse().status
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        door.close()

def check(target):
    """Is it up? Any HTTP answer, even an error page, counts."""
    parsed = urlparse(target)
    try:
        if parsed.scheme == "unix":
            return ask_door(parsed.path, CHECK_TIMEOUT) is not None
        if parsed.scheme == "tcp":
            with socket.create_connection((parsed.hostname, parsed.port), timeout=CHECK_TIMEOUT):
                pass
        else:
            req = urllib.request.Request(target, method="GET", headers={"User-Agent": "pinest-home"})
            try:
                urllib.request.urlopen(req, timeout=CHECK_TIMEOUT).close()
            except urllib.error.HTTPError:
                pass
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False


class Services:
    def __init__(self):
        self.lock = threading.Lock()
        self.cached = None
        self.cached_at = 0.0
        self.pool = ThreadPoolExecutor(max_workers=8)

    def load(self):
        return json.loads(SERVICES_FILE.read_text(encoding="utf-8"))

    def get(self):
        with self.lock:
            if self.cached is not None and time.time() - self.cached_at < STATUS_CACHE_FOR:
                return self.cached
            services = self.load()

            def run(svc):
                out = {k: svc.get(k) for k in ("id", "name", "description", "url", "address")}
                return out | {"status": "up" if check(svc["check"]) else "down"}

            result = {"services": list(self.pool.map(run, services))}
            self.cached, self.cached_at = result, time.time()
            return result


# ── HTTP ──────────────────────────────────────────────────────────────────

services = Services()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        try:
            if path == "/api/services":
                self.send_json(200, services.get())
            else:
                self.send_json(404, {"error": "Not found"})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def send_json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"home page API on http://{HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
