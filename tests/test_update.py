"""pinest update, with made-up releases instead of GitHub. The real thing is tested in tests/debian."""

import contextlib
import hashlib
import io
import json
import shutil
import signal
import tarfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pinest import VERSION, update
from pinest.install import Installer, InstallError
from pinest.machine import ADDED, UPDATE
from pinest.settings import SettingsError
from tests import test_install

NEW = "99.0.0"


def release(version=NEW):
    """A download with only what the update looks at."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        info = tarfile.TarInfo("thepinest/version")
        info.size = len(version)
        archive.addfile(info, io.BytesIO(version.encode()))
    return data.getvalue()


class NewestTest(unittest.TestCase):
    def test_what_github_says(self):
        for answer, version in ((b'{"tag_name": "v1.2.3"}', "1.2.3"), (b'{"tag_name": "v1.2.3-beta"}', None), (b'{"tag_name": 5}', None),
                                (b'{"message": "Not Found"}', None), (b"[]", None), (b"<html>", None)):
            with self.subTest(answer), mock.patch.object(update, "fetch", return_value=answer):
                self.assertEqual(update.newest(), version)
        with mock.patch.object(update, "fetch", side_effect=urllib.error.URLError("no internet")):
            self.assertIsNone(update.newest())

    def test_which_is_newer(self):
        self.assertTrue(update.is_newer("0.10.0", "0.9.1"))
        self.assertFalse(update.is_newer("0.9.1", "0.9.1"))
        self.assertFalse(update.is_newer("0.9.0", "0.9.1"))


class UpdateTest(test_install.PiTest):
    def setUp(self):
        super().setUp()
        self.files = {"thepinest.tar.gz": release()}
        self.files["thepinest.tar.gz.sha256"] = f"{hashlib.sha256(release()).hexdigest()}  thepinest.tar.gz\n".encode()
        self.installs, self.says, self.starts = [], [{"say": "== Programs"}, {"end": {}, "restart": True}], True
        self.back = [{"say": "== Programs"}, {"end": {}, "restart": False}]      # what the version before says
        for patch in (mock.patch.object(update, "fetch", self.fetch), mock.patch.object(update.subprocess, "Popen", self.the_other_one)):
            patch.start()
            self.addCleanup(patch.stop)
        self.put(update.APP, VERSION)
        self.pi.write(update.COMMAND, f"command {VERSION}")
        run = self.pi.run

        def run_too(*args, **options):
            if "--version" in args:
                return self.starts, f"pinest {NEW}\n"
            return run(*args, **options)
        self.pi.run = run_too
        others = self.pi.run_bash
        self.pi.run_bash = lambda script, *a: self.install_sh() if "--update" in a else others(script, *a)
        self.pi.run_mv = self.exchange

    def put(self, folder, version):
        self.pi.write(f"{folder}/command", f"command {version}")
        self.pi.write(f"{folder}/pinest/__init__.py", f'VERSION = "{version}"      # more\n')

    def version(self, folder=update.APP):
        return update.version_in(self.pi, folder)

    def exchange(self, *args):
        a, b = map(Path, args[-2:])
        a.rename(self.folder / "x")
        b.rename(a)
        (self.folder / "x").rename(b)
        return ""

    def install_sh(self):
        """What install.sh --update does. The real one is tested in tests/debian."""
        self.installs.append(self.pi.added().get("updating"))
        app, old, new = map(self.pi.path, (update.APP, update.OLD, update.NEW))
        shutil.rmtree(new, ignore_errors=True)
        self.put(update.NEW, NEW)
        self.exchange(new, app)
        if not old.exists():
            new.rename(old)
        shutil.rmtree(new, ignore_errors=True)
        self.pi.write(update.COMMAND, f"command {NEW}")
        return ""

    def fetch(self, url, timeout=30):
        self.assertTrue(url.startswith(f"https://github.com/countingticks/ThePiNest/releases/download/v{NEW}/"))
        answer = self.files[url.rsplit("/", 1)[1]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def the_other_one(self, args, **_):
        self.assertEqual(args, [update.COMMAND, "update", "--finish", "--any-machine"])
        self.assertEqual(self.pi.read(update.COMMAND), f"command {self.version()}")
        says = self.says if self.version() == NEW else self.back
        return contextlib.nullcontext(SimpleNamespace(stdout=[json.dumps(e) + "\n" for e in says]))

    def record(self):
        return json.loads(self.pi.read(UPDATE))

    def restarted(self):
        """The next pinest update is the version that's in place then."""
        patch = mock.patch.object(update, "VERSION", self.version())
        patch.start()
        self.addCleanup(patch.stop)

    def settled(self, version):
        self.assertEqual((self.version(), self.version(update.OLD), self.version(update.NEW)), (version, None, None))
        self.assertEqual(self.pi.read(update.COMMAND), f"command {version}")
        self.assertFalse(self.pi.added()["updating"])

    def updater(self, version=NEW):
        self.said = []
        installer = self.installer()
        installer.say = self.said.append
        return update.Updater(installer, version, ["--any-machine"])

    def test_a_new_release(self):
        self.installer().apply()
        updater = self.updater()
        self.assertEqual([name for name, _ in updater.steps()][:3], ["Download", "New version", "Programs"])
        updater.run()
        self.assertEqual(self.said, ["== Download", "== New version", "== Programs"])
        self.assertEqual([(i["from"], i["to"]) for i in self.installs], [(VERSION, NEW)])      # written down before the change
        self.assertTrue(updater.i.restart_needed)
        self.assertFalse(self.updater().unfinished())
        self.settled(NEW)
        record = self.record()
        self.assertEqual([record[k] for k in ("state", "from", "to", "percent", "restart")], ["done", VERSION, NEW, 100, True])

    def test_a_bad_download_changes_nothing(self):
        self.installer().apply()
        before = self.pi.snapshot()
        checksum = "thepinest.tar.gz.sha256"
        for change, said in (({"thepinest.tar.gz": urllib.error.URLError("no internet")}, "no internet"),
                             ({checksum: urllib.error.URLError("gone")}, "gone"),
                             ({"thepinest.tar.gz": release()[:-20]}, "checksum is wrong"), ({checksum: b""}, "checksum is wrong"),
                             ({"thepinest.tar.gz": b"no", checksum: hashlib.sha256(b"no").hexdigest().encode()}, "can't be unpacked"),
                             ({}, "doesn't start")):
            with self.subTest(said), mock.patch.dict(self.files, change):
                self.starts = bool(change)
                with self.assertRaisesRegex(InstallError, f"^Nothing was changed, because(.|\n)*{said}"):
                    self.updater().run()
        after = self.pi.snapshot()
        record = json.loads(after.pop(str(Path(UPDATE.lstrip("/")))))
        self.assertEqual((record["state"], record["back"]), ("failed", False))
        self.assertEqual(after, before)
        self.assertEqual(self.installs, [])

    def test_it_goes_back(self):
        self.installer().apply()
        for says, why in (([{"say": "== Programs"}, {"end": {"error": "no luck"}, "restart": False}], "no luck"), ([], "ended unexpectedly")):
            with self.subTest(why):
                self.says = says
                with self.assertRaisesRegex(InstallError, f"{NEW} didn't work here, so {VERSION} is back and works as before(.|\n)*{why}"):
                    self.updater().run()
                self.settled(VERSION)
                self.assertEqual(self.said[-3:], [f"== Going back to {VERSION}", "Programs", "It works again"])
                record = self.record()
                self.assertEqual((record["state"], record["back"], record["from"], record["to"]), ("failed", True, VERSION, NEW))
                self.assertIn(why, record["error"])

    def test_what_the_new_version_added(self):
        self.installer().apply()
        unit = "/etc/systemd/system/pinest-more.service"

        def other(args, **more):
            if self.version() == NEW:
                self.pi.manage(unit, "new")
                self.pi.remember(new=[*self.pi.added()["new"], "more"])
            return self.the_other_one(args, **more)
        self.says = []
        with mock.patch.object(update.subprocess, "Popen", other), self.assertRaisesRegex(InstallError, "came with 99.0.0 and stay: more"):
            self.updater().run()
        self.assertIn("systemctl disable --now pinest-more.service", self.pi.commands)
        self.assertFalse([c for c in self.pi.commands if c.startswith("systemctl disable --now pinest-update")])

    def test_going_back_does_not_work_either(self):
        self.installer().apply()
        self.says, good, self.back = [], self.back, [{"end": {"error": "no internet"}, "restart": False}]
        with self.assertRaisesRegex(InstallError, f"{VERSION} is back, but it isn't finished yet: no internet(.|\n)*sudo pinest update"):
            self.updater().run()
        self.assertFalse(self.record()["back"])
        self.back = good
        updater = self.updater()
        self.assertTrue(updater.goes_back())
        with self.assertRaisesRegex(InstallError, "is back and works as before"):
            updater.run()
        self.assertEqual(len(self.installs), 1)
        self.settled(VERSION)

    def test_stopped_and_finished(self):
        self.installer().apply()
        good, self.says = self.says, [{"end": {"stopped": True}, "restart": False}]
        with self.assertRaises(KeyboardInterrupt):
            self.updater().run()
        self.assertEqual(self.record()["state"], "interrupted")
        self.assertEqual((self.version(), self.version(update.OLD)), (NEW, VERSION))
        self.says = good
        self.restarted()
        updater = self.updater()
        self.assertTrue(updater.unfinished())
        self.assertEqual(updater.steps(), Installer.STEPS)
        updater.run()
        self.assertEqual((len(self.installs), self.said), (1, ["== Programs"]))
        self.settled(NEW)

    def test_stopped_before_it_can_say_so(self):
        self.installer().apply()

        def stopped(*_, **__):
            signal.raise_signal(signal.SIGINT)
            return contextlib.nullcontext(SimpleNamespace(stdout=[]))
        with mock.patch.object(update.subprocess, "Popen", stopped), self.assertRaises(KeyboardInterrupt):
            self.updater().run()
        self.assertEqual((self.version(), self.version(update.OLD), self.record()["state"]), (NEW, VERSION, "interrupted"))

    def test_one_that_0_1_0_began(self):
        self.installer().apply()
        for works in (True, False):
            with self.subTest(works):
                self.pi.remember(updating=True)
                self.put(update.APP, NEW)
                self.put(update.OLD, "0.1.0")
                self.pi.write(update.COMMAND, f"command {NEW}")
                with mock.patch.object(update, "VERSION", NEW):
                    if works:
                        self.updater().run()
                        self.settled(NEW)
                    else:
                        self.says = []
                        with self.assertRaisesRegex(InstallError, "0.1.0 is back and works"):
                            self.updater().run()
                        self.settled("0.1.0")

    def test_a_power_cut_at_any_moment(self):
        """Cuts it off at every change, once for each, and then runs the same command until it ends."""
        class PowerCut(BaseException):
            pass

        names = ("write", "run")
        real = {name: getattr(self.pi, name) for name in names}
        moves = {name: getattr(update.Updater, name) for name in ("move", "remove", "apply")}
        left = [None]

        def cut(work):
            def done(*args, **more):
                if left[0] is not None:
                    left[0] -= 1
                    if left[0] < 0:
                        raise PowerCut
                return work(*args, **more)
            return done
        self.installer().apply()
        clean = self.folder / "clean"
        shutil.copytree(self.pi.root, clean)
        works, fails = self.says, [{"end": {"error": "no luck"}, "restart": False}]
        for says, ends_with in ((works, NEW), (fails, VERSION)):
            for moment in range(200):
                shutil.rmtree(self.pi.root)
                shutil.copytree(clean, self.pi.root)
                self.says, left[0] = says, moment
                with mock.patch.multiple(self.pi, **{n: cut(f) for n, f in real.items()}), \
                        mock.patch.multiple(update.Updater, **{n: cut(f) for n, f in moves.items()}), \
                        mock.patch.object(update.Updater, "download", lambda *_: Path("release")), \
                        mock.patch.object(Installer, "problems", lambda _: []):
                    try:
                        self.updater().run()
                        break
                    except InstallError:
                        break
                    except PowerCut:
                        pass
                    left[0] = None
                    with self.subTest(moment=moment, ends_with=ends_with), mock.patch.object(update, "VERSION", self.version()):
                        self.assertIn(self.version(), (VERSION, NEW))      # there's always a whole one
                        try:
                            self.updater().run()
                        except InstallError as exc:
                            self.assertIn("is back and works as before", str(exc))
                        self.settled(ends_with)
            self.assertGreater(moment, 15)
            self.assertLess(moment, 199)

    def test_a_problem_on_the_pi_comes_first(self):
        self.installer().apply()
        self.pi.write("/etc/os-release", 'ID=debian\nVERSION_ID="12"\n')
        with self.assertRaisesRegex(InstallError, "Nothing was changed, because"):
            self.updater().run()
        self.assertEqual(self.installs, [])

    def test_after_undo_it_only_replaces_the_program(self):
        self.installer().apply()
        self.installer().undo()
        added = self.pi.read(ADDED)
        updater = self.updater()
        updater.run()
        self.assertEqual(self.said, ["== Download", "== New version"])
        self.assertEqual(len(updater.steps()), 2)
        self.assertEqual((self.installs, self.pi.read(ADDED)), ([False if "updating" in added else None], added))
        self.assertEqual((self.version(), self.version(update.OLD), self.pi.read(UPDATE)), (NEW, None, None))

    def test_the_new_one_can_not_be_put_in_place(self):
        self.installer().apply()
        self.pi.fail = "install.sh --update"
        with self.assertRaisesRegex(InstallError, "^Nothing was changed. The new version couldn't be put in place"):
            self.updater().run()
        self.settled(VERSION)


class FinishTest(unittest.TestCase):
    def finish(self, work, load=None):
        installer = mock.Mock(restart_needed=True, m=mock.Mock(log=None))
        installer.m.added.return_value = {"updating": {"from": "0.2.0", "to": NEW}}
        installer.apply = lambda: work(installer)
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as log:
            code = update.finish(load or (lambda: installer))
        return code, [json.loads(line) for line in out.getvalue().splitlines()], log.getvalue()

    def test_what_the_version_before_gets(self):
        def work(installer):
            installer.say("== Prögrams")
            installer.m.log("$ a command")
        code, events, log = self.finish(work)
        self.assertEqual((code, events), (0, [{"say": "== Prögrams"}, {"end": {}, "restart": True}]))
        self.assertIn("  $ a command\n", log)
        self.assertNotIn("Prögrams", log)      # the version before writes that

    def test_problems(self):
        for problem, end in ((InstallError("no luck"), {"error": "no luck"}), (KeyboardInterrupt(), {"stopped": True}),
                             (ValueError("a bug"), {"error": "Something unexpected went wrong: ValueError: a bug"})):
            code, events, log = self.finish(mock.Mock(side_effect=problem))
            self.assertEqual((code, events), (1, [{"end": end, "restart": True}]))
            self.assertEqual("Traceback" in log, isinstance(problem, ValueError))
        _, events, _ = self.finish(None, mock.Mock(side_effect=SettingsError(["a typo"])))
        self.assertEqual(events, [{"end": {"error": "a typo"}, "restart": False}])


if __name__ == "__main__":
    unittest.main()
