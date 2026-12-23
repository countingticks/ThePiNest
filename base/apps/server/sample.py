#!/usr/bin/env python3
"""The apps page's API with made-up data, for working on the page on any computer. Not installed on the Pi.

    python sample.py            then npm run dev in ../../web, at http://localhost:5174/apps

Signing in needs the dashboard's sample.py too. Installing "Never starts" fails, and everything else works. With "empty" after it there are no apps at
all, with "offline" GitHub doesn't answer, and with "ruined" Pi-hole's new version doesn't work.
"""

import sys
import threading
import time
from http.server import ThreadingHTTPServer

import server
from pinest import apps, pihole

STEPS = (("Download", 0), ("Programs", 14), ("Pi-hole", 30), ("Web server", 50), ("Home page and dashboard", 65), ("Last checks", 85), ("Apps", 95))


def app(name, title, description, version="1.0.0", author="Someone", **more):
    return {"id": name, "name": title, "description": description, "version": version, "author": author, "license": "MIT",
            "source": f"https://github.com/someone/{name}", "address": name, "memory": 128, "restart": "", **more}


LIST = [app("notes", "Notes", "A notepad that everyone at home shares.", "1.1.0"), app("todo", "To-dos", "Shared lists, with who does what."),
        app("recipes", "Recipes", "What you cook, how much of it, and what to buy for it.", author="A family with a big kitchen", memory=256),
        app("broken", "Never starts", "To see what the page says when an app doesn’t start.")]


class SamplePi:
    def __init__(self, scenario):
        self.scenario, self.record, self.ftl = scenario, {}, "6.9"
        self.have = {} if scenario == "empty" else {
            "notes": (LIST[0] | {"version": "1.0.0"}, apps.REPOSITORY, "notes"), "plants": (app("plants", "Plants", "When to water which one."), apps.OWN, "garden")}

    def settings(self):
        return {"domain": "home.internal", "apps": [{"id": name, "address": address} for name, (_, _, address) in self.have.items()]}

    def app(self, name):
        if name not in self.have:
            return None
        about, came_from, _ = self.have[name]
        return _as_app(about), came_from

    def pihole(self):
        return {"CORE": "6.7", "WEB": "6.6.2", "FTL": self.ftl}, {} if self.ftl == "6.9.1" else {"FTL": "6.9.1"}

    def listed(self):
        time.sleep(1)
        if self.scenario == "offline":
            raise apps.AppError("The list of apps can't be reached. Is the internet working?")
        return [] if self.scenario == "empty" else LIST

    def work(self):
        return dict(self.record)

    def at_work(self):
        return self.record.get("state") == "running"

    def starting(self):
        return False

    def start(self, request):
        threading.Thread(target=self.do, args=(request,), daemon=True).start()
        return True

    def do(self, request):
        name = request["id"]
        if request["do"] == "update":
            return self.update(request)
        entry = next((a for a in LIST if a["id"] == name), None) or self.have[name][0]
        self.record = {"state": "running", "do": request["do"], "ask": request["ask"], "id": name, "name": entry["name"], "address": request.get("address"), "step": None, "percent": 0, "error": None}
        for step, percent in STEPS[request["do"] != "install":]:
            self.record |= {"step": step, "percent": percent}
            time.sleep(1)
        if name == "broken":
            self.record |= {"state": "failed", "error": "Never starts 1.0.0 didn't start here, so it was taken out again.\nThe last things it said:\nModuleNotFoundError: No module named 'flask'"}
            return
        if request["do"] == "remove":
            del self.have[name]
        elif request["do"] == "move":
            self.have[name] = (*self.have[name][:2], request["address"])
        else:
            self.have[name] = (entry, apps.REPOSITORY, request["address"])
        self.record |= {"state": "done", "percent": 100}

    def update(self, request):
        self.record = {"state": "running", "do": "update", "ask": request["ask"], "id": "pihole", "name": "Pi-hole", "address": None, "step": None, "percent": 0, "error": None}
        for step, percent in (("A copy of Pi-hole", 0), ("New version", 20), ("Last checks", 80)):
            self.record |= {"step": step, "percent": percent}
            time.sleep(2)
        if self.scenario == "ruined":
            self.record |= {"step": pihole.BACK, "percent": None}
            time.sleep(3)
            self.record |= {"state": "failed", "error": "The new version of Pi-hole didn't work here, so the one before is back and works as before.\nWhat went wrong: It doesn't block ads any more."}
            return
        self.ftl = "6.9.1"
        self.record |= {"state": "done", "percent": 100}

    def signed_in(self, cookies, active):
        return server.Pi().signed_in(cookies, active)


def _as_app(about):
    return apps.App(start="server/server.py", **{key: value for key, value in about.items() if key in apps.App.__dataclass_fields__})


if __name__ == "__main__":
    server.Handler.store = server.Store(SamplePi(sys.argv[1] if len(sys.argv) > 1 else "fine"))
    server.Handler.origin = "http://localhost:5174"
    print(f"sample apps API on http://{server.HOST}:{server.PORT}", flush=True)
    ThreadingHTTPServer((server.HOST, server.PORT), server.Handler).serve_forever()
