#!/usr/bin/env python3
"""The apps page's API with made-up data, for working on the page on any computer. Not installed on the Pi.

    python sample.py            then npm run dev in ../web, at http://localhost:5174

The password is "sample-password". Installing "Never starts" fails, and everything else works. With "empty" after it there are no apps at
all, and with "offline" GitHub doesn't answer.
"""

import secrets
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import server
from pinest import apps

STEPS = (("Download", 0), ("Programs", 14), ("Pi-hole", 30), ("Web server", 50), ("Home page and dashboard", 65), ("Last checks", 85), ("Apps", 95))


def app(name, title, description, version="1.0.0", author="Someone", **more):
    return {"id": name, "name": title, "description": description, "version": version, "author": author, "license": "MIT",
            "source": f"https://github.com/someone/{name}", "address": name, "memory": 128, "restart": "", **more}


LIST = [app("notes", "Notes", "A notepad that everyone at home shares.", "1.1.0"), app("todo", "To-dos", "Shared lists, with who does what."),
        app("recipes", "Recipes", "What you cook, how much of it, and what to buy for it.", author="A family with a big kitchen", memory=256),
        app("broken", "Never starts", "To see what the page says when an app doesn’t start.")]


class SamplePi:
    def __init__(self, scenario):
        self.scenario, self.record, self.tokens = scenario, {}, set()
        self.have = {} if scenario == "empty" else {
            "notes": (LIST[0] | {"version": "1.0.0"}, apps.REPOSITORY, "notes"), "plants": (app("plants", "Plants", "When to water which one."), apps.OWN, "garden")}

    def settings(self):
        return {"domain": "home.internal", "apps": [{"id": name, "address": address} for name, (_, _, address) in self.have.items()]}

    def app(self, name):
        if name not in self.have:
            return None
        about, came_from, _ = self.have[name]
        return _as_app(about), came_from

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

    def ask_dashboard(self, method, path, token=None, body=None, address="", active=False):
        if path == "/api/sign-in":
            if body["password"] != "sample-password":
                return 401, {"error": "wrong"}, None
            token = secrets.token_urlsafe(32)
            self.tokens.add(token)
            return 200, {"ok": True}, token
        if path == "/api/sign-out":
            self.tokens.discard(token)
            return 200, {"ok": True}, None
        return 200, {"signedIn": token in self.tokens}, None


def _as_app(about):
    return apps.App(start="server/server.py", **{key: value for key, value in about.items() if key in apps.App.__dataclass_fields__})


if __name__ == "__main__":
    server.Handler.store = server.Store(SamplePi(sys.argv[1] if len(sys.argv) > 1 else "fine"))
    server.Handler.origin = "http://localhost:5174"
    print(f"sample apps API on http://{server.HOST}:{server.PORT}", flush=True)
    ThreadingHTTPServer((server.HOST, server.PORT), server.Handler).serve_forever()
