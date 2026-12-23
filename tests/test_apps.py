"""Apps: what's refused before anything is written, and installing, changing and removing them on the made-up Pi."""

import gzip
import io
import json
import re
import tarfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from pinest import __main__ as command
from pinest import apps, store
from pinest.apps import CODE, DATA, AppError, Changer, check_files, describe, read_folder
from pinest.install import Installer, InstallError
from pinest.machine import CommandError
from pinest.parts import ROOT
from pinest.settings import AppSettings, load, parse, render, with_app, without_app
from pinest.setup import SETTINGS
from pinest.uninstall import Uninstaller
from tests.test_install import HOME, PiTest

TOML = 'format = 1\nid = "todo"\nname = "To-dos"\ndescription = "Shared lists."\nversion = "1.0.0"\nstart = "server/server.py"\n'


def files(version="1.0.0", program="print()", toml=TOML, **more):
    return {"app.toml": toml.replace("1.0.0", version).encode(), "server/server.py": program.encode(), **more}


class AppFilesTest(unittest.TestCase):
    def test_the_smallest_app(self):
        app = check_files(files())
        self.assertEqual((app.id, app.address, app.memory, app.files, app.unit), ("todo", "todo", 128, "", "pinest-app-todo.service"))

    def test_mistakes_in_app_toml(self):
        for old, new, why in (
            ('id = "todo"', 'id = "pihole"', "ThePiNest uses that itself"), ('id = "todo"', 'id = "../x"', "id must be"),
            ('id = "todo"', 'id = "a' + "b" * 20 + '"', "id must be"), ('id = "todo"', "id = 5", "id must be"),
            ('name = "To-dos"', 'name = "a\\nExecStart=/bin/sh"', "name must be"), ('name = "To-dos"', 'name = "\\u001b[2J"', "name must be"),
            ('"server/server.py"', '"/usr/bin/sh"', "start must be"), ('"server/server.py"', '"server/../x.py"', "start must be"),
            ('"server/server.py"', '"server/a b.py"', "start must be"), ('"server/server.py"', '"server/%h.py"', "start must be"),
            ('"1.0.0"', '"1.0"', "version must be"), ("format = 1", 'format = 1\nmemory = "9000M"', "memory must be"),
            ("format = 1", "format = 1\ninternet = true", "no setting called internet"), ("format = 1", 'format = 1\naddress = "dashboard"', "address must be"),
            ("format = 1", 'format = 1\nsource = "javascript:alert(1)"', "source must be"), ("format = 1", "format = 2", "newer ThePiNest"),
            ("format = 1", "format = true", "format must be"), ("format = 1", "", "format is missing"),
        ):
            with self.subTest(new), self.assertRaisesRegex(AppError, re.escape(why)):
                describe(TOML.replace(old, new))
        for web in ('web = "x"', '[web]\nfiles = "server"', '[web]\nfiles = "web/../.."', '[web]\nport = 80', "[web]\nfiles = 5"):
            with self.subTest(web), self.assertRaises(AppError):
                describe(TOML + web)

    def test_every_problem_at_once(self):
        with self.assertRaises(AppError) as caught:
            describe('format = 1\nid = "X"\ncolour = "red"\n')
        self.assertGreaterEqual(str(caught.exception).count("\n  - "), 6)

    def test_files_that_cannot_be_part_of_an_app(self):
        for name in ("../x", "/etc/passwd", "server/../../x", "server/.hidden", "install.sh", "web/index.html", "server/a\nb", "server//x", "server/", "server\\x"):
            with self.subTest(name), self.assertRaises(AppError):
                check_files(files(**{name: b""}))
        with self.assertRaisesRegex(AppError, "isn't there"):
            check_files({"app.toml": TOML.encode()})
        with self.assertRaisesRegex(AppError, "built first"):
            check_files(files(toml=TOML + '[web]\nfiles = "web/dist"'))
        with mock.patch.object(apps, "MAX_BYTES", 5), self.assertRaisesRegex(AppError, "too big"):
            check_files(files())

    def test_the_box_only_has_values_that_were_checked(self):
        text = apps.unit_files(check_files(files()), "lists", "nest.example.com")["/etc/systemd/system/pinest-app-todo.service"]
        self.assertNotIn("{", text)
        for line in ("PrivateNetwork=yes", "User=pinest-app-todo", f"RootDirectory={CODE}/todo/root", f"NoExecPaths=+/ +{DATA}/todo", "MemoryMax=128M", "NoNewPrivileges=yes",
                     "CapabilityBoundingSet=", f"ExecStart=/usr/bin/python3 {CODE}/todo/app/server/server.py"):
            self.assertIn(line, text.splitlines())
        self.assertIn("ADDRESS=http://lists.nest.example.com ", text)

    def test_the_bar_goes_into_every_page(self):
        line = '<script src="/.pinest/bar.js"></script>'
        for page, begin in (("<!doctype html><html><head lang='en'><title>x", "<!doctype html><html><head lang='en'>"), ("<!DOCTYPE html>\n<p>x", "<!DOCTYPE html>"),
                            ("<html lang=en><header>x", "<html lang=en>"), ("<p>x", ""), ("", "")):
            with self.subTest(page):
                self.assertEqual(apps.with_bar(page), begin + line + page[len(begin):])

    def test_apps_in_the_repository(self):
        found = {}
        for folder in sorted(p for p in (ROOT / "apps").iterdir() if p.is_dir()):
            found[folder.name] = read_folder(folder)
            self.assertEqual(check_files(found[folder.name]).id, folder.name)
        self.assertNotIn("tests/test_notes.py", found["notes"])


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.about, self.archive = store.entry(files())
        self.answers = {"apps.json": json.dumps({"format": 1, "apps": [self.about]}).encode(), self.about["file"]: self.archive}
        fetch = mock.patch.object(store, "fetch", lambda name, most, *_: self.answers[name])
        fetch.start()
        self.addCleanup(fetch.stop)

    def test_from_the_folder_to_the_pi(self):
        self.assertEqual(store.listed(), [self.about])
        self.assertEqual(store.download(self.about), files())
        self.assertEqual(store.entry(files()), (self.about, self.archive))

    def test_a_download_that_is_not_what_the_list_says(self):
        self.answers[self.about["file"]] = self.archive[:-1] + b"x"
        with self.assertRaisesRegex(AppError, "checksum"):
            store.download(self.about)
        other, self.answers[self.about["file"]] = store.entry(files("2.0.0"))
        with self.assertRaisesRegex(AppError, "isn't To-dos 1.0.0"):
            store.download(self.about | {"sha256": other["sha256"]})

    def test_entries_that_cannot_be_used_are_left_out(self):
        for wrong in ({"id": "../x"}, {"file": "../../x.tar.gz"}, {"file": "https://elsewhere/x.tar.gz"}, {"sha256": "x"}, {"size": 10**9}, {"size": True},
                      {"version": "1.0"}, {"name": "\x1b[2J"}, {"address": None}):
            self.answers["apps.json"] = json.dumps({"format": 1, "apps": [self.about | wrong, "x", self.about]}).encode()
            with self.subTest(wrong):
                self.assertEqual(store.listed(), [self.about])
        for text in (b"{", b"[]", b'{"format": 1}', b'{"format": 1, "apps": 5}', b'{"format": 2, "apps": []}'):
            self.answers["apps.json"] = text
            with self.subTest(text), self.assertRaises(AppError):
                store.listed()

    def test_archives_with_something_else_in_them(self):
        def archive(*members):
            out = io.BytesIO()
            with tarfile.open(fileobj=out, mode="w:gz") as tar:
                for name, kind, target in members:
                    member = tarfile.TarInfo(name)
                    member.type, member.linkname = kind, target
                    tar.addfile(member)
            return out.getvalue()
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.FIFOTYPE, tarfile.DIRTYPE):
            with self.subTest(kind), self.assertRaises(AppError):
                store.unpack(archive(("server/x", kind, "/etc/shadow")))
        with self.assertRaises(AppError):
            store.unpack(archive(("app.toml", tarfile.REGTYPE, ""), ("app.toml", tarfile.REGTYPE, "")))
        for data in (b"x", self.archive[:50], gzip.compress(b"x" * 2000)):
            with self.assertRaises(AppError):
                check_files(store.unpack(data))
        with mock.patch.object(store, "MAX_BYTES", 100), self.assertRaisesRegex(AppError, "too big"):
            store.unpack(gzip.compress(bytes(10_000)))


class SettingsTest(unittest.TestCase):
    TEXT = '[network]\nip = "10.20.30.40"\ninterface = "eth0"\nrouter = "10.20.30.1"\n# mine\n\n[[links]]\nname = "A"\nurl = "http://10.0.0.1"\n'

    def test_only_the_lines_of_the_app_change(self):
        text = with_app(self.TEXT, AppSettings("notes", "notes"))
        self.assertTrue(text.startswith(self.TEXT))
        text = with_app(with_app(text, AppSettings("todo", "lists")), AppSettings("notes", "paper"))
        # Each one keeps its place, and with it its home on the apps page.
        self.assertEqual(parse(text).apps, (AppSettings("notes", "paper"), AppSettings("todo", "lists")))
        self.assertEqual(without_app(without_app(text, "notes"), "todo"), self.TEXT)
        self.assertEqual(parse(render(parse(text))), parse(text))
        in_between = without_app(self.TEXT + '\n[apps.a1]\naddress = "a1"\n# about dns\n[dns]\nencrypted = true\n', "a1")
        self.assertIn("# about dns\n[dns]\nencrypted = true\n", in_between)

    def test_addresses(self):
        for section in ('[apps.a1]\naddress = "pihole"', '[apps.a1]\naddress = "a.b"', "[apps.a1]\naddress = 5", '[apps.a1]\nport = 80', "[apps]\na1 = 5", '[apps."../x"]',
                        '[apps.a1]\naddress = "x"\n[apps.a2]\naddress = "x"'):
            with self.subTest(section), self.assertRaises(command.SettingsError):
                parse(f"{self.TEXT}\n{section}\n")


class AppPiTest(PiTest):
    """A made-up Pi with ThePiNest, for one app called todo."""

    def setUp(self):
        super().setUp()
        self.pi.write(SETTINGS, render(HOME))
        self.installer().apply()
        self.said = []

    def installer(self, settings=None):
        return super().installer(settings or (load(self.pi.path(SETTINGS)) if self.pi.read(SETTINGS) else HOME))

    def changer(self):
        installer = self.installer()
        installer.say = self.said.append
        return Changer(installer, SETTINGS, load, lambda machine, settings: Installer(machine, settings, root=self.root))

    def install(self, *args, address="todo", **more):
        self.changer().install(files(*args, **more), address, apps.OWN)

    def version(self):
        return describe(self.pi.read(f"{CODE}/todo/app/app.toml")).version

    def saved(self, text=None):
        if text:
            self.pi.write(f"{DATA}/todo/db", text)
        return self.pi.read(f"{DATA}/todo/db")

    def tidy(self):
        self.assertEqual(sorted(p.name for p in self.pi.path(f"{CODE}/todo").iterdir()), ["app", "from", "root"])
        self.assertEqual(self.installer().plan(), [])


class InstallAppTest(AppPiTest):
    def test_install_and_remove(self):
        before = {p: c for p, c in self.pi.snapshot().items() if "state.json" not in p}
        self.install(address="lists")
        self.tidy()
        self.assertTrue({"pinest-app-todo", "pinest-door-todo.socket"} <= self.pi.running)
        self.assertIn("reverse_proxy unix//run/pinest-apps/todo.sock", self.pi.read("/etc/caddy/pinest/todo.caddy"))
        self.assertIn("http://lists.nest.example.com {", self.pi.read("/etc/caddy/pinest/todo.caddy"))
        self.assertIn('"pinest-app-todo.service"', self.pi.read("/etc/polkit-1/rules.d/50-pinest.rules"))
        lists = {name: {e["id"]: e for e in json.loads(self.pi.read(f"/etc/pinest/generated/{name}.json"))} for name in ("home", "dashboard")}
        self.assertEqual(lists["dashboard"]["todo"]["check"], "unix:/run/pinest-apps/todo.sock")
        self.assertNotIn("todo", lists["home"], "apps are opened from the apps page")
        self.saved("mine")

        self.changer().remove("todo", data=False)
        self.assertEqual(self.saved(), "mine")
        self.assertIn("pinest-app-todo", self.pi.users, "its number stays with its data")
        self.assertFalse([u for u in self.pi.running if "todo" in u])
        self.changer().remove("todo", data=True)
        self.assertNotIn("pinest-app-todo", self.pi.users)
        self.assertEqual({p: c for p, c in self.pi.snapshot().items() if "state.json" not in p}, before)

    def test_the_way_back_to_thepinest(self):
        with_page = {"toml": TOML + '[web]\nfiles = "web"\n', "web/index.html": b"<!doctype html><head><title>\xff</title>"}
        self.install(**with_page)
        self.tidy()
        copy = "/etc/pinest/generated/apps/todo/index.html"
        self.assertIn('<head><script src="/.pinest/bar.js"></script><title>', self.pi.read(copy))
        self.assertEqual(self.pi.path(f"{CODE}/todo/app/web/index.html").read_bytes(), with_page["web/index.html"], "the app itself stays as it is")
        self.assertIn('["Apps", "http://nest.example.com/apps"]', self.pi.read("/etc/pinest/generated/bar.js"))
        self.assertIn(f"root {copy.rsplit('/', 1)[0]}\n", self.pi.read("/etc/caddy/pinest/todo.caddy"))
        self.changer().remove("todo", data=True)
        self.assertIsNone(self.pi.read(copy))
        self.assertIsNone(self.pi.read("/etc/pinest/generated/bar.js"))

    def test_a_newer_version_and_going_back(self):
        self.install()
        self.saved("old")
        self.install("1.1.0")
        self.assertEqual((self.version(), self.saved()), ("1.1.0", "old"))
        self.tidy()

        answers = self.ask_app
        self.ask_app = lambda door: self.version() == "1.2.0" and self.saved("ruined") and None or answers(door)
        with self.assertRaisesRegex(AppError, "version before is back"):
            self.install("1.2.0", "broken")
        self.assertEqual((self.version(), self.saved()), ("1.1.0", "old"))
        self.assertIn("pinest-app-todo", self.pi.running)
        self.tidy()

    def test_a_new_one_that_does_not_start_is_taken_out(self):
        before = self.pi.read(SETTINGS)
        with self.assertRaisesRegex(AppError, "taken out again"):
            self.install(program="broken")
        self.assertEqual(self.pi.read(SETTINGS), before)
        self.assertFalse(self.pi.path(f"{CODE}/todo").exists())
        self.assertEqual(self.installer().plan(), [])

    def test_stopped_at_any_moment(self):
        """At every command it runs. Then apply, as after a power cut, has to leave a version that works with its data."""
        self.install()
        run, number, stopped = self.pi.run, 0, True
        while stopped:
            number, stopped = number + 1, False
            self.saved("old")
            count = iter(range(1, 10_000))

            def cut_off(*args, **options):
                if next(count) == number:
                    raise KeyboardInterrupt
                return run(*args, **options)
            self.pi.run = cut_off
            try:
                self.install(f"2.{number}.0")
            except KeyboardInterrupt:
                stopped = True
            self.pi.run = run
            self.installer().apply()
            with self.subTest(number):
                self.assertIn("pinest-app-todo", self.pi.running)
                self.assertEqual(self.saved(), "old")
                self.tidy()
        self.assertGreater(number, 30)

    def test_stopped_between_moving_and_deleting(self):
        self.install()
        for program in ("print()", "broken"):
            number, stopped = 0, True
            while stopped:
                number, stopped = number + 1, False
                self.saved("old")
                count = iter(range(1, 10_000))

                def cut_off(real):
                    def run(*args, **options):
                        if self.pi.root in Path(args[0]).parents and next(count) == number:
                            raise KeyboardInterrupt
                        return real(*args, **options)
                    return run
                with mock.patch.object(Path, "rename", cut_off(Path.rename)), mock.patch.object(apps.shutil, "rmtree", cut_off(apps.shutil.rmtree)):
                    try:
                        self.install(f"3.{number}.0", program)
                    except AppError:
                        pass
                    except KeyboardInterrupt:
                        stopped = True
                self.installer().apply()
                with self.subTest(program, number=number):
                    self.assertIn("pinest-app-todo", self.pi.running)
                    self.assertNotIn("broken", self.pi.read(f"{CODE}/todo/app/server/server.py"))
                    self.assertEqual(self.saved(), "old")
                    self.tidy()
            self.assertGreater(number, 5)

    def test_an_app_never_stops_the_base(self):
        self.install()
        self.pi.write(f"{CODE}/todo/app/app.toml", "nonsense")
        installer = self.installer()
        installer.say = self.said.append
        installer.apply()
        self.assertIn("Note: todo is in the settings, but app.toml can't be read", "\n".join(self.said))
        self.assertIn("pinest-home", self.pi.running)
        self.assertNotIn("pinest-app-todo", self.pi.running)

        self.pi.write(f"{CODE}/todo/app/app.toml", TOML)
        self.pi.fail = "useradd|restart pinest-app"
        installer = self.installer()
        installer.apply()
        self.assertEqual(installer.silent_apps, ["todo"])

    def test_one_that_crashes_is_not_waited_for(self):
        self.install()
        installer, asked = self.installer(), []
        installer.ask_app = asked.append
        self.pi.run_systemctl = lambda *args: "activating\n"
        self.assertFalse(installer.app_answers(installer.apps[0][0]))
        self.assertEqual(len(asked), 1)

    def test_undo_and_uninstall(self):
        self.install()
        self.saved("mine")
        self.installer().undo()
        self.assertFalse([u for u in self.pi.running if "todo" in u])
        self.assertEqual(self.saved(), "mine")
        self.installer().apply()
        self.assertIn("pinest-app-todo", self.pi.running)
        remover = Uninstaller(self.installer())
        remover.choose(True)
        remover.run()
        self.assertEqual(self.pi.users, set())
        self.assertFalse([p for p in self.pi.snapshot() if "pinest-app" in p])

    def test_another_address(self):
        self.install()
        self.saved("mine")
        self.changer().change_address("todo", "lists")
        self.assertIn("http://lists.nest", self.pi.read("/etc/caddy/pinest/todo.caddy"))
        self.assertEqual(self.saved(), "mine")
        self.tidy()

    def test_which_addresses_are_free(self):
        settings = replace(HOME, apps=(AppSettings("todo", "lists"),))
        listed = [{"id": "notes", "address": "notes"}]
        self.assertEqual(apps.free_address("anything", "x1", settings, listed), "")
        self.assertEqual(apps.free_address("notes", "notes", settings, listed), "")
        self.assertIn("in the repository", apps.free_address("notes", "x1", settings, listed))
        self.assertIn("another app", apps.free_address("lists", "x1", settings, listed))
        app = describe(TOML)
        with self.assertRaisesRegex(InstallError, "ThePiNest uses that itself"):
            command.choose_address(app, "dashboard", settings, listed)

    def test_a_failed_command_is_an_answer(self):
        def work():
            raise CommandError("This didn't work: cp")
        with self.assertRaisesRegex(InstallError, "run the same command again"):
            apps.in_words(work)()


if __name__ == "__main__":
    unittest.main()
