"""Backups on made-up Pis: one makes it, and another one with another address gets it."""

import io
import json
import re
import shutil
import sqlite3
import tarfile
import zipfile
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest import mock

from pinest import backup
from pinest.backup import ABOUT, ADMIN, ADMIN_FILE, DATABASE, HISTORY, OURS, PIHOLE, RECORD, TOP, UNPACKED, WORK, Restore, free_name, make, read, settings_here
from pinest.dns import Answer
from pinest.doctor import Doctor
from pinest.generate import PASSWORDS
from pinest.install import APP_PASSWORD, GRAVITY, PIHOLE_PASSWORD, PIHOLE_TOML, Installer, InstallError
from pinest.pihole import FOLDER, PATHS, UNIT_FILE
from pinest.settings import AppSettings, Link, parse, render
from pinest.setup import SETTINGS
from tests.test_install import HOME, FakeDns, FakePi, PiTest

OLD = replace(HOME, ip="10.20.30.99", interface="wlan0", domain="old.example.com", links=(Link("Printer", "http://10.20.30.9"),),
              apps=(AppSettings("notes", "notes"),))
HASH = "scrypt$32768$8$1$" + "ab" * 16 + "$" + "cd" * 32


class Killed(BaseException):
    pass


class BackupPi(FakePi):
    """With Pi-hole's own export and import, as the real ones were on 2026-12-24."""
    refuses = False

    def __init__(self, root, ip="10.20.30.40", card="eth0"):
        self.ip, self.card = ip, card
        super().__init__(root)

    def run_ip(self, *args):
        return super().run_ip(*args).replace("10.20.30.40", self.ip).replace("eth0", self.card)

    def rows(self, sql, *values):
        self.lists()
        with closing(sqlite3.connect(self.path(GRAVITY))) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS domainlist (domain TEXT)")
            return db.execute(sql, values).fetchall()

    def history(self, *names, version=21):
        """Pi-hole's history gets these names. Says what's in it."""
        self.path(DATABASE).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path(DATABASE))) as db, db:
            db.executescript("CREATE TABLE IF NOT EXISTS ftl (id INTEGER PRIMARY KEY, value); CREATE TABLE IF NOT EXISTS queries (domain)")
            db.execute("INSERT OR IGNORE INTO ftl VALUES (0, ?)", (version,))
            db.executemany("INSERT INTO queries VALUES (?)", [(name,) for name in names])
            return [row[0] for row in db.execute("SELECT domain FROM queries")]

    def run_env(self, _, folder, program, what):
        assert (program, what) == ("pihole-FTL", "--teleporter")
        with zipfile.ZipFile(Path(folder) / "pi-hole_teleporter.zip", "w") as archive:
            archive.writestr("etc/pihole/pihole.toml", self.read(PIHOLE_TOML))
            archive.writestr("lists", json.dumps(self.rows("SELECT address, number FROM adlist")))
            archive.writestr("names", json.dumps(self.rows("SELECT domain FROM domainlist")))
        return ""

    def run_pihole_FTL(self, what, *args):
        if what != "--teleporter":
            return super().run_pihole_FTL(what, *args)
        assert "pihole-FTL" not in self.running, "it would go on with its old settings"
        if self.refuses:
            return False
        with zipfile.ZipFile(args[0]) as archive:
            self.write(PIHOLE_TOML, archive.read("etc/pihole/pihole.toml").decode())
            for table, name in (("adlist (address, number)", "lists"), ("domainlist (domain)", "names")):
                self.rows(f"DELETE FROM {table.split()[0]}")
                for row in json.loads(archive.read(name)):
                    self.rows(f"INSERT INTO {table} VALUES ({', '.join('?' * len(row))})", *row)
        return ""


class BackupTest(PiTest):
    def setUp(self):
        super().setUp()
        self.pi = BackupPi(self.folder / "pi")
        self.dns = FakeDns(self.pi)
        self.old = BackupPi(self.folder / "old", OLD.ip, OLD.interface)
        self.said = []
        for path in PATHS[:4]:
            self.pi.write(f"{path}/file", "x")

    def on(self, pi, settings):
        made = self.installer(settings)
        installer = Installer(pi, settings, root=self.root, say=self.said.append)
        installer.dns, installer.http, installer.sleep = FakeDns(pi), made.http, made.sleep
        installer.pihole_api, installer.ask_app = pi.pihole_api, made.ask_app
        return installer

    def set_up(self, pi, settings, name, password="scrypt", page="$BALLOON$page"):
        pi.write(SETTINGS, "# mine\n" + render(settings))
        self.on(pi, settings).apply()
        pi.write(ADMIN_FILE, HASH.replace("scrypt", password) + "\n")
        pi.path(PIHOLE_PASSWORD).unlink(missing_ok=True)
        pi.run_pihole_FTL("--config", "webserver.api.pwhash", page)
        pi.rows("INSERT INTO domainlist VALUES (?)", name)

    def backed_up(self, **toml):
        self.set_up(self.old, OLD, "good.example.org")
        for key, value in toml.items():
            self.old.run_pihole_FTL("--config", key.replace("__", "."), json.dumps(value))
        path = self.folder / "it.tar.gz"
        make(self.on(self.old, OLD), path)
        return path

    def with_history(self, *names, **more):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.history(*names, **more)
        make(self.on(self.old, OLD), self.folder / "it.tar.gz", history=True)
        return self.folder / "it.tar.gz"

    def restore(self, path, safety=None):
        self.pi._state = None
        saved, text = read(path), self.pi.read(SETTINGS)
        settings = settings_here(saved, self.pi, parse(text) if text else None)
        restore = Restore(self.on(self.pi, settings), saved, path, safety or self.folder / "safety.tar.gz", None, lambda s: self.on(self.pi, s))
        self.steps = restore.steps()
        restore.run()
        return settings

    def names(self):
        return [row[0] for row in self.pi.rows("SELECT domain FROM domainlist")]

    def is_back(self):
        """Everything from the other Pi, with the address of this one."""
        settings = parse(self.pi.read(SETTINGS))
        self.assertEqual((settings.ip, settings.interface, settings.domain, settings.links), (HOME.ip, HOME.interface, OLD.domain, OLD.links))
        file = self.pi.pihole()
        self.assertEqual(file["misc"]["dnsmasq_lines"], ["address=/old.example.com/10.20.30.40", "local=/old.example.com/"])
        self.assertEqual(file["webserver"]["api"]["pwhash"], "$BALLOON$page")
        self.assertEqual(self.names(), ["good.example.org"])
        self.assertEqual(self.pi.read(ADMIN_FILE).strip(), HASH)
        self.assertIn("pihole -g", self.pi.commands)
        self.assertIsNone(self.pi.read(PIHOLE_PASSWORD))
        self.assertEqual((self.pi.read(APP_PASSWORD), file["webserver"]["api"]["app_pwhash"]), ("app-password\n", "$BALLOON-SHA256$app"))
        self.nothing_left()
        self.assertEqual(self.on(self.pi, settings).plan(), [])

    def nothing_left(self):
        for path in (RECORD, FOLDER, UNIT_FILE, UNPACKED):
            self.assertIsNone(self.pi.read(path) if not self.pi.path(path).is_dir() else "", path)
        self.assertIn("pihole-FTL", self.pi.running)


class MakeTest(BackupTest):
    def test_it_changes_nothing_and_says_nothing_readable(self):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.lists()
        before = self.old.snapshot()
        self.old.commands.clear()
        path = self.folder / "it.tar.gz"
        make(self.on(self.old, OLD), path)
        self.assertEqual(self.old.snapshot(), before)
        self.assertEqual([c for c in self.old.commands if not re.match(r"env -C \S+ pihole-FTL --teleporter$", c)], [])
        self.assertEqual([p.name for p in self.folder.glob("*.tar.gz*")], ["it.tar.gz"])
        with tarfile.open(path) as archive:
            self.assertEqual(archive.getnames(), [f"{TOP}/{name}" for name in (ABOUT, OURS, ADMIN, PIHOLE)])
            for member in archive:
                self.assertNotIn(b"app-password", archive.extractfile(member).read())
        saved = read(path)
        self.assertEqual((saved.settings, saved.about["blocks"], saved.about["own_pihole"]), (OLD, True, False))

    def test_one_that_fails_leaves_no_file(self):
        self.set_up(self.old, OLD, "good.example.org")
        for trouble in (mock.patch.object(self.old, "run_env", lambda *_: False), mock.patch.object(self.old, "run_env", lambda *_: ""),
                        mock.patch.object(backup, "pack", side_effect=OSError("No space left")), mock.patch.object(backup, "pack", lambda *_: None)):
            with trouble, self.assertRaisesRegex(InstallError, "^Nothing was changed. The backup couldn't be made"):
                make(self.on(self.old, OLD), self.folder / "it.tar.gz")
            self.assertEqual([p for p in self.folder.iterdir() if "tar" in p.name], [])

    def test_the_history_only_when_asked(self):
        path = self.with_history("old.example")
        self.assertTrue(read(path).history)
        make(self.on(self.old, OLD), path)
        self.assertFalse(read(path).history)
        self.assertEqual([p.name for p in self.old.path(WORK).glob("backup-*")], [])
        self.old.path(DATABASE).unlink()
        with self.assertRaisesRegex(InstallError, "keeps no history"):
            make(self.on(self.old, OLD), path, history=True)
        self.old.history("x")
        with mock.patch.object(shutil, "disk_usage", return_value=mock.Mock(free=1000)), self.assertRaisesRegex(InstallError, "enough free space"):
            make(self.on(self.old, OLD), path, history=True)

    def test_what_a_killed_one_left_goes(self):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.write(f"{WORK}/backup-x/history.db", "x")
        make(self.on(self.old, OLD), self.folder / "it.tar.gz")
        self.assertFalse(self.old.path(f"{WORK}/backup-x").exists())

    def test_names_never_meet(self):
        with mock.patch.object(backup, "datetime", mock.Mock(now=lambda: datetime(2026, 12, 24, 18, 30))):
            first = free_name(self.folder)
            first.write_text("")
            self.assertEqual((first.name, free_name(self.folder).name), ("pinest-backup-2026-12-24-1830.tar.gz", "pinest-backup-2026-12-24-1830-2.tar.gz"))


class ReadTest(BackupTest):
    def packed(self, files, change=lambda member: None):
        path = self.folder / "changed.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            for name, content in files:
                member = tarfile.TarInfo(name if "/" in name else f"{TOP}/{name}")
                member.size = len(content)
                change(member)
                archive.addfile(member, io.BytesIO(content))
        return path

    def refused(self, path, why):
        before = self.pi.snapshot()
        with self.assertRaisesRegex(InstallError, why):
            self.restore(path)
        self.assertEqual(self.pi.snapshot(), before)

    def test_what_is_refused(self):
        good = self.backed_up()
        with tarfile.open(good) as archive:
            files = {m.name.removeprefix(f"{TOP}/"): archive.extractfile(m).read() for m in archive}

        def but(**changes):
            """With right checksums, as from someone who knows how."""
            new = {**files, **{{"about": ABOUT, "ours": OURS, "admin": ADMIN, "pihole": PIHOLE}[k]: v for k, v in changes.items()}}
            about = json.loads(new[ABOUT])
            about["files"] = {name: backup.hashlib.sha256(c).hexdigest() for name, c in new.items() if name != ABOUT}
            return [(ABOUT, json.dumps(about).encode()), *((n, c) for n, c in new.items() if n != ABOUT)]

        def about(**changes):
            return but(about=json.dumps(json.loads(files[ABOUT]) | changes).encode())

        def link(member):
            if member.name.endswith(ADMIN):
                member.type, member.linkname, member.size = tarfile.SYMTYPE, "/etc/shadow", 0
        self.assertEqual(read(self.packed(but())).settings, OLD)
        for why, path in {
            "There's no file": lambda: self.folder / "nothing",
            "checksum is wrong": lambda: self.packed([(n, c + b"\n# x" if n == OURS else c) for n, c in files.items()]),
            "isn't complete": lambda: self.packed(
                [(ABOUT, json.dumps(json.loads(files[ABOUT]) | {"files": {}}).encode()), *list(files.items())[1:]]),
            "a newer ThePiNest, 99.0.0. First run": lambda: self.packed(about(version="99.0.0")),
            "made by a newer": lambda: self.packed([(ABOUT, json.dumps(json.loads(files[ABOUT]) | {"format": 2}).encode()), ("apps", b"x")]),
            "isn't a backup of ThePiNest": lambda: self.packed([("something", b"x")]),
            "can't be part of a backup: 'pinest-backup/../../etc/passwd'": lambda: self.packed([*files.items(), ("pinest-backup/../../etc/passwd", b"x")]),
            "can't be part of a backup: 'pinest-backup/password'": lambda: self.packed(files.items(), link),
            "where the password should be": lambda: self.packed(but(admin=b"hello")),
            "settings in this backup can't be used": lambda: self.packed(but(ours=b"[network]\nip = 5\n")),
            "can't be read as a backup": lambda: self.packed(but(pihole=files[PIHOLE][:200])),
            "can't be read as a backup: ": lambda: self.packed(about(lists=["file:///etc/passwd"])),
            "wrong kind": lambda: self.packed(about(blocks="yes")),
        }.items():
            with self.subTest(why):
                self.refused(path(), why)
        whole = good.read_bytes()
        for size in (0, 10, 500, len(whole) // 2, len(whole) - 200):      # a copy that was cut off
            good.write_bytes(whole[:size])
            with self.subTest(size):
                self.refused(good, "backup")


class RestoreTest(BackupTest):
    def test_on_a_new_card(self):
        self.restore(self.backed_up())
        self.is_back()
        self.assertFalse((self.folder / "safety.tar.gz").exists())
        self.assertEqual([t[3:] for t in self.said if t.startswith("== ")][-len(self.steps):], [name for name, _ in self.steps])
        settings = parse(self.pi.read(SETTINGS))
        self.assertEqual(settings.apps, ())      # they aren't in it
        self.on(self.pi, settings).undo()        # and what was here before pinest is what this card had
        self.assertEqual(self.pi.pihole()["misc"]["dnsmasq_lines"], [])

    def test_on_a_pi_in_use(self):
        path = self.backed_up()
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        self.assertEqual(self.names(), ["mine.example.org"])
        self.restore(path)
        self.is_back()
        self.assertEqual(self.steps[0][0], backup.FIRST)
        self.assertEqual(parse(self.pi.read(f"{SETTINGS}")).domain, OLD.domain)
        self.restore(self.folder / "safety.tar.gz", self.folder / "second.tar.gz")      # and back again
        self.assertEqual((parse(self.pi.read(SETTINGS)), self.names()), (HOME, ["mine.example.org"]))
        self.assertTrue(self.pi.read(SETTINGS).startswith("# mine"))
        self.assertEqual(self.pi.pihole()["webserver"]["api"]["pwhash"], "$BALLOON$mine")
        self.nothing_left()

    def test_the_history(self):
        path = self.with_history("old.example")
        self.restore(path)      # a new card, where Pi-hole has none yet
        self.is_back()
        self.assertEqual(self.pi.history(), ["old.example"])

    def test_the_history_of_a_pi_in_use(self):
        path = self.with_history("old.example")
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        self.pi.history("mine.example")
        self.restore(path)
        self.is_back()
        self.assertEqual(self.pi.history(), ["old.example"])
        self.restore(self.folder / "safety.tar.gz", self.folder / "second.tar.gz")
        self.assertEqual(self.pi.history(), ["mine.example"])
        make(self.on(self.old, OLD), path)      # one without history leaves what's here
        self.restore(path, self.folder / "third.tar.gz")
        self.assertEqual(self.pi.history(), ["mine.example"])
        self.assertFalse(read(self.folder / "third.tar.gz").history)

    def test_a_history_that_can_not_be_used_goes_back(self):
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        self.pi.history("mine.example")
        for number, (why, version, trouble) in enumerate((("from a newer Pi-hole", 22, mock.patch.object(self.pi, "refuses", False)), ("can't be used", "x", mock.patch.object(self.pi, "refuses", False)),
                                                         ("didn't work", 21, mock.patch.object(self.pi, "refuses", True)))):
            self.old.path(DATABASE).unlink(missing_ok=True)
            path = self.with_history("old.example", version=version)
            with self.subTest(why), trouble, self.assertRaisesRegex(InstallError, f"(?s)everything is as it was before.*{why}"):
                self.restore(path, self.folder / f"safety{number}.tar.gz")
            self.assertEqual((self.pi.history(), self.names()), (["mine.example"], ["mine.example.org"]))
            self.nothing_left()

    def test_what_does_not_fit_here(self):
        self.restore(self.backed_up(dhcp__active=True, dns__interface="wlan0", webserver__port="80o"))
        self.assertEqual((self.pi.pihole()["dhcp"]["active"], self.pi.pihole()["dns"]["interface"]), (False, "eth0"))
        self.assertIn("8081", self.pi.pihole()["webserver"]["port"])
        self.assertIn("(DHCP)", " ".join(self.said))
        self.is_back()

    def test_the_same_address_keeps_dhcp(self):
        path = self.backed_up(dhcp__active=True)
        self.pi.ip, self.pi.card = OLD.ip, OLD.interface
        self.restore(path)
        self.assertTrue(self.pi.pihole()["dhcp"]["active"])

    def test_a_random_password_stays_where_it_is(self):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.write(PIHOLE_PASSWORD, "random\n")
        self.old.path(ADMIN_FILE).unlink()
        make(self.on(self.old, OLD), self.folder / "it.tar.gz")
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        self.restore(self.folder / "it.tar.gz")
        self.assertEqual(self.pi.pihole()["webserver"]["api"]["pwhash"], "$BALLOON$mine")
        self.assertEqual(self.pi.read(ADMIN_FILE).strip(), HASH)

    def test_only_pi_holes_page_had_a_password(self):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.path(ADMIN_FILE).unlink()
        make(self.on(self.old, OLD), self.folder / "it.tar.gz")
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        self.restore(self.folder / "it.tar.gz")
        self.assertEqual(self.pi.read(ADMIN_FILE), f"{HASH}\nseparate\n")

    def test_an_own_pihole_gets_no_default_list(self):
        self.set_up(self.old, OLD, "good.example.org")
        self.old.remember(pihole=False, lists=[])
        self.old.lists("DELETE FROM adlist")
        self.old.blocklist = False      # the made-up ad names are only in the default one
        self.old.lists("INSERT INTO adlist (address, number) VALUES ('https://example.com/own.txt', 5)")
        make(self.on(self.old, OLD), self.folder / "it.tar.gz")
        self.restore(self.folder / "it.tar.gz")
        self.assertEqual(self.pi.lists(), ["https://example.com/own.txt"])

    def test_one_that_does_not_work_goes_back(self):
        path = self.backed_up()
        self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
        before, added = self.pi.pihole(), self.pi.added()

        def refuses():
            return mock.patch.object(self.pi, "refuses", True)

        def dead():
            real = FakeDns.ask
            return mock.patch.object(FakeDns, "ask", lambda dns, *a, **k: None if "good.example.org" in self.names() else real(dns, *a, **k))

        def no_ads():
            real = FakeDns.ask
            return mock.patch.object(FakeDns, "ask", lambda dns, name, *a, **k: Answer("NOERROR", ["1.2.3.4"]) if name.endswith("doubleclick.net")
                                     and "good.example.org" in self.names() else real(dns, name, *a, **k))
        for why, trouble in (("didn't work", refuses), ("doesn't answer", dead), ("doesn't block ads", no_ads)):
            with self.subTest(why), trouble(), self.assertRaisesRegex(InstallError, f"(?s)everything is as it was before.*{why}"):
                self.restore(path)
            self.assertEqual((self.pi.pihole(), self.names(), parse(self.pi.read(SETTINGS))), (before, ["mine.example.org"], HOME))
            self.assertEqual(self.pi.added(), added)
            self.assertEqual(self.pi.read(ADMIN_FILE).strip(), HASH)
            self.nothing_left()
            self.assertEqual(self.on(self.pi, HOME).plan(), [])

    def test_a_new_card_that_can_not_go_on(self):
        path = self.backed_up()
        self.pi.refuses = True
        with self.assertRaisesRegex(InstallError, r"run the same command again:\nsudo pinest restore .*it\.tar\.gz"):
            self.restore(path)
        self.assertIn("pihole-FTL", self.pi.running)
        doctor = Doctor(self.on(self.pi, parse(self.pi.read(SETTINGS))), newest=lambda: None)
        self.assertIn(f"To finish it: sudo pinest restore {path}", " ".join(fix for _, _, fix in doctor.run()))
        self.pi.refuses = False
        self.restore(path)
        self.is_back()

    def test_without_the_internet_for_the_lists(self):
        path = self.backed_up()
        self.set_up(self.pi, HOME, "mine.example.org")
        with mock.patch.object(self.pi, "run_pihole", lambda *_: False):
            self.restore(path)
        self.assertEqual(self.names(), ["good.example.org"])
        self.assertIn("couldn't be downloaded", " ".join(self.said))

    def cut_off(self, used):
        """As when the power goes, at every change of the restore itself. Of the ones in apply it's every sixth: tests/test_update.py has them all.
        The same command always finishes it."""
        path, start = self.with_history("old.example"), self.folder / "start"
        if used:
            self.set_up(self.pi, HOME, "mine.example.org", page="$BALLOON$mine")
            self.pi.history("mine.example")
        shutil.copytree(self.pi.root, start)
        fresh = {name: set(getattr(self.pi, name)) for name in ("packages", "running", "enabled", "masked", "users")}
        blocked, count, where = self.pi.blocklist, [0], []

        def counted(real):
            def step(*args, **options):
                count[0] -= 1
                where.append(next((t[3:] for t in reversed(self.said) if t.startswith("== ")), ""))
                if count[0] == 0:
                    raise Killed
                return real(*args, **options)
            return step
        run, write, numbers = self.pi.run, self.pi.write, [0]      # the first round isn't cut off
        own = ("", backup.FIRST, backup.LAST)
        for number in numbers:
            self.said.clear()
            shutil.rmtree(self.pi.root)
            shutil.copytree(start, self.pi.root)
            for name, was in fresh.items():
                setattr(self.pi, name, set(was))
            self.pi.blocklist = blocked
            (self.folder / "safety.tar.gz").unlink(missing_ok=True)
            count[0] = number
            with mock.patch.object(self.pi, "run", counted(run)), mock.patch.object(self.pi, "write", counted(write)):
                try:
                    self.restore(path)
                    self.assertEqual(number, 0)
                    numbers += [n for n, step in enumerate(where, 1) if step in own or n % 6 == 0]
                except Killed:
                    pass
            with self.subTest(number=number):
                if number:
                    self.restore(path)
                self.is_back()
                self.assertEqual(self.pi.history(), ["old.example"])
                if used:
                    self.assertEqual(read(self.folder / "safety.tar.gz").settings, HOME)      # never of something halfway
        self.assertGreater(len(numbers), 25)

    def test_wherever_it_is_cut_off_on_a_new_card(self):
        self.cut_off(False)

    def test_wherever_it_is_cut_off_on_a_pi_in_use(self):
        self.cut_off(True)
