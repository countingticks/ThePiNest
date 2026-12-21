#!/usr/bin/env python3
"""Restarts services that are running but stuck. A separate program, so it can restart the dashboard too.

It uses the services and checks in SERVICES_FILE. Crashes are systemd's job (Restart= in each unit), and a service
that was stopped on purpose stays stopped: this only looks at running ones.

After MISSES failed checks in a row it restarts the service. After MAX_RESTARTS restarts that didn't help it gives up,
and the dashboard says so. The count starts again once the service has been fine for STEADY checks in a row.

Runs as the same user as the dashboard, so the same polkit rule limits what it can restart. What it did is in STATE_FILE,
which the dashboard reads. It's kept in memory, so a restart of the Pi starts fresh.
"""

import json
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EVERY = 30            # seconds between checks
MISSES = 3            # failed checks in a row before a restart
MAX_RESTARTS = 3      # restarts that don't help before giving up
STEADY = 10           # good checks in a row (5 minutes) before the count starts again
CHECK_TIMEOUT = 10.0  # seconds; patient, so a busy Pi doesn't look like a stuck service

STATE_FILE = Path(os.environ.get("WATCHDOG_STATE", "/run/pinest-watchdog/state.json"))
SERVICES_FILE = Path(os.environ.get("DASHBOARD_SERVICES", "/etc/pinest/generated/dashboard.json"))


def read_state(path=STATE_FILE):
    """{"services": {id: {"restarts": n, "gaveUp": bool}}, "events": [{"at", "what"}, ...]}, newest event first."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return {"services": dict(data["services"]), "events": list(data["events"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"services": {}, "events": []}


class Watchdog:
    def __init__(self, system, services, state_file=STATE_FILE):
        self.system = system
        self.services = services
        self.state_file = Path(state_file)
        self.pool = ThreadPoolExecutor(max_workers=8)
        saved = read_state(state_file)
        self.events = deque(saved["events"], maxlen=20)
        self.seen = {}
        for s in services:
            before = saved["services"].get(s["id"], {})
            self.seen[s["id"]] = {"since": None, "misses": 0, "good": 0,
                                  "restarts": before.get("restarts", 0), "gaveUp": before.get("gaveUp", False)}

    def look(self):
        units = self.system.units([s["unit"] for s in self.services])
        if units is None:
            return
        running = [s for s in self.services if units[s["unit"]][0] == "running"]
        answers = dict(zip((s["id"] for s in running), self.pool.map(self._healthy, running)))
        for s in self.services:
            self._judge(s, units[s["unit"]][1], answers.get(s["id"]))
        self.save()

    def _healthy(self, service):
        return not service.get("check") or self.system.answers(service["check"], CHECK_TIMEOUT)

    def _judge(self, service, since, healthy):
        """healthy is None when the service isn't running."""
        seen = self.seen[service["id"]]
        if healthy is None or since != seen["since"]:   # just started: it gets all its chances again
            seen.update(since=since, misses=0, good=0)
        if healthy is None:
            return
        if healthy:
            seen["misses"] = 0
            seen["gaveUp"] = False
            seen["good"] += 1
            if seen["good"] >= STEADY:
                seen["restarts"] = 0
            return
        seen["good"] = 0
        seen["misses"] += 1
        if seen["misses"] < MISSES or seen["gaveUp"]:
            return
        if seen["restarts"] >= MAX_RESTARTS:
            seen["gaveUp"] = True
            self.log(f"Gave up on {service['the']} after {MAX_RESTARTS} restarts")
            return
        # The checks take a while. Leave it alone if someone stopped or restarted it meanwhile.
        if (self.system.units([service["unit"]]) or {}).get(service["unit"]) != ("running", since):
            return
        seen["restarts"] += 1
        seen["misses"] = 0
        # Not waiting for it: a stuck service can take long to stop, and the others need checking too.
        worked = self.system.restart_unit(service["unit"], wait=False)
        self.log(f"Restarted {service['the']} automatically, it wasn’t answering" if worked
                 else f"Tried to restart {service['the']} automatically, that didn’t work")

    def log(self, what):
        print(what, flush=True)
        self.events.appendleft({"at": int(time.time()), "what": what})

    def save(self):
        data = {"services": {sid: {"restarts": s["restarts"], "gaveUp": s["gaveUp"]} for sid, s in self.seen.items()},
                "events": list(self.events)}
        temp = self.state_file.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.state_file)
        except OSError as exc:
            print("can't save the state:", exc, flush=True)


def main():
    from pi import Pi
    services = json.loads(SERVICES_FILE.read_text(encoding="utf-8"))
    watchdog = Watchdog(Pi(), services)
    print(f"watching {', '.join(s['id'] for s in services)}", flush=True)
    while True:
        try:
            watchdog.look()
        except Exception as exc:   # keep watching even if one look fails
            print("look failed:", repr(exc), flush=True)
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
