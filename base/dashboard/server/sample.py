#!/usr/bin/env python3
"""The dashboard API with made-up data, for working on the page on any computer. Not installed on the Pi.

    python sample.py            then npm run dev in ../../web

The password is "sample-password". Open http://localhost:5174/sample/<scenario> to change what the page shows:
fine, home-down, unanswering, gave-up, starting, hot, problems, warnings, no-internet, no-encrypted-dns, no-lookups, updates, no-pihole, pihole-setup, no-history,
new-version (the update works), bad-version (it goes back), updating, updated, update-failed, update-interrupted,
wont-start (restarts fail), lost (stops answering) and signed-out (ends every session).
"""

import json
import math
import os
import random
import tempfile
import threading
import time
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

import auth
import server
from pihole import PiholeError
from updates import Updates

GB = 1024 ** 3
INSTALLED, NEWEST = "0.2.0", "0.3.0"
STEPS = (("Download", 0, 2), ("New version", 9, 1), ("Programs", 14, 1), ("Encrypted DNS", 36, 1), ("Pi-hole", 41, 2), ("Web server", 77, 1),
         ("Home page and dashboard", 82, 5), ("The Pi itself", 91, 1), ("Last checks", 95, 2))      # name, percent, seconds
WENT_BACK = f"""{NEWEST} didn't work here, so {INSTALLED} is back and works as before.
What went wrong: It's installed, but this doesn't answer yet: the home page's list.
Look at: sudo journalctl -b -n 50 -u pinest-home -u pinest-dashboard -u pinest-watchdog -u caddy
Try again later: sudo pinest update"""
PASSWORD = "sample-password"
NO_NAMES = {"no-internet": "internet", "no-encrypted-dns": "encryptedDns", "no-lookups": "lookups"}
SCENARIOS = {"fine", "home-down", "unanswering", "gave-up", "starting", "hot", "problems", "warnings", *NO_NAMES, "updates", "no-pihole",
             "pihole-setup", "no-history", "new-version", "bad-version", "updating", "updated", "update-failed", "update-interrupted", "wont-start", "lost", "signed-out"}
HOME_CRASH = """14:25:51 GET /api/services 200
14:26:01 GET /api/services 200
14:26:03 home.json changed, reading it again
14:26:03 Traceback (most recent call last):
14:26:03   File "/opt/pinest/base/home/server/server.py", line 88, in load_services
14:26:03     services = json.load(f)
14:26:03 json.decoder.JSONDecodeError: Expecting ',' delimiter: line 14 column 5 (char 412)
14:26:03 pinest-home.service: Main process exited, code=exited, status=1/FAILURE
14:26:03 pinest-home.service: Failed with result 'exit-code'.""".splitlines()


class SampleSystem:
    def __init__(self):
        self.scenario = "fine"
        self.states = {}
        self.boot = uuid.uuid4().hex
        self.away_until = 0.0
        self.after_away = None
        self.installed, self.record, self.working = INSTALLED, {}, False

    def set(self, scenario):
        self.scenario = scenario
        self.states = {}
        self.installed, self.working = NEWEST if scenario == "updated" else INSTALLED, scenario == "updating"
        self.record = {}
        ends = {"updating": {"state": "running", "step": "Pi-hole", "percent": 41}, "updated": {"state": "done", "percent": 100},
                "update-failed": {"state": "failed", "back": True, "error": WENT_BACK},
                "update-interrupted": {"state": "running", "step": "Pi-hole", "percent": 41}}
        if scenario in ends:
            self.note(**ends[scenario])
        if scenario in ("home-down", "wont-start"):
            self.states["pinest-home.service"] = "failed"
        if scenario == "problems":
            self.states["pihole-FTL.service"] = "failed"
        if scenario == "starting":
            self.states["pinest-home.service"] = "starting"

    def boot_id(self):
        return self.boot

    def uptime(self):
        return 77 * 60

    def readings(self):
        hot = self.scenario in ("hot", "problems")
        return {
            "temp": 72.0 if hot else round(48 + random.uniform(-0.6, 0.6), 1),
            "cpu": round(random.uniform(1, 4), 1),
            "memory": int(0.5 * GB), "memoryTotal": int(7.87 * GB),
            "disk": int((395 if self.scenario == "warnings" else 6.2) * GB), "diskTotal": 469 * GB,
        }

    def power(self):
        low = self.scenario == "warnings"
        return {"lowVoltageNow": low, "slowedNow": False, "lowVoltageSinceBoot": low, "slowedSinceBoot": False}

    def fan_stopped(self):
        return self.scenario == "warnings"

    def wifi_signal(self):
        return -84.0 if self.scenario == "warnings" else -64.0

    def finds_names(self):
        return self.scenario not in NO_NAMES

    def why_no_names(self, providers, encrypted):
        return NO_NAMES[self.scenario]

    def updates_waiting(self):
        return 12 if self.scenario == "updates" else 0

    def restart_needed(self):
        return self.scenario in ("updates", "updated")

    def version(self):
        return self.installed

    def newest_release(self):
        return NEWEST if "version" in self.scenario or "update-" in self.scenario or self.scenario == "updating" else INSTALLED

    def update_record(self):
        return self.record

    def pinest_at_work(self):
        return self.working

    def update_starting(self):
        return self.working

    def note(self, **more):
        self.record = {"from": INSTALLED, "to": NEWEST, "step": None, "percent": 0, "back": False, "restart": False, "error": None,
                       **more, "at": int(time.time())}

    def start_update(self):
        self.working = True
        threading.Thread(target=self.update, daemon=True).start()
        return True

    def update(self):
        time.sleep(1)
        for name, percent, seconds in STEPS:
            self.note(state="running", step=name, percent=percent)
            if name == "Home page and dashboard":
                self.installed = NEWEST
                self.away(3)
            time.sleep(seconds)
            if name == "Last checks" and self.scenario == "bad-version":
                self.note(state="running", step=f"Going back to {INSTALLED}", percent=None, back=True)
                time.sleep(4)
                self.installed = INSTALLED
                self.away(3)
                time.sleep(4)
                self.note(state="failed", back=True, error=WENT_BACK)
                self.working = False
                return
        self.note(state="done", percent=100)
        self.working = False

    def units(self, names):
        now = int(time.time())
        return {n: (self.states.get(n, "running"), now - 400) for n in names}

    def answers(self, url, timeout=None):
        return not (self.scenario in ("unanswering", "gave-up") and ":9000" in url)

    def logs(self, unit):
        if unit == "pinest-home.service" and self.states.get(unit) == "failed":
            return HOME_CRASH
        return [f"13:{m:02}:22 Status check answered in {random.randint(2, 9)} ms" for m in range(60)]

    def restart_unit(self, unit, wait=True):
        if not wait:
            self.away(4)
            return True
        self.states[unit] = "starting"
        time.sleep(1.5)
        fails = self.scenario == "wont-start"
        self.states[unit] = "failed" if fails else "running"
        return not fails

    def reboot(self):
        self.away(7, new_boot=True)
        return True

    def away(self, seconds, new_boot=False):
        self.away_until = time.monotonic() + seconds
        self.after_away = new_boot


class SamplePihole:
    def __init__(self, system):
        self.system = system
        self.paused_until = 0.0
        self.password = PASSWORD

    def refresh(self):
        pass

    @property
    def view(self):
        if self.system.scenario in ("no-pihole", "problems"):
            return {"state": "unavailable"}
        if self.system.scenario == "pihole-setup":
            return {"state": "setup"}
        paused = self.paused_until > time.time()
        return {
            "state": "ok", "total": 18432, "blocked": 3106, "percent": 16.9,
            "domains": [{"name": n, "count": c} for n, c in (
                ("googleads.g.doubleclick.net", 412), ("app-measurement.com", 368), ("graph.facebook.com", 291),
                ("ads.samsung.com", 244), ("metrics.icloud.com", 187))],
            "devices": [{"name": n, "count": c} for n, c in (
                ("Living room TV", 5210), ("Laptop", 4876), ("Phone", 3942), ("Tablet", 2105), ("Robot vacuum", 1288))],
            "paused": paused, "pausedUntil": self.paused_until if paused else None,
        }

    def check_password(self, password):
        if self.system.scenario == "no-pihole":
            return None
        return "right" if password == self.password else "wrong"

    def change_password(self, current, new):
        if self.system.scenario == "no-pihole":
            return "unavailable"
        self.password = new
        return "changed"

    def set_blocking(self, on, seconds=None):
        if self.system.scenario == "no-pihole":
            raise PiholeError("unavailable")
        self.paused_until = 0.0 if on else time.time() + seconds


def fill_history(history):
    now = int(time.time())
    for minutes in range(7 * 24 * 60, 0, -1):
        t = now - minutes * 60
        day = math.sin((t % 86400) / 86400 * 2 * math.pi - 2)
        busy = max(0.0, math.sin(t / 7000) - 0.96) * 25
        history.samples.append((t, round(48 + 1.5 * day + 7 * busy + random.uniform(-0.6, 0.6), 1),
                                round(3 + 38 * busy + random.uniform(-1.4, 1.4), 1),
                                int((0.54 + 0.03 * day) * GB), int((6.2 - minutes / 12600) * GB)))


class SampleHandler(server.Handler):
    origins = {"http://localhost:5174", "http://127.0.0.1:5174", "http://localhost:4173"}

    def answer(self, handle):
        dash = self.dashboard
        system = dash.system
        if self.path.startswith("/sample/"):
            return self.switch(self.path.removeprefix("/sample/"))
        if system.scenario == "lost" or time.monotonic() < system.away_until:
            return self.send_json(502, {"error": "away"})
        if system.after_away is not None:   # "started again"
            new_boot, system.after_away = system.after_away, None
            if new_boot:
                system.boot = dash.boot = uuid.uuid4().hex
            dash.instance = uuid.uuid4().hex
            pending, dash.pending = dash.pending, None
            dash._finish_pending(pending and {**pending, "boot": "before"})
        super().answer(handle)

    def switch(self, name):
        dash = self.dashboard
        if name not in SCENARIOS:
            return self.send_json(404, {"scenarios": sorted(SCENARIOS)})
        if name == "signed-out":
            dash.auth.sessions.clear()
        else:
            dash.system.set(name)
            dash.restart_failed.clear()
            dash.history.samples.clear()
            if name != "no-history":
                fill_history(dash.history)
            dash.updates = dash.system.updates_waiting()
            dash.updating = Updates(dash.system)
            dash.updating.ask()
            save_watchdog(dash, name == "gave-up")
            dash.no_names, dash.names_missed = None, 0
            dash.look()
            for _ in range(server.NAMES_MISSES if name in NO_NAMES else 1):
                dash.look_at_names()
            dash.look()
        self.send_response(302)
        self.send_header("Location", "/dashboard")
        self.end_headers()


def save_watchdog(dash, gave_up):
    now = int(time.time())
    events = [{"at": now - 60, "what": "Gave up on the home page after 3 restarts"}] + [
        {"at": now - ago, "what": "Restarted the home page automatically, it wasn’t answering"} for ago in (150, 240, 330)]
    data = {"services": {"home": {"restarts": 3, "gaveUp": True}}, "events": events} if gave_up else {
        "services": {}, "events": []}
    dash.watchdog_file.write_text(json.dumps(data), encoding="utf-8")


def services():
    return server.load_services(Path(__file__).with_name("sample-services.json"))


def make(folder):
    folder = Path(folder)
    (folder / "password").write_text(auth.hash_password(PASSWORD))
    system = SampleSystem()
    dash = server.Dashboard(system, SamplePihole(system), services(), folder, folder,
                            folder / "watchdog.json")
    now = int(time.time())
    for ago, what in ((4600, "Restarted the Pi"), (4200, "Restarted the dashboard"), (2600, "Paused blocking for 5 minutes")):
        dash.log(what, now - ago)
    fill_history(dash.history)
    return dash


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        SampleHandler.dashboard = make(folder)
        SampleHandler.dashboard.start()
        port = int(os.environ.get("DASHBOARD_PORT", "9001"))
        print(f"sample API on http://127.0.0.1:{port}", flush=True)
        ThreadingHTTPServer(("127.0.0.1", port), SampleHandler).serve_forever()
