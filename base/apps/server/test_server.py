import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import server
from pinest import apps

SESSION = "a" * 43
LISTED = [{"id": name, "name": name.title(), "description": "One.", "version": "1.10.0", "author": "", "license": "", "source": "", "address": name,
           "memory": 128, "sha256": "x"} for name in ("notes", "todo")]
TOML = 'format = 1\nid = "{0}"\nname = "{1}"\ndescription = "One."\nversion = "1.9.0"\nstart = "server/server.py"\n'


class FakePi:
    def __init__(self):
        self.record, self.busy, self.is_starting, self.can_start, self.asked, self.calls = {}, False, False, True, [], []
        self.dashboard, self.trouble = {SESSION}, False
        self.have = {"notes": ("paper", apps.REPOSITORY), "mine": ("mine", apps.OWN)}

    def settings(self):
        return {"domain": "nest.test", "apps": [{"id": name, "address": address} for name, (address, _) in self.have.items()]}

    def app(self, name):
        return (apps.describe(TOML.format(name, name.title())), self.have[name][1]) if name in self.have else None

    def listed(self):
        if self.trouble:
            raise apps.AppError("GitHub is away.")
        return LISTED

    def work(self):
        return self.record

    def at_work(self):
        return self.busy

    def starting(self):
        return self.is_starting

    def start(self, request):
        self.asked.append(request)
        return self.can_start

    def ask_dashboard(self, method, path, token=None, body=None, address="", active=False):
        if self.dashboard is None:
            raise OSError
        self.calls.append((path, token, address, active))
        if path == "/api/sign-in":
            return {"right": (200, {"ok": True}, SESSION), "often": (429, {"error": "locked", "seconds": 60}, None)}.get(body["password"], (401, {"error": "wrong"}, None))
        return 200, {"signedIn": token in self.dashboard}, None


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.pi = FakePi()
        self.store = server.Store(self.pi)
        self.store.look_now()
        handler = type("Handler", (server.Handler,), {"store": self.store, "origin": "http://apps.nest.test"})
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def ask(self, method, path, body=None, token=SESSION, origin="http://apps.nest.test", **headers):
        there = HTTPConnection(*self.http.server_address, timeout=5)
        self.addCleanup(there.close)
        headers = {"Origin": origin, "Content-Type": "application/json", "X-Forwarded-For": "6.6.6.6, 10.0.0.7", **headers}
        if token:
            headers["Cookie"] = f"apps_session={token}"
        there.request(method, path, None if body is None else json.dumps(body), headers)
        answer = there.getresponse()
        self.cookie = answer.getheader("Set-Cookie")
        return answer.status, json.loads(answer.read())

    def view(self, **more):
        return self.ask("GET", "/api/apps", **more)[1]

    def test_the_list(self):
        view = self.view(token=None)
        self.assertEqual([(a["id"], a["url"], a["own"], a["available"]) for a in view["installed"]],
                         [("notes", "http://paper.nest.test", False, "1.10.0"), ("mine", "http://mine.nest.test", True, None)])
        self.assertEqual([a["id"] for a in view["listed"]], ["todo"])
        self.assertEqual(set(view["listed"][0]), {"id", "name", "description", "version", "author", "address"})      # only what the page shows
        self.assertFalse(view["signedIn"])
        self.assertTrue(self.view()["signedIn"])

    def test_without_github(self):
        self.pi.trouble = True
        self.store.look_now()
        view = self.view()
        self.assertEqual((view["problem"], len(view["listed"])), ("GitHub is away.", 1))      # it still knows the last one
        self.store.list = None
        self.assertEqual((len(self.view()["installed"]), self.view()["listed"]), (2, []))

    def test_only_the_admin_changes_something(self):
        good = {"id": "todo", "address": "todo", "data": True}
        for path in ("/api/install", "/api/move", "/api/remove", "/api/address"):
            for more, code in (({"token": None}, 401), ({"token": "b" * 43}, 401), ({"token": "x"}, 401), ({"origin": "http://notes.nest.test"}, 403),
                               ({"origin": ""}, 403), ({"Content-Type": "text/plain"}, 400)):
                with self.subTest(path, **more):
                    self.assertEqual(self.ask("POST", path, good, **more)[0], code)
        self.assertEqual(self.pi.asked, [])

    def test_only_what_makes_sense_is_asked(self):
        for path, body, code in (("/api/install", {"id": "../x", "address": "a1"}, 400), ("/api/install", {"id": 5, "address": "a1"}, 400),
                                 ("/api/install", {"id": "todo"}, 404), ("/api/install", {"id": "todo", "address": "dashboard"}, 400),
                                 ("/api/install", {"id": "todo", "address": "a.b"}, 400), ("/api/install", {"id": "todo", "address": "mine"}, 400),
                                 ("/api/move", {"id": "notes", "address": "todo"}, 400), ("/api/remove", {"id": "notes", "data": 1}, 404),
                                 ("/api/run", {"id": "notes", "address": "a1"}, 404), ("/api/install", [], 400)):
            with self.subTest(path, **{"body": body}):
                self.assertEqual(self.ask("POST", path, body)[0], code)
        self.assertEqual(self.pi.asked, [])
        self.assertEqual(self.ask("POST", "/api/address", {"id": "todo", "address": "mine"})[1], {"problem": "is already used by another app"})
        self.assertEqual(self.ask("POST", "/api/address", {"id": "todo", "address": "todo"})[1], {"problem": ""})

    def test_asking(self):
        self.assertEqual(self.ask("POST", "/api/install", {"id": "todo", "address": "lists", "more": "x"})[0], 202)
        request = self.pi.asked[0]
        self.assertRegex(request.pop("ask"), "^[0-9a-f]{32}$")
        self.assertEqual(request, {"do": "install", "id": "todo", "address": "lists"})
        self.assertEqual(self.ask("POST", "/api/remove", {"id": "notes", "data": False})[0], 409)      # one at a time
        work = self.view()["work"]
        self.assertEqual((work["state"], work["name"]), ("running", "Todo"))
        self.assertEqual(self.view(token=None)["work"], {"state": "running"})

    def test_how_it_goes(self):
        self.ask("POST", "/api/remove", {"id": "notes", "data": False})
        ask = self.pi.asked[0]["ask"]
        about = {"ask": ask, "do": "remove", "id": "notes", "name": "Notes", "at": server.time.time()}
        self.pi.record, self.pi.busy = {**about, "state": "running", "step": "Pi-hole", "percent": 30}, True
        self.assertEqual((self.view()["work"]["step"], self.view()["work"]["percent"]), ("Pi-hole", 30))
        self.pi.busy = False
        self.assertEqual(self.view()["work"]["state"], "interrupted")
        self.pi.record = {**about, "state": "failed", "error": "No.\nLook at: sudo journalctl\nWhen that's solved, run the same command again."}
        self.assertEqual((self.view()["work"]["state"], self.view()["work"]["error"]), ("failed", "No."))
        self.assertEqual(self.view(token=None)["work"], {"state": "idle"})
        self.pi.record = {**self.pi.record, "at": 5}
        self.assertEqual(self.view()["work"], {"state": "idle"})

    def test_when_it_never_starts(self):
        self.pi.can_start = False
        self.assertEqual(self.ask("POST", "/api/remove", {"id": "notes", "data": False})[0], 503)
        self.assertEqual(self.view()["work"], {"state": "idle"})
        self.pi.can_start = True
        self.pi.record = {"ask": "an earlier one", "state": "done", "do": "install", "at": server.time.time()}
        self.ask("POST", "/api/remove", {"id": "notes", "data": False})
        self.store.asked_at -= server.START_TIME + 1
        self.pi.is_starting = True
        self.assertEqual(self.view()["work"]["state"], "running")
        self.pi.is_starting = False
        for _ in range(2):
            self.assertEqual((self.view()["work"]["state"], self.view()["work"]["do"]), ("failed", "remove"))

    def test_signing_in(self):
        for password, code in (("wrong", 401), ("often", 429), (5, 400)):
            self.assertEqual(self.ask("POST", "/api/sign-in", {"password": password}, token=None)[0], code)
            self.assertIsNone(self.cookie)
        self.assertEqual(self.pi.calls[0], ("/api/sign-in", None, "10.0.0.7", False))      # so the dashboard counts for the right device
        self.assertEqual(self.ask("POST", "/api/sign-in", {"password": "right"}, token=None)[0], 200)
        self.assertEqual(self.cookie, f"apps_session={SESSION}; Path=/; HttpOnly; SameSite=Strict")
        self.view(**{"X-User-Active": "1"})
        self.assertTrue(self.pi.calls[-1][3])
        self.view()
        self.assertFalse(self.pi.calls[-1][3])
        self.ask("POST", "/api/sign-out", {})
        self.assertIn(("/api/sign-out", SESSION), [call[:2] for call in self.pi.calls])

    def test_while_the_dashboard_is_away(self):
        self.assertTrue(self.view()["signedIn"])
        self.pi.dashboard = None
        self.assertTrue(self.view()["signedIn"])      # an installation can restart it
        self.assertEqual(self.ask("POST", "/api/sign-in", {"password": "right"}, token=None), (503, {"error": "dashboard"}))
        self.store.seen = {}
        self.assertFalse(self.view()["signedIn"])
        self.assertEqual(self.ask("POST", "/api/remove", {"id": "notes", "data": False})[0], 503)
        self.assertEqual(self.pi.asked, [])


if __name__ == "__main__":
    unittest.main()
