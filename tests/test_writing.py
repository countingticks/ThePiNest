"""What people use who write an app, and what GitHub does with it."""

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from pinest import apps, store, writing
from pinest.apps import AppError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_apps  # noqa: E402
import package_apps  # noqa: E402


class FolderTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class NewTest(FolderTest):
    def test_it_can_be_installed_right_away(self):
        writing.new(self.folder / "shopping-list")
        app, files = writing.build(self.folder / "shopping-list")
        self.assertEqual((app.id, app.name, app.address), ("shopping-list", "Shopping list", "shopping-list"))
        self.assertIn("<h1>Shopping list</h1>", files["web/index.html"].decode())
        self.assertNotIn("my-app", b"".join(files.values()).decode().lower())

    def test_react(self):
        writing.new(self.folder / "todo", react=True)
        app, page = writing.describe(self.folder / "todo"), self.folder / "todo/web"
        self.assertEqual((app.files, writing.project(self.folder / "todo", app)), ("web/dist", page))
        self.assertEqual({json.loads((page / name).read_text(encoding="utf-8"))["name"] for name in ("package.json", "package-lock.json")}, {"todo"})
        self.assertFalse((page / "node_modules").exists() or (page / "dist").exists())
        build_apps.check_packages(page)
        self.assertIn(f"localhost:{writing.PORT}", (page / "vite.config.ts").read_text(encoding="utf-8"))

    def test_both_have_the_same_program(self):
        self.assertEqual(*((writing.TEMPLATES / kind / "server/server.py").read_text(encoding="utf-8") for kind in ("app", "react")))

    def test_names_that_do_not_work(self):
        (self.folder / "there").mkdir()
        for name in ("x", "To Do", "dashboard", "9lives", "there", "link-x"):
            with self.subTest(name), self.assertRaises(AppError):
                writing.new(self.folder / name)

    def test_packed(self):
        writing.new(self.folder / "todo")
        (self.folder / "todo/.data").mkdir()
        (self.folder / "todo/.data/app.db").write_text("private")
        app, path = writing.pack(self.folder / "todo", self.folder)
        self.assertEqual(path.name, "todo-1.0.0.tar.gz")
        files = store.unpack_file(path)
        self.assertEqual(files, apps.read_folder(self.folder / "todo"))
        self.assertEqual(sorted(files), ["app.toml", "server/server.py", "web/app.js", "web/index.html", "web/style.css"])
        with self.assertRaisesRegex(AppError, "can't be read"):
            store.unpack_file(self.folder / "no.tar.gz")


class TryTest(FolderTest):
    def setUp(self):
        super().setUp()
        writing.new(self.folder / "todo")
        self.said, self.done = [], threading.Event()
        with writing.socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        running = threading.Thread(target=writing.try_out, args=(self.folder / "todo", self.said.append, self.port, self.done.is_set))
        running.start()
        self.addCleanup(running.join)
        self.addCleanup(self.done.set)
        self.wait(lambda: any("Ctrl+C" in line for line in self.said))

    def wait(self, ready):
        for _ in range(200):
            if ready():
                return
            writing.time.sleep(0.05)
        self.fail(f"It took too long. {self.said}")

    def ask(self, method, path, body=None, **headers):
        there = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        there.request(method, path, body and json.dumps(body), headers)
        answer = there.getresponse()
        data = answer.read()
        there.close()
        return answer.status, dict(answer.getheaders()), data

    def test_like_on_the_pi(self):
        status, headers, page = self.ask("GET", "/")
        self.assertEqual((status, b"<h1>Todo</h1>" in page), (200, True))
        self.assertIn(b'<script src="/.pinest/bar.js"></script>', page)
        self.assertIn(b"http://home.internal/apps", self.ask("GET", "/.pinest/bar.js")[2])
        self.assertEqual(self.ask("GET", "/.pinest/else")[0], 404)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.ask("GET", "/app.js")[1]["Content-Type"], "text/javascript")
        self.assertEqual(self.ask("GET", "/some/page")[2], page)
        self.assertEqual(self.ask("GET", "/..%2f..%2fapp.toml")[2], page)
        ours = {"Origin": f"http://localhost:{self.port}"}
        self.assertEqual(self.ask("POST", "/api/items", {"text": "Milk"})[0], 400)
        self.assertEqual(self.ask("POST", "/api/items", {"text": "Milk"}, **ours)[0], 201)
        status, headers, data = self.ask("GET", "/api/items")
        self.assertEqual((status, json.loads(data)["items"][0]["text"]), (200, "Milk"))
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(self.ask("DELETE", "/api/items/1", **ours)[0], 200)
        self.assertEqual(json.loads(self.ask("GET", "/api/items")[2]), {"items": []})
        self.assertTrue((self.folder / "todo/.data/app.db").is_file())

    def test_a_changed_program_starts_again(self):
        program = self.folder / "todo/server/server.py"
        text = program.read_text(encoding="utf-8")
        program.write_text("raise SystemExit(3)", encoding="utf-8")
        self.wait(lambda: any("code 3" in line for line in self.said))
        self.assertEqual(self.ask("GET", "/api/items")[0], 502)
        program.write_text(text.replace('"items": items', '"items": items, "new": 1'), encoding="utf-8")
        self.wait(lambda: self.ask("GET", "/api/items")[2].endswith(b'"new": 1}'))


class RepositoryTest(FolderTest):
    def entry(self, name, version, sha="a"):
        return {"id": name, "version": version, "file": f"{name}-{version}-{sha}.tar.gz"}

    def test_what_gets_published(self):
        made = [self.entry("notes", "1.0.0"), self.entry("same", "1.0.0", "b"), self.entry("newer", "1.10.0"), self.entry("older", "1.0.0"), self.entry("first", "0.1.0")]
        before = [self.entry("same", "1.0.0"), self.entry("newer", "1.9.0"), self.entry("older", "2.0.0"), self.entry("removed", "1.0.0")]
        (self.folder / "out/apps").mkdir(parents=True)
        for app in made:
            (self.folder / "out/apps" / app["file"]).write_text(app["id"])
        out = self.folder / "out/publish"
        with mock.patch.object(package_apps, "ROOT", self.folder):
            data = package_apps.publish({"apps": before}, {"apps": made}, out)
        self.assertEqual(data["apps"], [before[0], made[2], before[2], made[4]])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["first-0.1.0-a.tar.gz", "newer-1.10.0-a.tar.gz"])

    def test_a_change_needs_a_new_version(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.folder), "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

        def save(name, text):
            path = self.folder / "apps" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "x")
        git("init", "-q", "-b", "main")
        save("todo/app.toml", 'version = "1.9.0"\n')
        git("switch", "-qc", "change")
        with mock.patch.object(package_apps, "ROOT", self.folder), mock.patch("builtins.print"):
            save("todo/tests/test_x.py", "")
            save("other/app.toml", 'version = "1.0.0"\n')
            package_apps.changed("main")
            save("todo/server/server.py", "")
            with self.assertRaisesRegex(SystemExit, "todo: .* higher than 1.9.0"):
                package_apps.changed("main")
            save("todo/app.toml", 'version = "1.10.0"\n')
            package_apps.changed("main")
            with self.assertRaisesRegex(SystemExit, "can't compare"):
                package_apps.changed("nothing")

    def test_packages_only_come_from_npm(self):
        good = {"resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz", "integrity": "sha512-x"}
        for wrong, right in ((good, True), (good | {"resolved": "https://elsewhere.example/a.tgz"}, False), (good | {"resolved": "git+ssh://git@github.com/a/a.git"}, False),
                             ({"resolved": good["resolved"]}, False), ({"link": True, "resolved": "../a"}, False), ({"inBundle": True}, True)):
            (self.folder / "package-lock.json").write_text(json.dumps({"packages": {"": {}, "node_modules/a": wrong}}))
            with self.subTest(wrong):
                if right:
                    build_apps.check_packages(self.folder)
                else:
                    with self.assertRaisesRegex(AppError, "node_modules/a"):
                        build_apps.check_packages(self.folder)
        (self.folder / "package-lock.json").unlink()
        with self.assertRaisesRegex(AppError, "package-lock.json"):
            build_apps.check_packages(self.folder)

    @unittest.skipIf(os.name == "nt", "Windows doesn't let everyone make links")
    def test_links_are_refused_before_building(self):
        writing.new(self.folder / "todo", react=True)
        (self.folder / "todo/web/secrets").symlink_to("/etc")
        with self.assertRaisesRegex(AppError, "link"):
            build_apps.build(self.folder / "todo")


class GuideTest(unittest.TestCase):
    def test_the_examples_in_the_guide(self):
        text = (ROOT / "docs/apps.md").read_text(encoding="utf-8")
        for example in re.findall(r"```toml\n(.*?)```", text, re.S):
            if "format" in tomllib.loads(example):
                apps.describe(example)
