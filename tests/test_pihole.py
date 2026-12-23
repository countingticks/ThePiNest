"""Updating Pi-hole on the made-up Pi, and that there's always a whole one, wherever it stops."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest import mock

from pinest import pihole
from pinest.install import GRAVITY, PIHOLE_TOML, InstallError
from pinest.machine import APP_WORK
from pinest.pihole import FOLDER, PATHS, UNIT_FILE, VERSIONS, Update, in_words, put_back_unfinished, versions
from tests.test_install import PiTest

FILE = """CORE_VERSION=v6.6
CORE_BRANCH=master
GITHUB_CORE_VERSION=v6.7
WEB_VERSION=v6.6.2
WEB_BRANCH=master
GITHUB_WEB_VERSION=v6.6.2
FTL_VERSION=v6.9
FTL_BRANCH=master
GITHUB_FTL_VERSION=v6.10
"""
PROGRAM = "/usr/bin/pihole-FTL"


class Killed(BaseException):
    pass


class VersionsTest(PiTest):
    def test_what_is_new(self):
        now, new = versions(FILE)
        self.assertEqual((in_words(now), in_words(new)), ("Core 6.6, web 6.6.2, FTL 6.9", "Core 6.7, FTL 6.10"))
        for old, other in (("GITHUB_CORE_VERSION=v6.7", "GITHUB_CORE_VERSION=null"), ("GITHUB_CORE_VERSION=v6.7", "GITHUB_CORE_VERSION="), ("GITHUB_CORE_VERSION=v6.7", "GITHUB_CORE_VERSION=v6.5.9"),
                           ("CORE_BRANCH=master", "CORE_BRANCH=development"), ("GITHUB_CORE_VERSION=v6.7", "GITHUB_CORE_VERSION=v6.7; reboot")):
            with self.subTest(other):
                self.assertEqual(in_words(versions(FILE.replace(old, other))[1]), "FTL 6.10")
        for nothing in (None, "", "=", "x\n=\n"):
            self.assertEqual(versions(nothing), ({}, {}))


class UpdateTest(PiTest):
    def setUp(self):
        super().setUp()
        self.installer().apply()
        for path in PATHS:
            if not self.pi.path(path).exists():
                self.pi.write(path if Path(path).suffix or path.startswith(("/usr", "/etc/cron", "/etc/log", "/etc/bash")) else f"{path}/file", "old")
        self.pi.write(VERSIONS, FILE)
        self.pi.write(PROGRAM, "old")
        self.updater, self.said = self.good, []
        self.pi.run_timeout = lambda *_: self.updater() or ""
        ask, works = self.dns.ask, self.dns.internet_works
        alive = lambda: self.pi.read(PROGRAM) != "broken" and "pihole-FTL" in self.pi.running
        self.dns.ask = lambda *a, **k: ask(*a, **k) if alive() else None
        self.dns.internet_works = lambda *a, **k: alive() and works(*a, **k)
        self.before = self.pihole()

    def good(self):
        self.pi.write(PROGRAM, "new")
        self.pi.write("/opt/pihole/new.sh", "new")
        self.pi.write(VERSIONS, FILE.replace("CORE_VERSION=v6.6\n", "CORE_VERSION=v6.7\n").replace("FTL_VERSION=v6.9\n", "FTL_VERSION=v6.10\n"))
        return "Everything is fine"

    def pihole(self):
        """Everything of Pi-hole. The databases by what's in them: a copy can have other bytes."""
        found = {}
        for path in PATHS:
            top = self.pi.path(path)
            for file in top.rglob("*") if top.is_dir() else [top]:
                if file.is_file():
                    if file.name.endswith(".db"):
                        with closing(sqlite3.connect(file)) as db:
                            found[str(file)] = list(db.iterdump())
                    else:
                        found[str(file)] = file.read_bytes()
        return found

    def update(self):
        installer = self.installer()
        installer.say = self.said.append
        Update(installer).run()

    def fails(self, why):
        with self.assertRaisesRegex(InstallError, why) as caught:
            self.update()
        self.nothing_left()
        return str(caught.exception)

    def nothing_left(self):
        for path in (FOLDER, f"{FOLDER}.new", UNIT_FILE, *(f"{path}.pinest-back" for path in PATHS)):
            self.assertFalse(self.pi.path(path).exists(), path)
        self.assertNotIn("pinest-pihole-back", self.pi.enabled)

    def test_a_good_one(self):
        self.update()
        self.assertEqual(self.pi.read(PROGRAM), "new")
        self.assertEqual([text for text in self.said if text.startswith("==")], [f"== {name}" for name, _ in pihole.STEPS])
        self.assertIn("timeout -k 10 900 /usr/local/bin/pihole -up", self.pi.commands)
        self.nothing_left()
        self.assertIsNone(self.pi.read(APP_WORK))
        self.assertEqual(self.installer().plan(), [])

    def test_while_it_runs_there_is_a_copy_and_a_way_back(self):
        def look():
            self.assertTrue(self.pi.path(FOLDER).exists())
            self.assertIn("update pihole --back", self.pi.read(UNIT_FILE))
            self.assertIn("pinest-pihole-back", self.pi.enabled)
            return self.good()
        self.updater = look
        self.update()

    def test_one_that_does_not_answer(self):
        self.updater = lambda: self.good() and self.pi.write(PROGRAM, "broken")
        self.assertIn("is back and works as before", self.fails("What went wrong"))
        self.assertEqual(self.pihole(), self.before)
        self.assertIn(f"== {pihole.BACK}", self.said)

    def test_one_that_does_not_block(self):
        def ruin():
            self.good()
            self.pi.blocklist = False
        self.assertTrue(self.pi.blocklist)
        self.updater = ruin
        self.fails("doesn't block ads any more")
        self.assertEqual(self.pihole(), self.before)

    def test_one_that_ruins_what_is_saved(self):
        def ruin():
            self.good()
            self.pi.lists("DROP TABLE adlist")
            self.pi.path(GRAVITY).write_bytes(b"x")
            self.pi.write(PIHOLE_TOML, "")
            self.pi.write(PROGRAM, "broken")
        self.updater = ruin
        self.fails("is back and works")
        self.assertEqual(self.pihole(), self.before)

    def test_it_says_all_is_well_but_did_nothing(self):
        self.updater = lambda: "  \x1b[31m[i]\x1b[0m Pending\r  \x1b[1;31mCannot reach download server\x1b[0m\n"
        said = self.fails("^Nothing was changed")
        self.assertIn("The last things it said:\n  Cannot reach download server", said)
        self.assertEqual(self.pihole(), self.before)
        self.assertNotIn("systemctl stop pihole-FTL", self.pi.commands[-10:])

    def test_only_half_of_it(self):
        self.updater = lambda: self.pi.write(VERSIONS, FILE.replace("CORE_VERSION=v6.6\n", "CORE_VERSION=v6.7\n"))
        self.fails("stopped before it was finished")
        self.assertEqual(self.pihole(), self.before)

    def test_nothing_begins_without_a_way_back(self):
        self.updater = lambda: self.fail("it began")
        for why, trouble in (("enough free space", mock.patch.object(shutil, "disk_usage", return_value=mock.Mock(free=1000))),
                             ("couldn't be copied", mock.patch.object(Update, "copy_database", side_effect=sqlite3.DatabaseError("malformed"))),
                             ("doesn't answer as it should", mock.patch.object(self.dns, "ask", return_value=None))):
            with self.subTest(why), trouble:
                self.assertTrue(self.fails(why).startswith("Nothing was changed"))
        self.pi.write(VERSIONS, FILE.replace("GITHUB_", "X_"))
        self.fails("no newer version")
        self.pi.write(VERSIONS, FILE)
        self.pi.write(PIHOLE_TOML, self.pi.read(PIHOLE_TOML) + '\n[webserver.paths]\nwebroot = "/etc"\n')
        self.fails("other folders")

    def test_wherever_it_is_cut_off(self):
        """As when the power goes. What runs next always finds a whole Pi-hole, the old or the new one."""
        run, rename, rmtree, count = self.pi.run, Path.rename, shutil.rmtree, [0]

        def counted(real):
            def step(*args, **options):
                count[0] -= 1
                if count[0] == 0:
                    raise Killed
                return real(*args, **options)
            return step
        for broken in (False, True):
            self.updater = (lambda: self.good() and self.pi.write(PROGRAM, "broken")) if broken else self.good
            for number in range(1, 200):
                self.pi.write(PROGRAM, "old")      # the round before may have finished it
                self.pi.write(VERSIONS, FILE)
                self.pi.path("/opt/pihole/new.sh").unlink(missing_ok=True)
                self.assertEqual(self.pihole(), self.before)
                count[0] = number
                try:
                    with mock.patch.object(self.pi, "run", counted(run)), mock.patch.object(Path, "rename", counted(rename)), mock.patch.object(shutil, "rmtree", counted(rmtree)):
                        self.update()
                except Killed:
                    ended = False
                except InstallError:
                    ended = True
                else:
                    ended = True
                with self.subTest(broken=broken, number=number):
                    # And once more while it's put back.
                    count[0] = number % 7 + 1
                    try:
                        with mock.patch.object(self.pi, "run", counted(run)), mock.patch.object(Path, "rename", counted(rename)), mock.patch.object(shutil, "rmtree", counted(rmtree)):
                            put_back_unfinished(self.installer())
                    except Killed:
                        pass
                    put_back_unfinished(self.installer())
                    self.nothing_left()
                    now = self.pihole()
                    if now != self.before:      # then it was finished: all of the new one
                        self.assertEqual((broken, self.pi.read(PROGRAM), self.pi.read("/opt/pihole/new.sh")), (False, "new", "new"))
                    self.assertIn("pihole-FTL", self.pi.running)
                if ended:
                    break
            self.assertTrue(ended)
            self.assertGreater(number, 20)

    def test_apply_and_undo_put_it_back_first(self):
        for work in ("apply", "undo"):
            def stop():
                self.good()
                raise Killed
            self.updater = stop
            with self.assertRaises(Killed):
                self.update()
            self.assertIn("Put the Pi-hole from before an interrupted update back", self.installer().plan())
            getattr(self.installer(), work)()
            self.assertEqual(self.pi.read(PROGRAM), "old")
            self.nothing_left()
