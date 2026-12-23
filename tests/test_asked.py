"""What the apps page may ask for, and that everything else changes nothing."""

import json
import os
from unittest import mock

from pinest import apps, asked, store
from pinest.asked import REQUEST
from pinest.install import InstallError
from pinest.machine import APP_WORK
from tests.test_apps import AppPiTest, files

ASK = "0123456789abcdef" * 2
ENTRY = {"id": "todo", "name": "To-dos", "version": "1.0.0", "address": "todo"}


class AskedTest(AppPiTest):
    def setUp(self):
        super().setUp()
        self.pi.write("/sys/fs/cgroup/cgroup.controllers", "cpu memory pids\n")
        self.pi.path("/var/lib/pinest-store").mkdir(parents=True, exist_ok=True)
        self.listed, self.archive = [ENTRY, {**ENTRY, "id": "notes", "address": "notes"}], files()
        for name, fake in (("listed", lambda **_: self.answer()), ("download", lambda entry: self.archive)):
            patch = mock.patch.object(store, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(asked.apart, "start", lambda installer, work: work)
        patch.start()
        self.addCleanup(patch.stop)

    def answer(self):
        if self.listed is None:
            raise apps.AppError("GitHub is away.")
        return self.listed

    def ask(self, text=None, **request):
        self.pi.path(REQUEST).write_text(json.dumps({"ask": ASK, **request}) if text is None else text, encoding="utf-8")
        change = self.changer()
        asked.run(change.i, change)

    def record(self):
        return json.loads(self.pi.read(APP_WORK))

    def everything(self):
        return {p.relative_to(self.pi.root).as_posix(): p.read_bytes() for p in self.pi.root.rglob("*") if p.is_file() and p.name not in ("request.json", "app-work.json")}

    def refused(self, why, *args, **request):
        before = self.everything()
        with self.assertRaisesRegex(InstallError, why):
            self.ask(*args, **request)
        self.assertEqual(self.everything(), before)

    def test_install_move_and_remove(self):
        self.ask(do="install", id="todo", address="lists")
        record = self.record()
        self.assertEqual([record[key] for key in ("state", "ask", "do", "name", "address", "percent", "error")], ["done", ASK, "install", "To-dos", "lists", 100, None])
        self.assertEqual(apps.origin(self.pi, "todo"), apps.REPOSITORY)
        self.assertIn('address = "lists"', self.pi.read("/etc/pinest/pinest.toml"))
        self.assertIn('"address": "lists"', self.pi.read("/etc/pinest/generated/apps.json"))
        self.saved("Milk")
        self.listed = None      # moving and removing don't need GitHub
        self.ask(do="move", id="todo", address="todo")
        self.assertIn('address = "todo"', self.pi.read("/etc/pinest/pinest.toml"))
        self.ask(do="remove", id="todo", data=False)
        self.assertNotIn("todo", self.pi.read("/etc/pinest/pinest.toml"))
        self.assertEqual(self.saved(), "Milk")
        self.listed = [ENTRY]
        self.ask(do="install", id="todo", address="todo")
        self.assertEqual(self.saved(), "Milk")
        self.ask(do="remove", id="todo", data=True)
        self.assertIsNone(self.saved())
        self.assertEqual(self.installer().plan(), [])

    def test_a_request_that_is_not_one(self):
        good = {"ask": ASK, "do": "install", "id": "todo", "address": "todo"}
        for bad in ("", "[]", "null", "{", "x" * 3000, "[" * 1900, *(json.dumps({**good, **change}) for change in (
                {"do": "run"}, {"do": ["install"]}, {"do": None}, {"id": "../../etc"}, {"id": "todo\n"}, {"id": 5}, {"id": "Todo"}, {"ask": "x"}, {"ask": ASK + "\n"},
                {"address": 5}, {"address": None}, {"from": "/tmp/x"}, {"url": "http://evil"}, {"do": "remove"}, {"do": "remove", "data": "yes"}, {"do": "update"}, {"id": "pihole"}, {"do": "update", "id": "pihole"})), *(json.dumps({"ask": ASK, **more})
                for more in ({"do": "update", "id": "todo"}, {"do": "remove", "id": "pihole", "data": True}, {"do": "move", "id": "pihole", "address": "x"}))):
            with self.subTest(bad[:80]):
                self.refused("isn't possible", bad)
        self.assertIsNone(self.pi.read(APP_WORK))      # nothing of it is repeated

    def test_a_request_that_leads_elsewhere(self):
        self.pi.path(REQUEST).unlink(missing_ok=True)
        with self.assertRaisesRegex(InstallError, "isn't possible"):
            asked.read_request(self.pi)
        self.pi.path(REQUEST).mkdir()
        with self.assertRaisesRegex(InstallError, "isn't possible"):
            asked.read_request(self.pi)
        self.pi.path(REQUEST).rmdir()
        if hasattr(os, "mkfifo"):
            secret = self.pi.path("/etc/secret")
            secret.write_text(json.dumps({"ask": ASK, "do": "remove", "id": "todo", "data": True}))
            self.pi.path(REQUEST).symlink_to(secret)
            with self.assertRaisesRegex(InstallError, "isn't possible"):
                asked.read_request(self.pi)
            self.pi.path(REQUEST).unlink()
            os.mkfifo(self.pi.path(REQUEST))
            with self.assertRaisesRegex(InstallError, "isn't possible"):
                asked.read_request(self.pi)

    def test_what_is_refused(self):
        self.refused("isn't in the list", do="install", id="other", address="other")
        for address, why in (("dashboard", "uses that itself"), ("apps", "uses that itself"), ("a.b", "must be a name"), ("notes", "belongs to an app"), ("x\n", "must be a name"),
                             ("x" * 500, "The address you chose")):
            with self.subTest(address):
                self.refused(why, do="install", id="todo", address=address)
        self.refused("isn't possible", do="move", id="todo", address="todo")
        self.refused("isn't possible", do="remove", id="todo", data=True)
        self.assertEqual((self.record()["state"], self.record()["ask"]), ("failed", ASK))
        self.listed = None
        self.refused("GitHub is away", do="install", id="todo", address="todo")
        self.listed = [ENTRY]
        self.pi.write("/sys/fs/cgroup/cgroup.controllers", "cpu\n")
        self.refused("memory limits", do="install", id="todo", address="todo")

    def test_your_own_app_stays(self):
        self.install()
        self.refused("from your own folder", do="install", id="todo", address="todo")

    def test_one_that_does_not_start(self):
        self.archive = files(program="broken")
        with self.assertRaisesRegex(InstallError, "taken out again"):
            self.ask(do="install", id="todo", address="todo")
        self.assertIn("taken out again", self.record()["error"])
        self.assertEqual(self.installer().plan(), [])

    def test_another_one_is_at_work(self):
        with mock.patch.object(asked.apart, "start", side_effect=InstallError("pinest is still at work here.\nMore")), self.assertRaises(InstallError):
            self.ask(do="remove", id="todo", data=False)
        self.assertEqual((self.record()["state"], self.record()["error"]), ("failed", "pinest is still at work here."))
