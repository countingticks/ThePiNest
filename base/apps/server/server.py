#!/usr/bin/env python3
"""The apps page's API, on 127.0.0.1:9002 (Caddy forwards http://home.internal/api/apps here).

Anyone at home:
  GET  /api/apps            what's installed, what can be installed, and what's going on
Signed in only:
  POST /api/apps/address    {"id", "address"} says whether an app could have that address
  POST /api/apps/install    {"id", "address"} also for a newer version, with the address it has
  POST /api/apps/move       {"id", "address"}
  POST /api/apps/remove     {"id", "data": whether what's saved in it goes too}
  POST /api/apps/update     {"id": "pihole"} which is a part of the base, and only looks like an app here

Standard library only, and never root. It changes nothing itself: it writes down what was asked and starts pinest-store-work.service, which
checks all of it again. The dashboard's program signs people in and keeps the sessions, and this one asks it who's signed in.
"""

import http.client
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pinest import VERSION, apps, pihole, store  # noqa: E402
from pinest.settings import APP_ID, AppSettings, check_value  # noqa: E402

HOST, PORT = "127.0.0.1", int(os.environ.get("STORE_PORT", "9002"))
ORIGIN = os.environ.get("STORE_ORIGIN", "http://home.internal")
APPS_FILE = Path(os.environ.get("STORE_APPS", "/etc/pinest/generated/apps.json"))
STATE_DIR = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/pinest-store"))
WORK_FILE = Path("/var/lib/pinest/app-work.json")
LOCK = Path("/run/pinest.lock")
UNIT = "pinest-store-work.service"

# The cookie of signing in, which only the dashboard's program understands. There can be several, see its server.py.
COOKIES = re.compile(r"(?:^|;)\s*(pinest_session=[\w-]{20,100})(?=\s*(?:;|$))")
MAX_COOKIES = 20
ASK_EVERY = 10 * 60       # seconds between looks at the list on GitHub, while someone has the page open
ASK_AGAIN = 60            # after no answer
START_TIME = 8            # seconds the unit gets to show up after it was asked for
KEEP = 24 * 3600          # how long the page still says that something didn't work


class Pi:
    """The real one. Tests and sample.py have their own."""

    def __init__(self, dashboard=("127.0.0.1", 9001)):
        self.dashboard = dashboard

    def settings(self):
        """{"domain", "apps": [{"id", "address"}]}, written by pinest."""
        return json.loads(APPS_FILE.read_text(encoding="utf-8"))

    def app(self, name):
        """(what its app.toml says, where it came from), or None."""
        folder = Path(apps.CODE) / name
        try:
            return apps.describe((folder / "app/app.toml").read_text(encoding="utf-8")), (folder / "from").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError, apps.AppError):
            return None

    def pihole(self):
        """What Pi-hole itself wrote about its versions."""
        try:
            return pihole.versions(Path(pihole.VERSIONS).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return {}, {}

    def listed(self):
        return store.listed()

    def work(self):
        try:
            data = json.loads(WORK_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def at_work(self):
        """Is a pinest command changing things right now, from here, the dashboard or a terminal?"""
        import fcntl
        try:
            with open(LOCK, encoding="utf-8") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            pass
        return False

    def starting(self):
        out = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", UNIT], capture_output=True, text=True, timeout=10).stdout
        return out.strip() in ("activating", "active", "deactivating")

    def start(self, request):
        """Writes it down and starts the unit. False when that didn't work."""
        temp = STATE_DIR / "request.new"
        try:
            temp.write_text(json.dumps(request), encoding="utf-8")
            os.replace(temp, STATE_DIR / "request.json")
            done = subprocess.run(["systemctl", "--no-ask-password", "--no-block", "start", UNIT], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print("can't start the work:", exc, flush=True)
            return False
        if done.returncode:
            print("can't start the work:", done.stderr.strip(), flush=True)
        return done.returncode == 0

    def signed_in(self, cookies, active):
        """Asks the dashboard's program. OSError when it doesn't answer."""
        there = http.client.HTTPConnection(*self.dashboard, timeout=30)
        try:
            there.request("GET", "/api/session", headers={"Cookie": cookies} | ({"X-User-Active": "1"} if active else {}))
            answer = there.getresponse()
            return answer.status == 200 and json.loads(answer.read(10_000)).get("signedIn") is True
        except (http.client.HTTPException, ValueError, AttributeError) as exc:
            raise OSError(str(exc)) from None
        finally:
            there.close()


class Store:
    def __init__(self, pi):
        self.pi = pi
        self.lock = threading.Lock()
        self.list, self.problem, self.next_look = None, None, 0      # list: None until GitHub answered once
        self.looking = False
        self.asked, self.asked_at, self.silent = None, 0, None       # a request until its work shows up, and one that never did
        self.seen = {}      # token: (when, signed in), for the moments when the dashboard restarts

    # ── The list on GitHub ────────────────────────────────────────────────

    def look(self):
        """In the background, when the last time is a while ago."""
        with self.lock:
            if self.looking or time.monotonic() < self.next_look:
                return
            self.looking = True
        threading.Thread(target=self.look_now, daemon=True).start()

    def look_now(self):
        found, problem = None, "The list of apps couldn’t be read."
        try:
            found, problem = self.pi.listed(), None
        except apps.AppError as exc:
            problem = str(exc)
        except Exception as exc:
            print("looking at the list failed:", repr(exc), flush=True)
        with self.lock:
            self.list, self.problem = found if found is not None else self.list, problem
            self.next_look, self.looking = time.monotonic() + (ASK_AGAIN if problem else ASK_EVERY), False

    # ── What the page gets ────────────────────────────────────────────────

    def view(self, signed_in):
        self.look()
        settings, listed = self.pi.settings(), self.list or []
        newest = {app["id"]: app for app in listed}
        installed = [self.pihole(settings["domain"])]
        for wanted in settings["apps"]:
            found = self.pi.app(wanted["id"])
            if not found:
                continue
            app, came_from = found
            new = newest.get(app.id) if came_from == apps.REPOSITORY else None
            installed.append({**about(vars(app)), "address": wanted["address"], "url": f"http://{wanted['address']}.{settings['domain']}",
                              "own": came_from == apps.OWN, "available": new["version"] if new and numbers(new["version"]) > numbers(app.version) else None})
        have = {app["id"] for app in installed}
        return {"signedIn": signed_in, "version": VERSION, "domain": settings["domain"], "installed": installed,
                "listed": [about(app) for app in listed if app["id"] not in have], "loading": self.list is None and self.problem is None,
                "problem": self.problem, "work": self.work(signed_in)}

    def pihole(self, domain):
        """The base needs it, so it's always there. fixed: nobody can move or remove it."""
        now, new = self.pi.pihole()
        return {"id": "pihole", "name": "Pi-hole", "description": "Blocks ads and trackers for every device.", "version": pihole.in_words(now), "address": "pihole",
                "url": f"http://pihole.{domain}", "own": False, "available": pihole.in_words(new) or None, "fixed": True}

    def work(self, signed_in):
        """How the last thing goes or went. Signed out, that's only whether something is going on."""
        record = self.pi.work()
        with self.lock:
            asked, silent, since = self.asked, self.silent, time.monotonic() - self.asked_at
        state = record.get("state", "idle")
        if asked and record.get("ask") == asked["ask"]:
            with self.lock:
                self.asked = None
        elif asked:
            if since < START_TIME or self.pi.starting():
                record, state = asked, "running"
            else:
                with self.lock:
                    self.asked, self.silent = None, asked
                record, state = asked, "failed"      # it ended without a word
        elif silent:
            record, state = silent, "failed"
        if state == "running" and record is not asked and not self.pi.at_work():
            record = self.pi.work()      # it may have ended just now
            state = "interrupted" if record.get("state") == "running" else record.get("state", "idle")
        if state != "running" and (not signed_in or time.time() - record.get("at", time.time()) > KEEP):
            state = "idle"
        if state == "idle" or not signed_in:
            return {"state": state}
        return {"state": state, "error": readable(record.get("error"))} | {key: record.get(key) for key in ("do", "id", "name", "address", "step", "percent")}

    # ── Doing things ──────────────────────────────────────────────────────

    def why_not(self, name, address):
        """Why this app can't have this address, or ""."""
        wanted = SimpleNamespace(apps=[AppSettings(app["id"], app["address"]) for app in self.pi.settings()["apps"]])
        try:
            return apps.free_address(check_value("app_address", address), name, wanted, self.list)
        except ValueError as exc:
            return str(exc)

    def ask(self, request):
        """True, False while something else is going on, or None when it couldn't be started."""
        if self.work(True)["state"] == "running" or self.pi.at_work():
            return False
        request = {"ask": secrets.token_hex(16), **request}
        name = "Pi-hole" if request["id"] == "pihole" else next((app["name"] for app in self.list or [] if app["id"] == request["id"]), None) or getattr((self.pi.app(request["id"]) or [None])[0], "name", request["id"])
        with self.lock:
            if self.asked:
                return False
            self.asked, self.asked_at, self.silent = {**request, "name": name}, time.monotonic(), None
        if self.pi.start(request):
            return True
        with self.lock:
            self.asked = None
        return None

    # ── Who's asking ──────────────────────────────────────────────────────

    def signed_in(self, cookies, active=False):
        """None when the dashboard's program doesn't answer and didn't say it a moment ago."""
        if not cookies:
            return False
        now = time.monotonic()
        try:
            answer = self.pi.signed_in(cookies, active)
        except OSError:
            when, before = self.seen.get(cookies, (0, None))
            return before if now - when < 90 else None
        self.seen = {key: value for key, value in self.seen.items() if now - value[0] < 90} | {cookies: (now, answer)}
        return answer


def about(app):
    return {key: app[key] for key in ("id", "name", "description", "version", "author", "address") if key in app}


def numbers(version):
    return [int(n) for n in version.split(".")]


def readable(error):
    """Without what only helps in a terminal."""
    return "\n".join(line for line in (error or "").splitlines() if "sudo " not in line and "run the same command" not in line) or None


class Handler(BaseHTTPRequestHandler):
    store = None                  # set in main()
    origin = ORIGIN
    timeout = 15                  # drop connections that stop talking
    server_version = "apps"
    sys_version = ""

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def answer(self, handle):
        try:
            handle()
        except (ConnectionError, TimeoutError):
            pass
        except Exception as exc:
            print(f"{self.command} {self.path.split('?')[0]} failed: {exc!r}", flush=True)
            self.send_json(500, {"error": "failed"})

    def cookies(self):
        return "; ".join(COOKIES.findall(self.headers.get("Cookie", ""))[:MAX_COOKIES])

    def get(self):
        if urlsplit(self.path).path != "/api/apps":
            return self.send_json(404, {"error": "not-found"})
        self.send_json(200, self.store.view(bool(self.store.signed_in(self.cookies(), self.headers.get("X-User-Active") == "1"))))

    def post(self):
        path = urlsplit(self.path).path
        body = self.read_body()      # also when it's refused: closing before that can lose the answer
        # Other pages at home, and apps too, count as the same site for cookies, so check who's asking.
        if self.headers.get("Origin") != self.origin:
            return self.send_json(403, {"error": "origin"})
        if body is None:
            return self.send_json(400, {"error": "body"})
        signed_in = self.store.signed_in(self.cookies(), active=True)
        if not signed_in:
            return self.send_json(503, {"error": "dashboard"}) if signed_in is None else self.send_json(401, {"error": "signed-out"})

        name, address = body.get("id"), body.get("address")
        if not isinstance(name, str) or not re.fullmatch(APP_ID, name):
            return self.send_json(400, {"error": "id"})
        if name == "pihole" or path == "/api/apps/update":
            if (name, path) != ("pihole", "/api/apps/update"):
                return self.send_json(404, {"error": "not-found"})
            return self.started(self.store.ask({"do": "update", "id": name}))
        if path == "/api/apps/remove" and type(body.get("data")) is bool:
            return self.started(self.store.ask({"do": "remove", "id": name, "data": body["data"]}))
        if path not in ("/api/apps/address", "/api/apps/install", "/api/apps/move") or not isinstance(address, str):
            return self.send_json(404, {"error": "not-found"})
        why = self.store.why_not(name, address)
        if path == "/api/apps/address":
            return self.send_json(200, {"problem": why})
        if why:
            return self.send_json(400, {"error": "address", "problem": why})
        self.started(self.store.ask({"do": path.removeprefix("/api/apps/"), "id": name, "address": address}))

    def started(self, started):
        self.send_json(503 if started is None else 202 if started else 409, {"ok": bool(started)})

    def read_body(self):
        """The JSON object that was sent, or None if it isn't one."""
        if self.headers.get_content_type() != "application/json":
            return None
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 <= length <= 4096:
                return None
            body = json.loads(self.rfile.read(length))
            return body if isinstance(body, dict) else None
        except ValueError:
            return None

    def send_json(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main():
    Handler.store = Store(Pi())
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    print(f"apps API on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
