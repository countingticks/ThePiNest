"""Run: python -m unittest -v   (works on any computer, uses the sample data)"""

import http.client
import io
import json
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import auth
import passwords
import pi
import sample
import server
import updates
import watchdog
from history import History
from pihole import Pihole, PiholeError

ORIGIN = "http://home.internal"


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.dash = sample.make(self.folder.name)
        self.dash.look()
        server.GOING_AWAY_AFTER = 0

        class Handler(server.Handler):
            dashboard = self.dash
            origins = {ORIGIN}
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.cookie = None

    def call(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=10)
        if method == "POST":
            headers = {"Origin": ORIGIN, "Content-Type": "application/json", **headers}
        if self.cookie:
            headers["Cookie"] = self.cookie
        headers = {k.replace("_", "-"): v for k, v in headers.items() if v is not None}
        conn.request(method, path, json.dumps(body if body is not None else {}) if method == "POST" else None, headers)
        res = conn.getresponse()
        data = json.loads(res.read())
        self.set_cookie = res.getheader("Set-Cookie")
        conn.close()
        return res.status, data

    def sign_in(self):
        code, _ = self.call("POST", "/api/sign-in", {"password": sample.PASSWORD})
        self.assertEqual(code, 200)
        self.cookie = self.set_cookie.split(";")[0]

    def wait(self, what, seconds=12):
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return
            time.sleep(0.05)
        self.fail("took too long")


class Api(ApiCase):
    def test_cookies_of_apps_do_not_sign_anyone_out(self):
        """They can set one with the same name for every address at home. The browser then sends both."""
        self.sign_in()
        mine, fake = self.cookie, "pinest_session=" + "x" * 43
        for cookie, answer in ((f"{fake}; {mine}", True), (f"{mine}; {fake}", True), (f'odd="; a b=\x01; {fake}; {mine}; other', True), (fake, False),
                               (f"not_{mine}", False), (f"a={mine}", False), ("; ".join([fake] * 500), False)):
            self.cookie = cookie
            self.assertIs(self.call("GET", "/api/session")[1]["signedIn"], answer, cookie[:80])
        self.cookie = f"{fake}; {mine}"
        self.assertEqual(self.call("POST", "/api/sign-out")[0], 200)
        self.assertFalse(self.call("GET", "/api/session")[1]["signedIn"])

    def test_signed_out_sees_no_private_things(self):
        code, body = self.call("GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertFalse(body["signedIn"])
        self.assertNotIn("actions", body)
        self.assertNotIn("domains", body["pihole"])
        self.assertNotIn("devices", body["pihole"])
        self.assertEqual(body["pihole"]["total"], 18432)
        self.assertEqual([s["id"] for s in body["services"]], ["pihole", "unbound", "home", "web", "dashboard"])

    def test_signed_out_can_do_nothing(self):
        self.assertEqual(self.call("GET", "/api/logs?service=home")[0], 401)
        for path, body in (("/api/restart", {"service": "home"}), ("/api/restart-pi", {}), ("/api/blocking", {"minutes": 5}), ("/api/update", {}),
                           ("/api/sign-out", {}), ("/api/password", {"current": sample.PASSWORD, "new": "battery staple"})):
            self.assertEqual(self.call("POST", path, body)[0], 401, path)
        self.assertEqual(self.dash.busy, set())
        self.assertIsNone(self.dash.pending)

    def test_signed_in(self):
        self.sign_in()
        self.assertIn("HttpOnly", self.set_cookie)
        self.assertIn("SameSite=Strict", self.set_cookie)
        _, body = self.call("GET", "/api/status")
        self.assertTrue(body["signedIn"])
        self.assertEqual(len(body["actions"]), 3)
        self.assertEqual(len(body["pihole"]["domains"]), 5)
        self.assertEqual(self.call("GET", "/api/logs?service=home")[0], 200)
        self.call("POST", "/api/sign-out")
        self.assertFalse(self.call("GET", "/api/status")[1]["signedIn"])

    def test_change_password(self):
        self.sign_in()
        other, new = self.cookie, "battery staplé"
        self.sign_in()
        change = lambda current, new: self.call("POST", "/api/password", {"current": current, "new": new})
        self.assertEqual(change("nope", new), (401, {"error": "wrong"}))
        for bad in ("too short", "x" * 201):
            self.assertEqual(change(sample.PASSWORD, bad), (400, {"error": "length"}))
        for bad in (None, 5, "", "\ud800" * 12):
            self.assertEqual(change(sample.PASSWORD, bad), (400, {"error": "body"}))
        self.assertEqual(change(sample.PASSWORD, new), (200, {"ok": True, "pihole": "changed"}))
        status = self.call("GET", "/api/status")[1]
        self.assertTrue(status["signedIn"], "whoever changed it stays signed in")
        self.assertEqual(status["actions"][0]["what"], "Changed the admin password")
        self.cookie = other
        self.assertFalse(self.call("GET", "/api/status")[1]["signedIn"], "the others don't")
        self.assertEqual(self.call("POST", "/api/sign-in", {"password": sample.PASSWORD})[0], 401)
        self.assertEqual(self.call("POST", "/api/sign-in", {"password": new})[0], 200)

    def test_guessing_the_current_password_locks_too(self):
        self.sign_in()
        codes = [self.call("POST", "/api/password", {"current": "nope", "new": "battery staple"})[0] for _ in range(6)]
        self.assertEqual(codes, [401] * 4 + [429] * 2)
        self.assertEqual(self.call("POST", "/api/sign-in", {"password": sample.PASSWORD})[0], 429)

    def test_other_origins_are_refused(self):
        self.sign_in()
        for origin in (None, "null", "http://pihole.home.internal", "http://dashboard.home.internal", "http://home.internal.evil.example"):
            self.assertEqual(self.call("POST", "/api/restart-pi", Origin=origin)[0], 403, origin)
            self.assertEqual(self.call("POST", "/api/update", Origin=origin)[0], 403, origin)
        self.assertEqual(self.call("POST", "/api/restart-pi", Content_Type="text/plain")[0], 400)
        self.assertIsNone(self.dash.pending)

    def test_only_listed_services(self):
        self.sign_in()
        for name in ("ssh.service", "caddy.service", "", None, ["home"], "home; reboot"):
            self.assertEqual(self.call("POST", "/api/restart", {"service": name})[0], 404, name)
        self.assertEqual(self.call("GET", "/api/logs?service=ssh")[0], 404)
        for minutes in (1, -5, 5.0, True, "5", None):
            self.assertEqual(self.call("POST", "/api/blocking", {"minutes": minutes})[0], 400, minutes)

    def test_attempts_are_limited_per_address(self):
        wrong = lambda ip: self.call("POST", "/api/sign-in", {"password": "nope"}, X_Forwarded_For=ip)
        for _ in range(4):
            self.assertEqual(wrong("192.168.0.9")[0], 401)
        code, body = wrong("192.168.0.9")
        self.assertEqual((code, body["seconds"]), (429, 300))
        code, _ = self.call("POST", "/api/sign-in", {"password": sample.PASSWORD}, X_Forwarded_For="192.168.0.9")
        self.assertEqual(code, 429)
        # A made-up address in front of the real one doesn't help.
        self.assertEqual(wrong("1.2.3.4, 192.168.0.9")[0], 429)
        self.assertEqual(wrong("192.168.0.10")[0], 401)

    def test_names_that_are_not_found(self):
        alerts = lambda: (self.dash.look(), [a["id"] for a in self.call("GET", "/api/status")[1]["alerts"]])[1]
        system = self.dash.system
        system.scenario = "no-encrypted-dns"
        for _ in range(server.NAMES_MISSES - 1):
            self.dash.look_at_names()
        self.assertEqual(alerts(), [], "a few lost answers aren't a problem yet")
        self.dash.look_at_names()
        self.assertEqual(alerts(), ["encryptedDns"])
        system.scenario = "no-internet"      # the reason can change
        self.dash.look_at_names()
        self.assertEqual(alerts(), ["internet"])
        system.states["unbound.service"] = "failed"
        self.dash.look()
        self.dash.look_at_names()
        self.assertEqual(alerts(), [], "the page already says what's down")
        system.states.clear()
        self.dash.look()
        for _ in range(server.NAMES_MISSES):
            self.dash.look_at_names()
        self.assertEqual(alerts(), ["internet"])
        system.scenario = "fine"
        self.dash.look_at_names()
        self.assertEqual(alerts(), [], "one answer is enough")

    def test_restart_works(self):
        self.sign_in()
        self.dash.system.set("home-down")
        self.dash.look()
        home = lambda: next(s for s in self.call("GET", "/api/status")[1]["services"] if s["id"] == "home")
        self.assertEqual(home()["state"], "failed")
        self.assertEqual(self.call("POST", "/api/restart", {"service": "home"})[0], 202)
        self.assertEqual(self.call("POST", "/api/restart", {"service": "home"})[0], 409)
        self.assertEqual(home()["state"], "restarting")
        self.wait(lambda: home()["state"] == "running")
        self.assertEqual(self.dash.actions[0]["what"], "Restarted the home page")

    def test_restart_fails(self):
        self.sign_in()
        self.dash.system.set("wont-start")
        self.call("POST", "/api/restart", {"service": "home"})
        self.wait(lambda: not self.dash.busy)
        home = next(s for s in self.dash.status(True)["services"] if s["id"] == "home")
        self.assertEqual((home["state"], home["restartFailed"]), ("failed", True))
        self.assertEqual(self.dash.actions[0]["what"], "Tried to restart the home page, it didn’t start")

    def test_pause(self):
        self.sign_in()
        self.assertEqual(self.call("POST", "/api/blocking", {"minutes": 5})[0], 200)
        view = self.call("GET", "/api/status")[1]["pihole"]
        self.assertTrue(view["paused"])
        self.assertAlmostEqual(view["pausedUntil"], time.time() + 300, delta=5)
        self.call("POST", "/api/blocking", {"minutes": 0})
        self.assertFalse(self.call("GET", "/api/status")[1]["pihole"]["paused"])

    def test_restarting_the_pi_is_logged_after_it_comes_back(self):
        self.sign_in()
        self.assertEqual(self.call("POST", "/api/restart-pi")[0], 202)
        self.assertEqual(self.call("GET", "/api/status")[1]["goingAway"], "pi")
        self.dash.close()

        def start(boot):
            system = sample.SampleSystem()
            system.boot = boot
            return server.Dashboard(system, sample.SamplePihole(system), sample.services(),
                                    self.folder.name, self.folder.name)
        saved = self.dash.state_file.read_text(encoding="utf-8")
        after = start("a new boot")
        self.assertEqual(after.actions[0]["what"], "Restarted the Pi")
        self.assertIsNone(after.pending)
        self.assertTrue(after.auth.check(self.cookie.split("=", 1)[1], False), "still signed in after a restart")
        self.assertNotIn(self.cookie.split("=", 1)[1], saved)
        self.dash.state_file.write_text(saved, encoding="utf-8")
        self.assertEqual(start(self.dash.boot).actions[0]["what"], "Tried to restart the Pi, it didn’t restart")

    def test_two_slow_answers_count_as_not_answering(self):
        home = lambda: next(s["state"] for s in self.dash.status(False)["services"] if s["id"] == "home")
        self.dash.system.scenario = "unanswering"
        self.dash.look()
        self.assertEqual(home(), "running")
        self.dash.look()
        self.assertEqual(home(), "unanswering")

    def test_bad_requests(self):
        self.assertEqual(self.call("GET", "/api/history?range=1y")[0], 400)
        self.assertEqual(self.call("GET", "/etc/passwd")[0], 404)
        self.assertEqual(self.call("POST", "/api/sign-in", ["x"])[0], 400)
        self.assertEqual(self.call("POST", "/api/sign-in", {"password": "x" * 5000})[0], 400)


    def test_gave_up(self):
        self.dash.system.set("gave-up")
        sample.save_watchdog(self.dash, True)
        self.dash.look()
        home = lambda: next(s for s in self.call("GET", "/api/status")[1]["services"] if s["id"] == "home")
        self.assertFalse(home()["gaveUp"], "one slow answer isn't a problem yet")
        self.dash.look()
        self.assertEqual((home()["state"], home()["gaveUp"]), ("unanswering", True))
        self.assertNotIn("actions", self.call("GET", "/api/status")[1])
        self.sign_in()
        self.assertEqual(self.call("GET", "/api/status")[1]["actions"][0]["what"], "Gave up on the home page after 3 restarts")
        self.dash.watchdog_file.write_text("broken")
        self.assertFalse(home()["gaveUp"])


class UpdateTest(ApiCase):
    def setUp(self):
        super().setUp()
        self.system = self.dash.system
        self.system.start_update = self.start_update
        self.starts, self.unit_works = 0, True

    def start_update(self, *args):
        self.assertEqual(args, ())
        self.starts += 1
        return self.unit_works

    def scenario(self, name):
        self.system.set(name)
        self.dash.updating = updates.Updates(self.system)
        self.dash.updating.ask()

    def update(self):
        return self.call("GET", "/api/status")[1]["update"]

    def test_everyone_sees_a_new_version_but_nothing_more(self):
        self.assertIsNone(self.update()["available"])
        for name, state in (("new-version", "idle"), ("update-failed", "idle"), ("update-interrupted", "idle"), ("updating", "running")):
            self.scenario(name)
            self.assertEqual(self.update(), {"version": "0.2.0", "available": "0.3.0", "state": state,
                                             "notes": "https://github.com/countingticks/ThePiNest/releases/tag/v0.3.0"})

    def test_starting_one(self):
        self.sign_in()
        self.assertEqual(self.call("POST", "/api/update")[0], 409, "there's nothing to install")
        self.scenario("new-version")
        body = {"version": "0.0.1", "url": "http://evil.example", "unit": "ssh.service", "options": ["--any-machine"]}
        self.assertEqual(self.call("POST", "/api/update", body)[0], 202)      # start_update got none of it
        for path, body in (("/api/update", {}), ("/api/restart-pi", {}), ("/api/restart", {"service": "home"})):
            self.assertEqual(self.call("POST", path, body)[0], 409, path)
        self.assertEqual((self.starts, self.update()["state"], self.update()["step"]), (1, "running", None))
        self.system.working = True
        self.system.note(state="running", step="Pi-hole", percent=41)
        self.assertEqual((self.update()["step"], self.update()["percent"]), ("Pi-hole", 41))
        self.system.installed = "0.3.0"
        self.system.note(state="done", percent=100)
        self.system.working = False
        now = self.call("GET", "/api/status")[1]
        self.assertEqual((now["update"]["state"], now["update"]["available"], now["actions"][0]["what"]), ("done", None, "Updated ThePiNest to 0.3.0"))

    def test_one_that_never_shows_up(self):
        self.sign_in()
        self.scenario("new-version")
        self.unit_works = False
        self.assertEqual(self.call("POST", "/api/update")[0], 503)
        self.assertEqual((self.update()["state"], self.update()["error"]), ("failed", None))
        self.unit_works = True
        self.assertEqual(self.call("POST", "/api/update")[0], 202)
        self.dash.updating.asked -= updates.START_TIME + 1
        self.system.working = True      # the unit runs, but hasn't said anything yet
        self.assertEqual(self.update()["state"], "running")
        self.system.working = False
        self.assertEqual(self.update()["state"], "failed")
        self.system.note(state="done")       # later, in a terminal
        self.system.installed = "0.3.0"
        self.assertEqual(self.update()["state"], "done")

    def test_after_one_that_failed_or_was_interrupted(self):
        self.sign_in()
        self.scenario("update-failed")
        now = self.update()
        self.assertEqual((now["state"], now["back"]), ("failed", True))
        self.assertIn("0.2.0 is back", now["error"])
        self.assertNotIn("sudo pinest update", now["error"])
        self.assertEqual(self.dash.status(True)["actions"][0]["what"], "Tried to update ThePiNest to 0.3.0, 0.2.0 is back")
        self.dash.updating.newest = "0.3.1"      # not worth mentioning any more
        self.assertEqual((self.update()["state"], self.update()["available"]), ("idle", "0.3.1"))
        self.scenario("update-interrupted")
        self.assertEqual(self.update()["state"], "interrupted")
        self.dash.updating.newest = None         # it can be finished without GitHub
        self.assertEqual(self.call("POST", "/api/update")[0], 202)

    def test_a_result_is_old_after_a_day(self):
        self.sign_in()
        self.scenario("updated")
        self.assertEqual(self.update()["state"], "done")
        self.system.record["at"] -= 25 * 3600
        self.assertEqual(self.update()["state"], "idle")

    def test_github_is_asked_once_a_day(self):
        answers = ["0.3.0", None, "0.4.0"]
        self.system.newest_release = lambda: answers.pop(0)
        checks = updates.Updates(self.system)
        self.assertTrue(checks.ask())
        checks = updates.Updates(self.system, json.loads(json.dumps(checks.to_save())))      # the dashboard restarted
        self.assertFalse(checks.ask())
        with mock.patch("time.time", return_value=time.time() + updates.ASK_EVERY):
            self.assertTrue(checks.ask())
            self.assertEqual(checks.newest, "0.3.0", "no answer changes nothing")
            self.assertFalse(checks.ask())
        with mock.patch("time.time", return_value=time.time() - 30 * 24 * 3600):
            self.assertTrue(checks.ask(), "the clock was wrong before")
        self.assertEqual(checks.newest, "0.4.0")
        for saved in (None, [], {"newest": "<b>"}, {"newest": 5}):
            self.assertIsNone(updates.Updates(self.system, saved).newest)

    def test_what_github_says(self):
        for body, version in ((b'{"tag_name": "v1.2.3"}', "1.2.3"), (b'{"tag_name": "v1.2.3/../x"}', None), (b"[]", None), (b"<html>", None)):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body)):
                self.assertEqual(updates.newest_release(), version)
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no internet")):
            self.assertIsNone(updates.newest_release())

    def test_files(self):
        self.assertRegex(updates.installed_version(), r"^\d+\.\d+\.\d+$")
        file = Path(self.folder.name) / "record"
        self.assertIsNone(updates.installed_version(file))
        self.assertEqual(updates.read_record(file), {})
        for text, good in (("{", False), ("[]", False), ('{"state": "done"}', False), ('{"state": "done", "at": 5}', True)):
            file.write_text(text)
            self.assertEqual(bool(updates.read_record(file)), good)


class WatchdogTest(unittest.TestCase):
    """A made-up system with one service, which hangs until told otherwise."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "watchdog.json"
        self.state, self.since, self.healthy, self.restarts = "running", 1, False, 0
        self.dog = self.start()

    def start(self):
        return watchdog.Watchdog(self, [{"id": "app", "the": "the app", "unit": "app.service", "check": "x"}], self.file)

    def units(self, names):
        return {n: (self.state, self.since) for n in names}

    def answers(self, url, timeout):
        return self.healthy

    def restart_unit(self, unit, wait=True):
        self.assertFalse(wait)
        self.restarts += 1
        self.since += 1
        return True

    def look(self, times):
        for _ in range(times):
            self.dog.look()

    def test_gives_up_after_three_restarts(self):
        self.look(2)
        self.assertEqual(self.restarts, 0)
        self.look(1)
        self.assertEqual(self.restarts, 1)
        self.look(50)
        self.assertEqual(self.restarts, 3)
        saved = watchdog.read_state(self.file)
        self.assertEqual(saved["services"]["app"], {"restarts": 3, "gaveUp": True})
        self.assertEqual([e["what"] for e in saved["events"]], ["Gave up on the app after 3 restarts"]
                         + ["Restarted the app automatically, it wasn’t answering"] * 3)
        self.dog = self.start()
        self.look(20)
        self.assertEqual(self.restarts, 3, "still given up after the watchdog itself restarts")

    def test_starts_again_once_healthy_for_a_while(self):
        self.look(30)
        self.healthy = True
        self.look(1)
        self.assertFalse(watchdog.read_state(self.file)["services"]["app"]["gaveUp"])
        self.look(watchdog.STEADY)
        self.healthy = False
        self.look(3)
        self.assertEqual(self.restarts, 4)

    def test_working_briefly_does_not_reset_the_count(self):
        for _ in range(20):
            self.healthy = False
            self.look(3)
            self.healthy = True
            self.look(2)
        self.assertEqual(self.restarts, 3)

    def test_a_few_misses_are_fine(self):
        for _ in range(10):
            self.healthy = False
            self.look(2)
            self.healthy = True
            self.look(1)
        self.assertEqual(self.restarts, 0)

    def test_leaves_stopped_services_alone(self):
        for self.state in ("stopped", "failed", "starting", "missing"):
            self.look(10)
        self.assertEqual(self.restarts, 0)

    def test_stopped_during_the_check(self):
        self.look(2)
        looks = iter([("running", 1), ("stopped", 2)])
        self.units = lambda names: {names[0]: next(looks)}
        self.look(1)
        self.assertEqual(self.restarts, 0)


class Checks(unittest.TestCase):
    def test_tcp(self):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
            self.assertTrue(pi.Pi.answers(None, f"tcp://127.0.0.1:{port}", 1))
        self.assertFalse(pi.Pi.answers(None, f"tcp://127.0.0.1:{port}", 1))

    def test_dns(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            url = f"dns://127.0.0.1:{s.getsockname()[1]}"
            self.assertFalse(pi.Pi.answers(None, url, 0.2), "listening but silent")
            s.recvfrom(512)

            def reply():
                data, who = s.recvfrom(512)
                s.sendto(data, who)
            threading.Thread(target=reply, daemon=True).start()
            self.assertTrue(pi.Pi.answers(None, url, 2))

    def test_names_on_the_internet(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            asked, codes = [], [0, 3, 2, 5]      # fine, no such name, no answer from the internet, refused

            def reply():
                for code in codes:
                    data, who = s.recvfrom(512)
                    asked.append(data[12:])
                    s.sendto(data[:3] + bytes([0x80 | code]) + data[4:], who)
            threading.Thread(target=reply, daemon=True).start()
            finds = lambda timeout=2: pi.Pi.finds_names(None, "127.0.0.1", s.getsockname()[1], timeout)
            self.assertEqual([finds() for _ in codes], [True, True, False, False])
            self.assertFalse(finds(0.2), "silent")
        self.assertEqual(len(set(asked)), 4, "never the same name, or a memory could answer")
        self.assertTrue(all(a.endswith(b"\x07example\x03com\0\0\x01\0\x01") for a in asked))

    def test_why_names_are_not_found(self):
        def why(*open_ports, encrypted=True, providers=("192.0.2.1", "192.0.2.2")):
            with mock.patch("pi.accepts", lambda address, port, timeout: address == "192.0.2.2" and port in open_ports):
                return pi.Pi.why_no_names(None, providers, encrypted)
        self.assertEqual(why(), "internet")
        self.assertEqual(why(443), "encryptedDns")
        self.assertEqual(why(443, 853), "lookups")
        self.assertEqual(why(853), "lookups")
        self.assertEqual(why(443, encrypted=False), "lookups")
        self.assertEqual(why(encrypted=False), "internet")
        self.assertEqual(why(providers=()), "lookups")


class AuthTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "password"
        self.file.write_text(auth.hash_password("correct horse"))
        self.now = 1000.0
        self.auth = auth.Auth(self.file, clock=lambda: self.now)

    def test_session_ends_without_activity(self):
        _, token = self.auth.sign_in("a", "correct horse")
        self.now += auth.IDLE_LIMIT - 1
        self.assertTrue(self.auth.check(token, active=True))
        self.now += auth.IDLE_LIMIT - 1
        self.assertTrue(self.auth.check(token, active=False))
        self.now += 2
        self.assertFalse(self.auth.check(token, active=True))

    def test_new_password_ends_sessions(self):
        _, old = self.auth.sign_in("a", "correct horse")
        self.file.write_text(auth.hash_password("battery staple"))
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "wrong")
        self.assertEqual(self.auth.sign_in("a", "battery staple")[0], "ok")
        self.assertFalse(self.auth.check(old, True))

    def test_password_that_cannot_be_saved(self):
        _, token = self.auth.sign_in("a", "correct horse")
        with mock.patch.object(self.auth, "_store", side_effect=PermissionError):
            self.assertEqual(self.auth.change_password("a", token, "correct horse", "battery staple", lambda *_: "changed"),
                             ("failed", "save"))
        self.assertTrue(self.auth.check(token, True))
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "ok")

    def test_pihole_decides_what_the_password_is(self):
        in_pihole = ["correct horse"]
        self.auth.ask_pihole = lambda password: in_pihole[0] and ("right" if password == in_pihole[0] else "wrong")
        _, old = self.auth.sign_in("a", "correct horse")
        in_pihole[0] = "short"      # someone changed it there
        self.assertEqual(self.auth.sign_in("a", "nope")[0], "wrong")
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "wrong", "the old one stops at once")
        self.assertTrue(self.auth.check(old, True))
        result, new = self.auth.sign_in("a", "short")
        self.assertEqual(result, "ok")
        self.assertTrue(self.auth.check(new, True))
        self.assertFalse(self.auth.check(old, True), "the others are signed out")
        for in_pihole[0] in (None, ""):      # it can't tell
            self.assertEqual(self.auth.sign_in("a", "short")[0], "ok")
            self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "wrong")

    def test_no_password_in_pihole_opens_nothing(self):
        self.auth.ask_pihole = lambda password: "none"
        self.assertEqual(self.auth.sign_in("a", "nope")[0], "wrong")
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "ok")

    def test_a_moment_of_refusing_is_forgiven(self):
        answers = ["wrong", "right"]
        self.auth.ask_pihole = lambda password: answers.pop(0)
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "ok")

    def test_changing_both_or_nothing(self):
        _, token = self.auth.sign_in("a", "correct horse")
        for told in ("unavailable", "two-step"):
            self.assertEqual(self.auth.change_password("a", token, "correct horse", "battery staple", lambda *_: told), ("failed", told))
            self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "ok")
        self.assertEqual(self.auth.change_password("a", token, "correct horse", "battery staple", lambda *_: "changed"), ("ok", "changed"))
        self.assertEqual(self.auth.sign_in("a", "battery staple")[0], "ok")

    def test_separate_passwords_stay_separate(self):
        self.auth.ask_pihole = lambda password: "right" if password == "in pi-hole" else "wrong"
        self.file.write_text(auth.hash_password("correct horse") + "\nseparate\n")
        self.assertEqual(self.auth.sign_in("a", "in pi-hole")[0], "wrong")
        _, token = self.auth.sign_in("a", "correct horse")
        self.assertEqual(self.auth.change_password("a", token, "correct horse", "battery staple", None), ("ok", "separate"))
        self.assertEqual(self.auth.sign_in("a", "in pi-hole")[0], "wrong")
        self.assertEqual(self.auth.sign_in("a", "battery staple")[0], "ok")

    def test_guesses_for_pihole_are_limited_too(self):
        asked = []
        self.auth.ask_pihole = asked.append
        for _ in range(9):
            self.auth.sign_in("a", "nope")
        self.assertEqual(len(asked), auth.MAX_ATTEMPTS)

    def test_lock_ends(self):
        for _ in range(auth.MAX_ATTEMPTS):
            self.auth.sign_in("a", "nope")
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "locked")
        self.now += auth.LOCK_FOR
        self.assertEqual(self.auth.sign_in("a", "correct horse")[0], "ok")

    def test_no_password_yet(self):
        self.file.unlink()
        self.assertEqual(self.auth.sign_in("a", "")[0], "setup")


class Parsing(unittest.TestCase):
    def test_throttled(self):
        self.assertFalse(any(pi.parse_throttled("throttled=0x0\n").values()))
        self.assertEqual(pi.parse_throttled("throttled=0x50005"), {
            "lowVoltageNow": True, "slowedNow": True, "lowVoltageSinceBoot": True, "slowedSinceBoot": True})
        self.assertTrue(pi.parse_throttled("throttled=0x10000")["lowVoltageSinceBoot"])
        self.assertIsNone(pi.parse_throttled("VCHI initialization failed"))

    def test_units(self):
        units = pi.parse_units("Id=a.service\nLoadState=loaded\nActiveState=active\nSubState=running\n"
                               "StateChangeTimestamp=@1797863490\n\nId=b.service\nLoadState=not-found\n"
                               "ActiveState=inactive\nSubState=dead\nStateChangeTimestamp=\n")
        self.assertEqual(pi.unit_state(units["a.service"]), ("running", 1797863490))
        self.assertEqual(pi.unit_state(units["b.service"]), ("missing", None))
        self.assertEqual(pi.unit_state({"LoadState": "loaded", "ActiveState": "activating", "SubState": "auto-restart"})[0], "failed")
        self.assertEqual(pi.unit_state({"LoadState": "loaded", "ActiveState": "activating", "SubState": "start-pre"})[0], "starting")

    def test_journal(self):
        now = int(time.time() * 1e6)
        text = "\n".join([json.dumps({"__REALTIME_TIMESTAMP": str(now), "MESSAGE": "hello"}),
                          json.dumps({"__REALTIME_TIMESTAMP": str(now), "MESSAGE": [104, 105]}), "not json"])
        lines = pi.parse_journal(text)
        self.assertEqual([line.split(" ", 1)[1] for line in lines], ["hello", "hi"])

    def test_newer_kernel(self):
        running = "6.18.65+rpt-rpi-2712"
        self.assertFalse(pi.newer_kernel(running, [running, "6.18.65+rpt-rpi-v8", "6.12.1+rpt-rpi-2712", "6.19.1+rpt-rpi-v8"]))
        self.assertTrue(pi.newer_kernel(running, [running, "6.18.100+rpt-rpi-2712"]))

    def test_alerts(self):
        fine = {"temp": 48.0, "cpu": 2, "memory": 5, "memoryTotal": 80, "disk": 6, "diskTotal": 469}
        find = lambda r=None, cpu=(), power=None, fan=False, wifi=None: [
            (a["id"], a["level"]) for a in server.find_alerts({**fine, **(r or {})}, cpu, power, fan, wifi)]
        self.assertEqual(find(), [])
        self.assertEqual(find({"temp": 69.9}), [])
        self.assertEqual(find({"temp": 70.0}), [("temp", "warning")])
        self.assertEqual(find({"temp": None}), [])
        self.assertEqual(find({"temp": 72, "disk": 440}), [("disk", "problem"), ("temp", "warning")])
        self.assertEqual(find(cpu=[95] * 4), [])
        self.assertEqual(find(cpu=[95, 95, 80, 95, 95]), [])
        self.assertEqual(find(cpu=[95] * 5), [("cpu", "warning")])
        self.assertEqual(find(power=pi.parse_throttled("throttled=0x50000")), [("lowVoltage", "warning"), ("slowed", "warning")])
        self.assertEqual(find(fan=True, wifi=-81), [("fan", "warning"), ("wifi", "warning")])
        alerts = server.find_alerts({**fine, "temp": 85}, (), None, False, None, "internet")
        self.assertEqual([a["id"] for a in alerts], ["internet", "temp"], "what everyone notices comes first")


class HistoryTest(unittest.TestCase):
    def test_saved_in_batches_and_read_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.csv"
            now = [1_800_000_000.0]
            history = History(path, clock=lambda: now[0])
            values = {"temp": 48.0, "cpu": 2.0, "memory": 100, "disk": 200}
            for _ in range(14):
                now[0] += 60
                history.add(values)
            self.assertFalse(path.exists())
            now[0] += 60
            history.add({**values, "temp": None})
            self.assertEqual(len(path.read_text().splitlines()), 15)
            with open(path, "a") as f:
                f.write("18000009")                 # cut short by a power loss
            again = History(path, clock=lambda: now[0])
            self.assertEqual(len(again.samples), 15)
            self.assertEqual(len(again.get("1h")["points"]), 15)
            now[0] -= 600                            # clock behind after a boot
            again.add(values)
            self.assertEqual(len(again.samples), 15)
            now[0] += 8 * 24 * 3600
            again.add(values)
            self.assertEqual(len(again.samples), 1)


class PasswordsTest(unittest.TestCase):
    """One password for the dashboard and Pi-hole's page, against a stand-in for Pi-hole."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.first = Path(folder.name) / "pihole-password"
        self.password, self.commands, self.refuses, self.saved = "old", [], False, {}
        self.slow = 2      # sign-ins before Pi-hole notices a password that was just set
        for name, value in (("FIRST_PIHOLE_PASSWORD", self.first), ("pihole", self.api), ("pihole_setting", self.setting),
                            ("save", self.saved.__setitem__), ("time", mock.Mock())):
            patch = mock.patch.object(passwords, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def setting(self, key, *value):
        self.commands.append(value)
        if key == passwords.PIHOLE_HASH:
            self.password = value[0].removeprefix("hash of ") if value else self.password
        else:
            self.password = value[0]
        return f"hash of {self.password}"

    def api(self, method, path, body=None, sid=None):
        if (method, path) == ("POST", "/auth"):
            self.slow -= 1
            if body["password"] != self.password or self.slow >= 0:
                raise urllib.error.HTTPError(path, 401, "", {}, None)
            return {"session": {"valid": True, "sid": "s1"}}
        if (method, path) == ("PATCH", "/config"):
            if self.refuses:
                raise urllib.error.HTTPError(path, 403, "", {}, None)
            self.password = body["config"]["webserver"]["api"]["password"]
        return {}

    def choose(self, pihole_too):
        with mock.patch.object(passwords.sys, "stdin", mock.Mock(**{"buffer.read.return_value": b"correct horse"})), \
                mock.patch("builtins.print"):
            self.result = passwords.set_admin(pihole_too)
        self.assertTrue(auth.verify_password("correct horse", self.saved["password"].split()[0]))

    def test_same_password_for_both(self):
        self.choose(True)
        self.assertEqual(self.password, "correct horse")
        self.assertNotIn("correct horse", str(self.commands), "other users can see commands")

    def test_the_app_password(self):
        for answer, code in ((True, 0), (False, 2), (None, 3)):
            self.saved.pop("pihole-password", None)
            with mock.patch.object(passwords.sys, "stdin", mock.Mock(**{"buffer.read.return_value": b"app"})), \
                    mock.patch.object(passwords, "pihole_accepts", return_value=answer):
                self.assertEqual(passwords.set_app_password(), code)
            self.assertEqual(self.saved.get("pihole-password"), None if code == 2 else "app")

    def test_only_the_dashboard(self):
        self.choose(False)
        self.assertEqual((self.password, self.commands), ("old", []))

    def test_a_random_one_is_replaced(self):
        self.first.write_text("random")
        self.choose(True)
        self.assertEqual(self.password, "correct horse")
        self.assertFalse(self.first.exists(), "the random one doesn't work any more")

    def test_the_first_one_from_setup(self):
        def send(text, pihole_too):
            with mock.patch.object(passwords.sys, "stdin", mock.Mock(buffer=io.BytesIO(text.encode()))):
                return passwords.set_admin(pihole_too)
        self.assertEqual(send("short", True), 1)
        self.assertEqual(self.saved, {})
        self.assertEqual((send("correct horse", False), self.password), (0, "old"))
        self.assertTrue(self.saved["password"].endswith("\nseparate"))
        self.assertTrue(auth.verify_password("correct horse", self.saved["password"].split()[0]))
        self.assertEqual((send("battery staplé", True), self.password), (0, "battery staplé"))
        self.assertNotIn("separate", self.saved["password"])
        self.refuses = True
        self.assertEqual((send("correct horse", True), self.password), (1, "battery staplé"))
        self.assertTrue(self.saved["password"].endswith("\nseparate"))

    def test_pihole_keeps_its_old_password_when_it_fails(self):
        self.refuses = True
        self.first.write_text("random")
        self.choose(True)
        self.assertEqual(self.password, "old")
        self.assertTrue(self.first.exists())


class PiholeTest(unittest.TestCase):
    """Against a small stand-in that answers like Pi-hole's API."""

    def setUp(self):
        test = self
        self.sid, self.logins, self.blocking, self.calls = "sid-1", 0, {"blocking": "enabled", "timer": None}, []

        class Fake(BaseHTTPRequestHandler):
            def reply(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                test.calls.append(self.path)
                if self.headers.get("X-FTL-SID") != test.sid:
                    return self.reply(401, {})
                if self.path == "/api/dns/blocking":
                    return self.reply(200, test.blocking)
                if "/summary" in self.path:
                    return self.reply(200, {"sum_queries": 200, "sum_blocked": 33, "percent_blocked": 16.5, "total_clients": 2})
                if "/top_domains" in self.path:
                    return self.reply(200, {"domains": [{"domain": "ads.example", "count": 9}]})
                blocked = "blocked=true" in self.path
                self.reply(200, {"clients": [{"ip": "192.168.0.2", "name": "", "count": 5 if blocked else 1}] + (
                    [] if blocked else [{"ip": "192.168.0.3", "name": "tv", "count": 4}])})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/auth":
                    test.logins += 1
                    if test.two_step and body["password"] == test.page_password:
                        return self.reply(400, {"error": {"key": "bad_request", "message": "No 2FA token found in JSON payload"}})
                    if not test.page_password:       # everything is "valid" then
                        return self.reply(200, {"session": {"valid": True, "sid": None, "message": "password incorrect"}})
                    ok = body["password"] in ("app", test.page_password)
                    kind = "app-password" if body["password"] == "app" else "password"
                    return self.reply(200 if ok else 401, {"session": {
                        "valid": ok, "sid": test.sid if ok else None, "message": f"{kind} {'correct' if ok else 'incorrect'}"}})
                test.blocking = {"blocking": "enabled" if body["blocking"] else "disabled", "timer": body.get("timer")}
                self.reply(200, test.blocking)

            def do_PATCH(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if test.read_only:
                    return self.reply(403, {})
                test.page_password = body["config"]["webserver"]["api"]["password"]
                self.reply(200, {})

            def do_DELETE(self):
                self.reply(200, {})

            def log_message(self, *args):
                pass
        self.page_password, self.read_only, self.two_step = "correct horse", False, False
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "pihole-password"
        self.pihole = Pihole("http://127.0.0.1:%d" % self.http.server_address[1], self.file)

    def test_numbers_and_pause(self):
        self.pihole.refresh()
        self.assertEqual(self.pihole.view, {"state": "setup"})
        self.file.write_text("app\n")
        self.pihole.refresh()
        view = self.pihole.view
        self.assertEqual((view["total"], view["blocked"], view["percent"], view["paused"]), (200, 33, 16.5, False))
        self.assertEqual(view["devices"], [{"name": "192.168.0.2", "count": 6}, {"name": "tv", "count": 4}])
        self.sid = "sid-2"                          # Pi-hole restarted and forgot the session
        self.pihole.set_blocking(False, 300)
        self.pihole.refresh()
        self.assertEqual(self.logins, 2)
        self.assertTrue(self.pihole.view["paused"])
        self.pihole.set_blocking(True, 0)
        self.assertEqual(self.blocking, {"blocking": "enabled", "timer": None})

    def test_change_the_password_of_its_page(self):
        change = lambda current: self.pihole.change_password(current, "battery staple")
        self.assertEqual(change("something else"), "unavailable")
        self.read_only = True
        self.assertEqual((change("correct horse"), self.page_password), ("unavailable", "correct horse"))
        self.read_only, self.two_step = False, True
        self.assertEqual((change("correct horse"), self.page_password), ("two-step", "correct horse"))
        self.two_step = False
        self.assertEqual((change("correct horse"), self.page_password), ("changed", "battery staple"))
        self.page_password = ""
        self.assertEqual((change("anything"), self.page_password), ("none", ""))

    def test_what_it_says_about_a_password(self):
        check = self.pihole.check_password
        self.assertEqual([check(p) for p in ("correct horse", "nope", "app")], ["right", "wrong", "wrong"])
        self.two_step = True
        self.assertEqual([check(p) for p in ("correct horse", "nope")], ["right", "wrong"])
        self.two_step, self.page_password = False, ""
        self.assertEqual(check("anything"), "none", "without a password Pi-hole calls everything valid")

    def test_wrong_app_password_is_not_hammered(self):
        self.file.write_text("wrong")
        for _ in range(4):
            self.pihole.refresh()
        self.assertEqual((self.logins, self.pihole.view), (1, {"state": "loading"}))     # maybe its settings are changing
        with mock.patch("pihole.RETRY_LOGIN_SOON", 0):
            for _ in range(4):
                self.pihole.refresh()
        self.assertEqual((self.logins, self.pihole.view), (2, {"state": "refused"}))
        self.file.write_text("app")
        self.pihole.refresh()
        self.assertEqual(self.pihole.view["state"], "ok")

    def test_down(self):
        self.file.write_text("app")
        self.http.shutdown()
        self.http.server_close()
        self.pihole.refresh()
        self.assertEqual(self.pihole.view, {"state": "unavailable"})
        self.assertIsNone(self.pihole.check_password("correct horse"))
        self.assertEqual(self.pihole.change_password("correct horse", "battery staple"), "unavailable")
        with self.assertRaises(PiholeError):
            self.pihole.set_blocking(True)


if __name__ == "__main__":
    unittest.main()
