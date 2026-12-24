#!/usr/bin/env python3
"""The dashboard's API, on 127.0.0.1:9001 (Caddy forwards http://home.internal/api/dashboard/* here, as /api/*).

Anyone at home:
  GET  /api/status            readings, warnings, service states and Pi-hole totals
  GET  /api/history?range=    1h, 24h or 7d
  POST /api/sign-in           {"password": "..."}
  GET  /api/session           whether someone is signed in. The home page asks this, and the apps page's program
Signed in only (status then also has Pi-hole's lists and recent actions):
  POST /api/sign-out
  POST /api/password          {"current": "...", "new": "..."} also changes Pi-hole's page
  GET  /api/logs?service=     last 100 lines of one service
  POST /api/restart           {"service": "<id from the list>"}
  POST /api/restart-pi        {}
  POST /api/update            {} installs the newest release of ThePiNest. Nothing in the request has a say in it
  POST /api/blocking          {"minutes": 5, 30 or 60} pauses, {"minutes": 0} resumes

Standard library only. It never runs as root: a polkit rule lets its user restart the listed units, reboot and start an update.
"""

import json
import os
import re
import signal
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from auth import MAX_LENGTH, MIN_LENGTH, Auth
from history import History
from pihole import Pihole, PiholeError
from updates import Updates
from watchdog import STATE_FILE as WATCHDOG_FILE, read_state as read_watchdog

# ── Limits: change them here ──────────────────────────────────────────────
LIMITS = {
    "temp": {"warning": 70, "problem": 80},      # °C; the Pi slows itself down at 80
    "cpu": {"warning": 90, "minutes": 5},        # %, for this long
    "memory": {"warning": 80, "problem": 92},    # % used
    "disk": {"warning": 80, "problem": 92},      # % used
    "wifi": {"warning": -80},                    # dBm; the closer to 0 the better
}

HOST = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
PORT = int(os.environ.get("DASHBOARD_PORT", "9001"))
ORIGINS = set(os.environ.get("DASHBOARD_ORIGINS", "http://home.internal").split())
CONFIG_DIR = Path(os.environ.get("DASHBOARD_CONFIG", "/etc/pinest/dashboard"))
STATE_DIR = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/pinest-dashboard"))
SERVICES_FILE = Path(os.environ.get("DASHBOARD_SERVICES", "/etc/pinest/generated/dashboard.json"))
PROVIDERS = os.environ.get("DASHBOARD_PROVIDERS", "").split()      # the addresses that answer the lookups
ENCRYPTED = os.environ.get("DASHBOARD_ENCRYPTED", "yes") == "yes"
PIHOLE_URL = os.environ.get("DASHBOARD_PIHOLE", "http://127.0.0.1:8081")

EVERY = 5                 # seconds between looks at the Pi and its services
UPDATES_EVERY = 3600      # seconds between counts of waiting updates
NAMES_EVERY = 60          # seconds between lookups of a name on the internet...
NAMES_AGAIN = 10          # ...and after one that failed
NAMES_MISSES = 3          # failed lookups in a row before it's a problem
RESTART_TIMEOUT = 60      # seconds a service gets to answer again after a restart
GOING_AWAY_AFTER = 0.7    # seconds, so the answer reaches the browser before the connection drops
COOKIE = "pinest_session"
# An app can set a cookie with this name for every address at home, next to the real one. So all of them are tried, and nothing else in the header matters.
COOKIES = re.compile(rf"(?:^|;)\s*{COOKIE}=([\w-]{{20,100}})(?=\s*(?:;|$))")
MAX_COOKIES = 20
PAUSE_MINUTES = {0, 5, 30, 60}


# ── Warnings ──────────────────────────────────────────────────────────────

def find_alerts(readings, cpu_minutes, power, fan_stopped, wifi, no_names=None):
    """Everything over a limit, problems before warnings. no_names is why names on the internet can't be found, which everyone at home notices."""
    alerts = [{"id": no_names, "level": "problem", "value": None}] if no_names else []

    def over(kind, value, shown=None):
        if value is None:
            return
        for level in ("problem", "warning"):
            limit = LIMITS[kind].get(level)
            if limit is not None and value >= limit:
                alerts.append({"id": kind, "level": level, "value": value if shown is None else shown})
                return

    memory = 100 * readings["memory"] / readings["memoryTotal"]
    disk = 100 * readings["disk"] / readings["diskTotal"]
    over("temp", readings["temp"])
    if power:
        for now, before, name in (("lowVoltageNow", "lowVoltageSinceBoot", "lowVoltage"),
                                  ("slowedNow", "slowedSinceBoot", "slowed")):
            if power[now]:
                alerts.append({"id": name, "level": "problem", "value": None})
            elif power[before]:
                alerts.append({"id": name, "level": "warning", "value": None})
    over("memory", memory, int(memory))
    over("disk", disk, int(disk))
    if len(cpu_minutes) >= LIMITS["cpu"]["minutes"] and min(cpu_minutes) >= LIMITS["cpu"]["warning"]:
        alerts.append({"id": "cpu", "level": "warning", "value": LIMITS["cpu"]["minutes"]})
    if fan_stopped:
        alerts.append({"id": "fan", "level": "warning", "value": None})
    if wifi is not None and wifi <= LIMITS["wifi"]["warning"]:
        alerts.append({"id": "wifi", "level": "warning", "value": round(wifi)})
    return sorted(alerts, key=lambda a: a["level"] != "problem")


# ── The part that keeps watching ──────────────────────────────────────────

class Dashboard:
    def __init__(self, system, pihole, services, config_dir=CONFIG_DIR, state_dir=STATE_DIR,
                 watchdog_file=WATCHDOG_FILE):
        self.system = system
        self.pihole = pihole
        self.services = {s["id"]: s for s in services}
        self.instance = uuid.uuid4().hex
        self.boot = system.boot_id()
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.pool = ThreadPoolExecutor(max_workers=8)
        self.state_file = Path(state_dir) / "state.json"
        self.watchdog_file = watchdog_file
        self.history = History(Path(state_dir) / "history.csv")

        saved = self._load_state()
        self.auth = Auth(Path(config_dir) / "password", saved.get("auth"), ask_pihole=pihole.check_password)
        self.auth.adopted = lambda: self.log("The admin password was changed in Pi-hole, so it changed here too")
        self.updating = Updates(system, saved.get("release"))
        self.actions = deque(saved.get("actions", []), maxlen=20)   # newest first
        self.pending = None          # a restart that also stops this program
        self.busy = set()            # services being restarted from here
        self.restart_failed = set()
        self.misses = {}
        self.states = {}
        self.readings = None
        self.read_at = 0.0
        self.alerts = []
        self.no_names = None         # why names on the internet can't be found, or None when they can
        self.names_missed = 0
        self.minute = []
        self.cpu_minutes = deque(maxlen=LIMITS["cpu"]["minutes"])
        self.minute_at = time.monotonic()
        self.updates = None
        self.restart_needed = False
        self._finish_pending(saved.get("pending"))

    # ── Saved state: actions, sessions and a restart in progress ──────────

    def _load_state(self):
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self):
        with self.lock:
            data = {"actions": list(self.actions), "pending": self.pending, "auth": self.auth.to_save(),
                    "release": self.updating.to_save()}
            temp = self.state_file.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(temp, self.state_file)
            except OSError as exc:
                print("can't save the state:", exc, flush=True)

    def log(self, what, at=None):
        with self.lock:
            self.actions.appendleft({"at": int(at or time.time()), "what": what})
            self.save()

    def _finish_pending(self, pending):
        """After a start: did the restart of the dashboard or the Pi that was asked for happen?"""
        if not pending:
            return
        if pending["id"] == "pi" and pending["boot"] == self.boot:
            self.log("Tried to restart the Pi, it didn’t restart", pending["at"])
        else:
            self.log("Restarted the Pi" if pending["id"] == "pi" else "Restarted the dashboard", pending["at"])

    # ── Watching ──────────────────────────────────────────────────────────

    def look(self):
        readings = self.system.readings()
        self.minute.append(readings)
        if time.monotonic() - self.minute_at >= 60:
            self._end_minute()
        alerts = find_alerts(readings, self.cpu_minutes, self.system.power(),
                             self.system.fan_stopped(), self.system.wifi_signal(), self.no_names)
        self.restart_needed = self.system.restart_needed()
        with self.lock:
            self.readings, self.alerts, self.read_at = readings, alerts, time.monotonic()
        self.look_at_services()

    def _end_minute(self):
        def mean(field, digits):
            values = [r[field] for r in self.minute if r[field] is not None]
            return round(sum(values) / len(values), digits) if values else None
        cpu = mean("cpu", 1)
        self.history.add({"temp": mean("temp", 1), "cpu": cpu, "memory": mean("memory", None),
                          "disk": mean("disk", None)})
        self.cpu_minutes.append(cpu)
        self.minute = []
        self.minute_at = time.monotonic()

    def look_at_services(self):
        units = self.system.units([s["unit"] for s in self.services.values()])
        if units is None:
            return
        checks = {sid: self.pool.submit(self.system.answers, s["check"])
                  for sid, s in self.services.items()
                  if s.get("check") and units[s["unit"]][0] == "running"}
        answers = {sid: f.result() for sid, f in checks.items()}
        with self.lock:
            for sid, s in self.services.items():
                state, since = units[s["unit"]]
                self.misses[sid] = 0 if answers.get(sid, True) else self.misses.get(sid, 0) + 1
                # One slow answer isn't a problem yet, two in a row are.
                if state == "running" and (self.misses[sid] >= 2 or (self.misses[sid] and sid in self.restart_failed)):
                    state = "unanswering"
                if state == "running" and self.misses[sid] == 0:
                    self.restart_failed.discard(sid)
                self.states[sid] = {"state": state, "since": since}

    def look_at_names(self):
        """The services can all run while nobody at home gets an answer, for example when the provider blocks encrypted DNS. This only
        says so: restarting doesn't help, and going on without encryption is for the owner to decide."""
        with self.lock:
            down = any(self.states.get(sid, {}).get("state", "running") != "running" or sid in self.busy for sid in ("pihole", "unbound"))
        if down:      # the page says that already
            self.no_names, self.names_missed = None, 0
        elif self.system.finds_names():
            if self.no_names:
                print("names on the internet are found again", flush=True)
            self.no_names, self.names_missed = None, 0
        else:
            self.names_missed += 1
            if self.names_missed >= NAMES_MISSES:
                why = self.system.why_no_names(PROVIDERS, ENCRYPTED)
                if why != self.no_names:
                    print("names on the internet can't be found:", why, flush=True)
                self.no_names = why

    def run_names(self):
        while True:
            try:
                self.look_at_names()
            except Exception as exc:
                print("looking up a name failed:", repr(exc), flush=True)
            if self.stop.wait(NAMES_AGAIN if self.names_missed else NAMES_EVERY):
                return

    def run(self):
        while not self.stop.wait(EVERY):
            try:
                self.look()
            except Exception as exc:   # keep watching even if one look fails
                print("look failed:", repr(exc), flush=True)

    def run_pihole(self):
        while True:
            self.pihole.refresh()
            if self.stop.wait(EVERY):
                return

    def run_updates(self):
        while True:
            self.updates = self.system.updates_waiting()
            if self.stop.wait(UPDATES_EVERY):
                return

    def run_releases(self):
        while True:
            if self.updating.ask():
                self.save()
            if self.stop.wait(600):
                return

    def start(self):
        self.system.readings()    # the first CPU reading needs something to compare with
        time.sleep(0.2)
        try:
            self.look()
        except Exception as exc:
            print("first look failed:", repr(exc), flush=True)
        for target in (self.run, self.run_pihole, self.run_updates, self.run_releases, self.run_names):
            threading.Thread(target=target, daemon=True).start()

    def close(self):
        self.stop.set()
        self.history.flush()
        self.save()

    # ── What the page gets ────────────────────────────────────────────────

    def status(self, signed_in):
        watchdog = read_watchdog(self.watchdog_file)
        update, updated = self.updating.view(signed_in), self.updating.events()
        with self.lock:
            services = []
            for sid, s in self.services.items():
                now = self.states.get(sid)
                if not now or now["state"] == "missing":
                    continue       # not installed yet
                state = "restarting" if sid in self.busy else now["state"]
                services.append({"id": sid, "name": s["name"], "the": s["the"], "restart": s["restart"],
                                 "state": state, "since": now["since"],
                                 "restartFailed": sid in self.restart_failed,
                                 "gaveUp": state == "unanswering" and
                                           watchdog["services"].get(sid, {}).get("gaveUp", False)})
            pihole = dict(self.pihole.view)
            if not signed_in:
                pihole.pop("domains", None)
                pihole.pop("devices", None)
            body = {
                "time": time.time(),
                "stale": time.monotonic() - self.read_at > 60,
                "instance": self.instance,
                "boot": self.boot,
                "goingAway": self.pending["id"] if self.pending else None,
                "signedIn": signed_in,
                "uptime": self.system.uptime(),
                "readings": self.readings,
                "limits": LIMITS,
                "alerts": self.alerts,
                "updates": self.updates,
                "restartNeeded": self.restart_needed,
                "update": update,
                "services": services,
                "pihole": pihole,
            }
            if signed_in:
                body["actions"] = sorted([*self.actions, *watchdog["events"], *updated], key=lambda a: -a["at"])[:3]
            return body

    # ── Doing things ──────────────────────────────────────────────────────

    def restart(self, sid):
        """Start restarting a listed service. False if a restart is already going on."""
        with self.lock:
            if self.pending or sid in self.busy or self.updating.running():
                return False
            if sid == "dashboard":
                self.pending = {"id": "dashboard", "at": int(time.time()), "boot": self.boot}
                self.save()
            else:
                self.busy.add(sid)
                self.restart_failed.discard(sid)
        threading.Thread(target=self._restart_self if sid == "dashboard" else self._restart, args=(sid,),
                         daemon=True).start()
        return True

    def _restart(self, sid):
        service = self.services[sid]
        try:
            time.sleep(GOING_AWAY_AFTER)
            worked = self.system.restart_unit(service["unit"]) and self._comes_back(service)
        except Exception as exc:
            print(f"restarting {sid} failed: {exc!r}", flush=True)
            worked = False
        with self.lock:
            if not worked:
                self.restart_failed.add(sid)
        try:
            self.look_at_services()
        except Exception as exc:
            print("look failed:", repr(exc), flush=True)
        with self.lock:
            self.busy.discard(sid)
            the = service["the"]
            self.log(f"Restarted {the}" if worked else f"Tried to restart {the}, it didn’t start")

    def _comes_back(self, service):
        """True once it has run and answered three times in a row, so a crash right after the start counts."""
        good, deadline = 0, time.monotonic() + RESTART_TIMEOUT
        while time.monotonic() < deadline:
            time.sleep(1)
            state = (self.system.units([service["unit"]]) or {}).get(service["unit"], ("unknown", None))[0]
            if state in ("failed", "stopped"):
                return False
            healthy = state == "running" and (not service.get("check") or self.system.answers(service["check"]))
            good = good + 1 if healthy else 0
            if good == 3:
                return True
        return False

    def _restart_self(self, sid):
        time.sleep(GOING_AWAY_AFTER)
        # If it works, this program is stopped here and the next one logs it.
        if not self.system.restart_unit(self.services[sid]["unit"], wait=False):
            self._give_up("Tried to restart the dashboard, it didn’t restart")

    def restart_pi(self):
        with self.lock:
            if self.pending or self.updating.running():
                return False
            self.pending = {"id": "pi", "at": int(time.time()), "boot": self.boot}
            self.save()
        threading.Thread(target=self._restart_pi, daemon=True).start()
        return True

    def _restart_pi(self):
        time.sleep(GOING_AWAY_AFTER)
        if not self.system.reboot():
            self._give_up("Tried to restart the Pi, it didn’t restart")

    def start_update(self):
        """True, False while something else is going on, or None when it couldn't be started."""
        with self.lock:
            return False if self.pending or self.busy else self.updating.start()

    def _give_up(self, what):
        with self.lock:
            self.pending = None
            self.log(what)

    def pause(self, minutes):
        length = {5: "5 minutes", 30: "30 minutes", 60: "1 hour"}.get(minutes)
        try:
            self.pihole.set_blocking(minutes == 0, minutes * 60)
        except PiholeError:
            self.log("Tried to pause blocking, Pi-hole didn’t answer" if minutes
                     else "Tried to resume blocking, Pi-hole didn’t answer")
            return False
        self.log(f"Paused blocking for {length}" if minutes else "Resumed blocking")
        return True


# ── HTTP ──────────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    dashboard = None              # set in serve()
    origins = ORIGINS
    timeout = 15                  # drop connections that stop talking
    server_version = "dashboard"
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

    def token(self):
        """The one of a session that's still going on."""
        found = COOKIES.findall(self.headers.get("Cookie", ""))[:MAX_COOKIES]
        return next((token for token in found if self.dashboard.auth.check(token, False)), None)

    def signed_in(self, active=False):
        # Polling isn't activity: the page adds this header when someone clicked or typed.
        return self.dashboard.auth.check(self.token(), active or self.headers.get("X-User-Active") == "1")

    def address(self):
        """Caddy puts the real address last in this header; it drops whatever the browser sent."""
        forwarded = self.headers.get("X-Forwarded-For", "")
        return forwarded.split(",")[-1].strip() or self.client_address[0]

    def get(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/status":
            self.send_json(200, self.dashboard.status(self.signed_in()))
        elif url.path == "/api/session":
            self.send_json(200, {"signedIn": self.signed_in()})
        elif url.path == "/api/history":
            name = query.get("range", ["1h"])[0]
            if name not in ("1h", "24h", "7d"):
                return self.send_json(400, {"error": "range"})
            self.send_json(200, self.dashboard.history.get(name))
        elif url.path == "/api/logs":
            if not self.signed_in(active=True):
                return self.send_json(401, {"error": "signed-out"})
            service = self.dashboard.services.get(query.get("service", [""])[0])
            if not service:
                return self.send_json(404, {"error": "service"})
            lines = self.dashboard.system.logs(service["unit"])
            if lines is None:
                return self.send_json(503, {"error": "logs"})
            self.send_json(200, {"lines": lines})
        else:
            self.send_json(404, {"error": "not-found"})

    def post(self):
        path = urlsplit(self.path).path
        body = self.read_body()      # also when it's refused: closing before that can lose the answer
        # Apps and other pages at home (such as Pi-hole's) count as the same site for cookies, so check who's asking.
        if self.headers.get("Origin") not in self.origins:
            return self.send_json(403, {"error": "origin"})
        if body is None:
            return self.send_json(400, {"error": "body"})
        if path == "/api/sign-in":
            return self.sign_in(body)
        if not self.signed_in(active=True):
            return self.send_json(401, {"error": "signed-out"})

        if path == "/api/sign-out":
            self.dashboard.auth.sign_out(self.token())
            self.dashboard.save()
            self.send_json(200, {"ok": True}, f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
        elif path == "/api/password":
            self.change_password(body)
        elif path == "/api/restart":
            sid = body.get("service")
            if not isinstance(sid, str) or sid not in self.dashboard.services:
                return self.send_json(404, {"error": "service"})
            self.started(self.dashboard.restart(sid))
        elif path == "/api/restart-pi":
            self.started(self.dashboard.restart_pi())
        elif path == "/api/update":
            started = self.dashboard.start_update()
            self.send_json(503, {"ok": False}) if started is None else self.started(started)
        elif path == "/api/blocking":
            minutes = body.get("minutes")
            if type(minutes) is not int or minutes not in PAUSE_MINUTES:
                return self.send_json(400, {"error": "minutes"})
            worked = self.dashboard.pause(minutes)
            self.send_json(200 if worked else 503, {"ok": worked})
        else:
            self.send_json(404, {"error": "not-found"})

    def started(self, started):
        self.send_json(202 if started else 409, {"ok": started})

    def sign_in(self, body):
        password = body.get("password")
        if not isinstance(password, str) or not password:
            return self.send_json(400, {"error": "body"})
        result, value = self.dashboard.auth.sign_in(self.address(), password)
        if result == "ok":
            self.dashboard.save()
            # No Secure flag: the site is plain HTTP, and browsers would drop the cookie.
            self.send_json(200, {"ok": True}, f"{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict")
        else:
            self.refused(result, value)

    def refused(self, result, value):
        if result == "locked":
            self.send_json(429, {"error": "locked", "seconds": value})
        else:
            self.send_json(401 if result == "wrong" else 503, {"error": result})

    def change_password(self, body):
        """The password of the dashboard and Pi-hole's page."""
        current, new = body.get("current"), body.get("new")
        if not is_text(current) or not is_text(new):
            return self.send_json(400, {"error": "body"})
        if not MIN_LENGTH <= len(new) <= MAX_LENGTH:
            return self.send_json(400, {"error": "length"})
        result, value = self.dashboard.auth.change_password(self.address(), self.token(), current, new,
                                                           self.dashboard.pihole.change_password)
        if result == "failed":
            return self.send_json(503, {"error": value})
        if result != "ok":
            return self.refused(result, value)
        self.dashboard.save()
        self.dashboard.log("Changed the admin password")
        self.send_json(200, {"ok": True, "pihole": value})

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

    def send_json(self, code, body, cookie=None):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def is_text(value):
    """Text that can be written as UTF-8. JSON can hold broken characters."""
    try:
        return isinstance(value, str) and bool(value.encode())
    except UnicodeError:
        return False


def load_services(path=SERVICES_FILE):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    from pi import Pi
    dashboard = Dashboard(Pi(), Pihole(PIHOLE_URL, CONFIG_DIR / "pihole-password"), load_services())
    Handler.dashboard = dashboard
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    dashboard.start()
    print(f"dashboard API on http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    finally:
        dashboard.close()


if __name__ == "__main__":
    main()
