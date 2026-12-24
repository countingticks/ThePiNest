"""Updating Pi-hole, with a way back. Pi-hole's own updater does the work, and none of its files are changed here.

That updater has no way back, and it says that all went well also when it stopped halfway. So there's a copy of everything first, and afterwards only
the versions, DNS, blocking and its page count. The copy in FOLDER is there exactly as long as an update isn't finished. Whoever finds it puts it back:
the same command, "pinest apply", or UNIT, which systemd starts when the apps page's work was killed, and when the Pi starts.
"""

import json
import os
import re
import shutil
import signal
import sqlite3
from contextlib import closing

from .machine import CommandError, InstallError

VERSIONS = "/etc/pihole/versions"      # Pi-hole looks for new ones every day
PARTS = {"CORE": "Core", "WEB": "web", "FTL": "FTL"}
NUMBER = r"v(\d{1,5}(?:\.\d{1,5}){1,3})"

FOLDER = "/var/lib/pinest/pihole-before"
CONFIG = "/etc/pihole"
PAGES = "/var/www/html/admin"
PATHS = (CONFIG, "/etc/.pihole", "/opt/pihole", PAGES, "/usr/bin/pihole-FTL", "/usr/local/bin/pihole", "/etc/systemd/system/pihole-FTL.service",
         "/etc/cron.d/pihole", "/etc/logrotate.d/pihole", "/etc/bash_completion.d/pihole", "/etc/bash_completion.d/pihole-FTL")
DATABASES = ("gravity.db", "pihole-FTL.db")      # Pi-hole writes to them all the time
SPARE = 200 * 1024**2

UNIT = "pinest-pihole-back.service"
UNIT_FILE = f"/etc/systemd/system/{UNIT}"
UNIT_TEXT = f"""\
# Written by pinest while it updates Pi-hole, and gone after that. When it's killed, or the Pi loses its power meanwhile, this puts the version before back.
[Unit]
Description=Puts Pi-hole back after an update that was interrupted
After=network-online.target pihole-FTL.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/pinest update pihole --back

[Install]
WantedBy=multi-user.target
"""

BACK = "Going back to the version before"
STEPS = (("A copy of Pi-hole", 2), ("New version", 6), ("Last checks", 2))
SAID = "The last things it said:"      # the page shows what comes after this as it is


def versions(text):
    """(what's installed, what's new) from Pi-hole's file, each as {part: "6.7"}. Someone who's on another branch than master gets nothing new."""
    found = dict(line.split("=", 1) for line in (text or "").splitlines() if "=" in line)
    installed, new = {}, {}
    for part in PARTS:
        now, newest = (re.fullmatch(NUMBER, found.get(key, "")) for key in (f"{part}_VERSION", f"GITHUB_{part}_VERSION"))
        if now:
            installed[part] = now[1]
            if newest and found.get(f"{part}_BRANCH") == "master" and numbers(newest[1]) > numbers(now[1]):
                new[part] = newest[1]
    return installed, new


def numbers(version):
    return [int(n) for n in version.split(".")]


def in_words(these):
    return ", ".join(f"{PARTS[part]} {version}" for part, version in these.items())


def unfinished(machine):
    return machine.path(FOLDER).exists()


def leftovers(machine):
    """Did an update stop somewhere, also just before or after there was a copy?"""
    return any(machine.path(path).exists() for path in (FOLDER, f"{FOLDER}.new", UNIT_FILE))


class Update:
    def __init__(self, installer):
        self.i, self.m = installer, installer.m

    def run(self):
        # Ctrl+C, or the Pi shutting down, doesn't stop it halfway. If that ends Pi-hole's updater, the version before comes back.
        before = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            self.work()
        finally:
            signal.signal(signal.SIGINT, before)

    def now(self):
        return versions(self.m.read(VERSIONS))

    def work(self):
        put_back_unfinished(self.i)
        installed, new = self.now()
        why = self.why_not(new)
        if why:
            raise InstallError(f"Nothing was changed. {why}")
        blocks = self.blocks()
        self.i.say("== A copy of Pi-hole")
        self.save()
        try:
            self.i.say("== New version")
            said = self.update()
            now, _ = self.now()
            missing = [part for part in new if now.get(part) in (None, installed[part])]
            if missing == list(new) and self.i.pihole_works():
                finished(self.m)
                raise NotInstalled("Nothing was changed. Pi-hole's own updater didn't install the new version. Maybe GitHub doesn't answer right now, "
                                   f"so try again in an hour.\n{SAID}\n{said}")
            if missing:
                raise InstallError(f"Its updater stopped before it was finished.\n{SAID}\n{said}")
            self.i.say("== Last checks")
            self.check(blocks)
        except NotInstalled as exc:
            raise InstallError(str(exc)) from None
        except (InstallError, CommandError, OSError) as exc:
            raise self.go_back(str(exc)) from None
        finished(self.m)

    def why_not(self, new):
        if not new:
            return "Pi-hole knows of no newer version. It looks for one every day."
        if self.elsewhere():
            return "This Pi-hole is in other folders than usual, so there would be no way back.\nTo update it yourself: sudo pihole -up"
        if not self.i.wait_for(self.i.pihole_works, 5):
            return "Pi-hole doesn't answer as it should right now, and that has to be solved first.\nTo see what's wrong: pinest doctor"
        return ""

    def elsewhere(self):
        """Is Pi-hole in other folders than the ones that are copied?"""
        paths = self.i.pihole_file().get("webserver", {}).get("paths", {})
        return f"{paths.get('webroot', '/var/www/html')}{paths.get('webhome', '/admin/')}".rstrip("/") != PAGES or any(self.m.path(p).is_symlink() for p in PATHS)

    def blocks(self):
        """Through the Pi's address: lookups through 127.0.0.1 skip blocking."""
        from .install import AD_NAMES
        return any(answer and answer.blocked for answer in (self.i.dns.ask(name, server=self.i.settings.ip) for name in AD_NAMES))

    def update(self):
        """The last things its updater said."""
        self.i.apt("check", timeout=600)      # it doesn't wait for other installations
        before = self.i.all_packages()
        try:
            _, out = self.m.run("timeout", "-k", "10", "900", "/usr/local/bin/pihole", "-up", timeout=960)
        finally:
            self.i.remember_new(before)
        lines = [re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line.rstrip().split("\r")[-1]) for line in out.split("\n")]
        return "\n".join([line for line in lines if line][-12:])

    def check(self, blocked):
        self.i.set_up_pihole()      # also when the new version did something to our settings
        if not self.i.wait_for(lambda: self.i.http("http://127.0.0.1/admin/login", f"pihole.{self.i.settings.domain}") == 200):
            raise InstallError("Its page doesn't answer.")
        from .install import PIHOLE_CLI
        if self.m.read(PIHOLE_CLI):
            with self.i.pihole_session() as session:
                if not session:
                    raise InstallError("Nobody can sign in to it.")
        if blocked and not self.i.wait_for(self.blocks):
            raise InstallError("It doesn't block ads any more.")

    # ── The copy ──────────────────────────────────────────────────────────

    def save(self):
        m, new = self.m, self.m.path(f"{FOLDER}.new")
        there = [path for path in PATHS if m.path(path).exists()]
        size = sum(file.stat().st_size for path in there for file in (m.path(path).rglob("*") if m.path(path).is_dir() else (m.path(path),))
                   if file.is_file() and not file.is_symlink())
        new.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        if shutil.disk_usage(new.parent).free < 2 * size + SPARE:
            raise InstallError("Nothing was changed. There isn't enough free space for a copy of Pi-hole, and without that there would be no way back.")
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(mode=0o700)
        try:
            for number, path in enumerate(there):
                m.do("cp", "-a", str(m.path(path)), str(new / str(number)), timeout=1800)
            for name in DATABASES:
                self.copy_database(name, new / str(there.index(CONFIG)) / name)
            (new / "paths.json").write_text(json.dumps(there), encoding="utf-8")
        except (OSError, ValueError, sqlite3.Error, CommandError) as exc:
            shutil.rmtree(new, ignore_errors=True)
            raise InstallError(f"Nothing was changed. Pi-hole couldn't be copied, so there would be no way back: {exc}") from None
        m.write(UNIT_FILE, UNIT_TEXT, 0o644)
        m.run("systemctl", "daemon-reload")
        m.run("systemctl", "enable", "--quiet", UNIT)
        m.run("sync", "-f", str(new))
        new.rename(m.path(FOLDER))      # from here on it isn't finished

    def copy_database(self, name, copy):
        """Again, and whole: Pi-hole may have written to it while it was copied. Pi-hole goes on meanwhile."""
        source = self.m.path(f"{CONFIG}/{name}")
        if not source.is_file():
            return
        if copy.is_symlink() or source.is_symlink():      # the user pihole can write there, and this is root
            raise OSError(f"{name} is a link")
        for more in ("-wal", "-shm"):
            copy.with_name(name + more).unlink(missing_ok=True)
        os.truncate(copy, 0)      # keeps its owner
        with closing(sqlite3.connect(source, timeout=30)) as here, closing(sqlite3.connect(copy)) as there:
            here.backup(there)

    def go_back(self, reason):
        """The error that says how that went."""
        reason = re.sub(r"^Nothing was changed\S*\s*", "", reason)
        try:
            answers = put_back(self.i)
        except (InstallError, CommandError, OSError) as exc:
            return InstallError(f"The new version of Pi-hole didn't work here, and the one before isn't back yet: {exc}\nRestarting the Pi tries that again.\n"
                                f"You can do it now with: sudo pinest update pihole\nWhat went wrong first: {reason}")
        return InstallError("The new version of Pi-hole didn't work here, so the one before is back" + (" and works as before." if answers else
                            ", but it doesn't answer yet.\nTo see what's wrong: pinest doctor") + f"\nWhat went wrong: {reason}")


class NotInstalled(Exception):
    pass



def put_back_unfinished(installer):
    if unfinished(installer.m):
        put_back(installer)
    elif leftovers(installer.m):
        finished(installer.m)


def put_back(installer):
    """Everything as in the copy. It can stop at any moment and start again. Says whether Pi-hole answers then."""
    m = installer.m
    installer.say(f"== {BACK}")
    folder = m.path(FOLDER)
    saved = json.loads((folder / "paths.json").read_text(encoding="utf-8"))
    m.run("systemctl", "stop", "pihole-FTL", timeout=120)
    for path in PATHS:
        target, temp = m.path(path), m.path(f"{path}.pinest-back")
        delete(temp)
        if path in saved:
            target.parent.mkdir(parents=True, exist_ok=True)
            m.do("cp", "-a", str(folder / str(saved.index(path))), str(temp), timeout=1800)
        delete(target)
        if path in saved:
            temp.rename(target)
    m.run("systemctl", "daemon-reload")
    m.run("systemctl", "reset-failed", "pihole-FTL")      # one that crashed too often may not start any more
    m.do("systemctl", "start", "pihole-FTL", timeout=120)
    finished(m)

    def answers():      # not whether the internet works: that may be why the update failed
        answer = installer.dns.ask(installer.settings.domain)
        return answer is not None and answer.addresses == [installer.settings.ip]
    return installer.wait_for(answers)


def delete(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def finished(machine):
    """The copy isn't needed any more. It goes in one step, so there's never half of one."""
    folder, gone = machine.path(FOLDER), machine.path(f"{FOLDER}.new")
    if folder.exists():
        shutil.rmtree(gone, ignore_errors=True)
        folder.rename(gone)
    shutil.rmtree(gone, ignore_errors=True)
    if machine.path(UNIT_FILE).exists():
        machine.run("systemctl", "disable", "--quiet", UNIT)
        machine.path(UNIT_FILE).unlink(missing_ok=True)
        machine.run("systemctl", "daemon-reload")
