"""pinest update, with made-up releases instead of GitHub. The real thing is tested in tests/debian."""

import contextlib
import hashlib
import io
import json
import tarfile
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

from pinest import VERSION, update
from pinest.install import Installer, InstallError
from pinest.machine import ADDED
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
        for patch in (mock.patch.object(update, "fetch", self.fetch), mock.patch.object(update.subprocess, "Popen", self.new_version)):
            patch.start()
            self.addCleanup(patch.stop)
        run = self.pi.run

        def run_too(*args, **options):
            if "--version" in args:
                return self.starts, f"pinest {NEW}\n"
            if "--update" in args:
                self.installs.append(self.pi.added().get("updating"))
            return run(*args, **options)
        self.pi.run = run_too
        self.pi.run_bash_before = self.pi.run_bash
        self.pi.run_bash = lambda script, *a: "" if script.endswith("install.sh") and "--update" in a else self.pi.run_bash_before(script, *a)

    def fetch(self, url, timeout=30):
        self.assertTrue(url.startswith(f"https://github.com/countingticks/ThePiNest/releases/download/v{NEW}/"))
        answer = self.files[url.rsplit("/", 1)[1]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def new_version(self, args, **_):
        self.assertEqual(args[1:], ["update", "--finish", "--any-machine"])
        return contextlib.nullcontext(SimpleNamespace(stdout=[json.dumps(e) + "\n" for e in self.says]))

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
        self.assertEqual(self.installs, [True])      # written down before the change
        self.assertTrue(updater.i.restart_needed)
        self.assertFalse(self.updater().unfinished())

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
        self.assertEqual(self.pi.snapshot(), before)
        self.assertEqual(self.installs, [])

    def test_the_same_command_finishes_it(self):
        self.installer().apply()
        good, self.says = self.says, [{"say": "== Programs"}, {"end": {"error": "no luck"}, "restart": False}]
        with self.assertRaisesRegex(InstallError, "The new version is in(.|\n)*no luck(.|\n)*sudo pinest update"):
            self.updater().run()
        self.says = []      # it was killed
        with self.assertRaisesRegex(InstallError, "ended unexpectedly"):
            self.updater().run()
        self.says = [{"end": {"stopped": True}, "restart": False}]
        with self.assertRaises(KeyboardInterrupt):
            self.updater().run()
        self.says, self.installs = good, []
        updater = self.updater(VERSION)      # what runs now is the new version
        self.assertTrue(updater.unfinished())
        self.assertEqual(updater.steps(), Installer.STEPS)
        updater.run()
        self.assertEqual((self.installs, self.said), ([], ["== Programs"]))
        self.assertFalse(self.updater(VERSION).unfinished())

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
        self.assertEqual((self.installs, self.pi.read(ADDED)), ([None], added))


class FinishTest(unittest.TestCase):
    def finish(self, work, load=None):
        installer = mock.Mock(restart_needed=True, m=SimpleNamespace(log=None))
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
