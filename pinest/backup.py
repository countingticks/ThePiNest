"""One file with everything that makes this home what it is, and putting it back on this Pi or another one.

In it: the settings, the password's hash, what Pi-hole itself exports, and its history for who asks for that. What pinest found on this card before it was installed isn't in it, because on
another card that would make undo do the wrong thing. Neither are apps, for now.

A restore writes down in RECORD that it began, so the same command goes on when it was cut off. Pi-hole has the same way back as in an update, see pihole.py.
"""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import tarfile
import tempfile
import tomllib
import zipfile
import zlib
from contextlib import closing, suppress
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from . import VERSION, network
from .generate import PASSWORDS, USER, pihole_settings
from .install import APP_HASH, PIHOLE_PASSWORD, PIHOLE_TOML, InstallError
from .machine import RESTORE as RECORD
from .machine import CommandError
from .pihole import CONFIG, SPARE, Update, finished, put_back, put_back_unfinished
from .settings import BLOCKLISTS, Settings, SettingsError, check_value, parse, render
from .setup import SETTINGS
from .update import GOING_BACK, is_newer

FORMAT = 1
TOP = "pinest-backup"      # the folder in the archive
ABOUT, OURS, ADMIN, PIHOLE, HISTORY = "backup.json", "pinest.toml", "password", "pihole.zip", "history.db"
MOST = {ABOUT: 1024**2, OURS: 1024**2, ADMIN: 4096, PIHOLE: 128 * 1024**2,      # Pi-hole itself doesn't take more than that
        HISTORY: 4 * 1024**3}      # never in the memory
DATABASE = f"{CONFIG}/pihole-FTL.db"
WORK = "/var/lib/pinest"      # on the card: /tmp is in the memory
UNPACKED = f"{WORK}/history.new"
ADMIN_FILE = f"{PASSWORDS}/password"
SEPARATE = "separate"      # as in base/dashboard/server/auth.py
PAGE_HASH = "webserver.api.pwhash"
EXPORTED = "etc/pihole/pihole.toml"

STEPS = (("Copying", 1),)
FIRST, LAST = "A backup of how it is now", "Pi-hole from the backup"


@dataclass(frozen=True)
class Backup:
    about: dict
    settings: Settings
    text: str              # the settings file as it was, with its comments
    password: str | None
    pihole: bytes
    pihole_file: dict      # Pi-hole's own settings, only to look at

    @property
    def history(self):
        return HISTORY in self.about["files"]

    @property
    def made(self):
        when = datetime.fromisoformat(self.about["made"])
        return f"{when.day} {when:%B %Y, %H:%M}"


# ── Making one ────────────────────────────────────────────────────────────

def free_name(folder):
    """Where the next one goes."""
    name = f"pinest-backup-{datetime.now():%Y-%m-%d-%H%M}"
    return next(path for number in range(1, 1000)
                if not os.path.lexists(path := Path(folder).absolute() / f"{name}{f'-{number}' if number > 1 else ''}.tar.gz"))


def make(installer, target, owner=None, history=False):
    """Changes nothing on the Pi. history: also every lookup Pi-hole remembers. owner: (user, group), the only one who can read the file besides root."""
    space = installer.m.path(WORK)
    try:
        for left in space.glob("backup-*"):      # from one that was killed
            shutil.rmtree(left, ignore_errors=True)
        with tempfile.TemporaryDirectory(dir=space, prefix="backup-") as folder:      # only root can look into it
            write(collect(installer, Path(folder), target.parent, history), target, owner)
    except (InstallError, CommandError, OSError, sqlite3.Error) as exc:
        raise InstallError(f"Nothing was changed. The backup couldn't be made: {exc}") from None


def write(files, target, owner):
    """Under another name first, and only the real one once it can be read again."""
    temp = target.with_name(f".{target.name}.{secrets.token_hex(4)}")
    try:
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
            if owner and hasattr(os, "fchown"):
                with suppress(PermissionError):      # a USB stick may not know owners
                    os.fchown(file.fileno(), *owner)
            pack(files, file)
            file.flush()
            os.fsync(file.fileno())
        read(temp)      # also compares the checksums
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def collect(installer, folder, target, history):
    """{name: content}, with ABOUT first. The history is a Path, because it can be big."""
    i, m = installer, installer.m
    files = {OURS: m.read(SETTINGS).encode("utf-8", "surrogateescape")}
    password = m.read(ADMIN_FILE)
    if password is not None:
        files[ADMIN] = password.encode()
    m.do("env", "-C", str(folder), "pihole-FTL", "--teleporter", timeout=300)      # it writes into the folder it's started in
    made = list(folder.glob("*.zip"))
    if len(made) != 1:
        raise InstallError("Pi-hole didn't export its settings.")
    files[PIHOLE] = made[0].read_bytes()
    if history:
        files[HISTORY] = copy_history(i, folder, target)
    hashed, ours = i.app_hash(), m.state.get("pihole", {}).get("app_hash")
    about = {
        "format": FORMAT, "version": VERSION, "made": datetime.now().isoformat(timespec="minutes"),
        "lists": i.our_lists(),                                # in Pi-hole because of the settings, not because someone added them there
        "own_pihole": not m.added()["pihole"],                  # it was here before pinest
        "blocks": Update(i).blocks(),
        "random_password": m.read(PIHOLE_PASSWORD) is not None,      # of Pi-hole's page. Nobody knows it, so it's no use elsewhere
        "other_app_password": bool(hashed) and hashed != ours,
        "files": {name: checksum(content) for name, content in files.items()}}
    return {ABOUT: json.dumps(about, indent=2).encode() + b"\n", **files}


def copy_history(installer, folder, target):
    """A whole copy, while Pi-hole goes on."""
    m, copy = installer.m, folder / HISTORY
    if installer.pihole_file().get("files", {}).get("database", DATABASE) != DATABASE or not m.path(DATABASE).is_file():
        raise InstallError("Pi-hole keeps no history here, or not in the usual place. Without it: sudo pinest backup")
    size = sum(m.path(DATABASE + more).stat().st_size for more in ("", "-wal") if m.path(DATABASE + more).exists())
    if size > MOST[HISTORY]:
        raise InstallError("Pi-hole's history is too big. Without it: sudo pinest backup")
    if shutil.disk_usage(folder).free < 2 * size + SPARE or shutil.disk_usage(target).free < size:
        raise InstallError("There isn't enough free space for Pi-hole's history. Without it: sudo pinest backup")
    copy.touch()
    Update(installer).copy_database(Path(DATABASE).name, copy)
    return copy


def checksum(content):
    if isinstance(content, bytes):
        return hashlib.sha256(content).hexdigest()
    with content.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def pack(files, out):
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=6, format=tarfile.USTAR_FORMAT) as archive:
        for name, content in files.items():
            member = tarfile.TarInfo(f"{TOP}/{name}")
            member.mode, member.mtime = 0o600, int(datetime.now().timestamp())
            with io.BytesIO(content) if isinstance(content, bytes) else content.open("rb") as file:
                member.size = file.seek(0, os.SEEK_END)
                file.seek(0)
                archive.addfile(member, file)


# ── Reading one ───────────────────────────────────────────────────────────

def read(path):
    """The Backup in a file, once everything about it is right. Nothing is written."""
    try:
        if not Path(path).is_file():
            raise InstallError(f"There's no file {path}")
        files, sums = unpack(path)
        about = files[ABOUT]
        for name, right in about["files"].items():
            if sums.get(name) != right:
                raise InstallError("This backup is damaged: a checksum is wrong. Use another one.")
        if set(sums) != {ABOUT, *about["files"]} or not {OURS, PIHOLE} <= set(files):
            raise InstallError("This backup isn't complete. Use another one.")
        text = files[OURS].decode("utf-8")
        password = files[ADMIN].decode("ascii") if ADMIN in files else None
        if password is not None and not re.fullmatch(rf"scrypt\$\d{{1,8}}\$\d{{1,3}}\$\d{{1,3}}\$[0-9a-f]+\$[0-9a-f]+\n?(?:{SEPARATE})?\n?", password):
            raise InstallError("This backup can't be used: there's something else in it where the password should be.")
        return Backup(about, parse(text), text, password, files[PIHOLE], look_into(files[PIHOLE]))
    except SettingsError as exc:
        raise InstallError("\n".join(["The settings in this backup can't be used:", *(f"  - {p}" for p in exc.problems)])) from None
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, zlib.error, tarfile.TarError, zipfile.BadZipFile,
            NotImplementedError, RuntimeError) as exc:
        raise InstallError(f"{path} can't be read as a backup: {exc}") from None


def unpack(path):
    """({name: content}, {name: checksum}), and no content for the history. ABOUT comes first, so a file from a newer version is recognised before anything unknown in it."""
    files, sums = {}, {}
    with tarfile.open(path, mode="r:gz") as archive:
        for member in archive:
            name = member.name.removeprefix(f"{TOP}/")
            if not files:
                if name != ABOUT:
                    raise InstallError(f"{path} isn't a backup of ThePiNest.")
            elif name not in MOST or name in sums:
                raise InstallError(f"This can't be part of a backup: {member.name!r}")
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.size > MOST[name]:
                raise InstallError(f"This can't be part of a backup: {member.name!r}")
            if name == HISTORY:
                sums[name] = copy_member(archive.extractfile(member))
                continue
            content = archive.extractfile(member).read()
            sums[name] = checksum(content)
            files[name] = check_about(json.loads(content)) if name == ABOUT else content
    if not files:
        raise InstallError(f"{path} isn't a backup of ThePiNest.")
    return files, sums


def copy_member(source, target=None):
    """Its checksum. It's read in pieces, and written to the file target if there is one."""
    found = hashlib.sha256()
    while piece := source.read(1024**2):
        found.update(piece)
        if target:
            target.write(piece)
    return found.hexdigest()


def database_version(path):
    """Pi-hole's own number for how its history is built."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return int(db.execute("SELECT value FROM ftl WHERE id = 0").fetchone()[0])


def check_about(about):
    if not isinstance(about["version"], str) or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", about["version"]):
        raise ValueError("it doesn't say which version made it")
    if about["format"] != FORMAT or is_newer(about["version"]):
        raise InstallError(f"This backup was made by a newer ThePiNest, {about['version']}. First run: sudo pinest update")
    datetime.fromisoformat(about["made"])
    for address in about["lists"]:
        check_value("blocklist", address)
    if any(type(about[key]) is not bool for key in ("own_pihole", "blocks", "random_password", "other_app_password")) or not isinstance(about["files"], dict):
        raise ValueError("something in it has the wrong kind")
    return about


def look_into(exported):
    """Pi-hole's settings in its export, which has to be whole."""
    with zipfile.ZipFile(io.BytesIO(exported)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > 4 * MOST[PIHOLE] or archive.testzip() is not None:
            raise ValueError("what Pi-hole exported is damaged")
        return tomllib.loads(archive.read(EXPORTED).decode("utf-8"))


# ── Putting it back ───────────────────────────────────────────────────────

def settings_here(backup, machine, now):
    """The settings from the backup, for this Pi. now: what its settings file says, or None on a new card. Its network and its apps are its own."""
    if now is None:
        card = next(iter(network.cards(machine)), None)
        if card is None:
            raise InstallError("Nothing was changed. This Pi has no connection to your network yet.")
        now = Settings(card.ip, card.name, card.router)
    settings = replace(backup.settings, ip=now.ip, interface=now.interface, router=now.router, apps=now.apps)
    if backup.about["own_pihole"] and settings.blocklists == BLOCKLISTS:
        settings = replace(settings, blocklists=())      # its owner chose the lists, and those come with Pi-hole's export
    return settings


def unfinished(machine):
    """What's known about a restore that was interrupted, or None."""
    text = machine.read(RECORD)
    return json.loads(text) if text else None


def in_use(installer):
    """Is there something here that a restore would replace?"""
    return bool(installer.m.state) and not installer.needs_pihole()


class Restore:
    def __init__(self, installer, backup, source, safety, owner, installer_for):
        """installer: with settings_here(). source: the backup's file. safety: where a backup of how it is now goes."""
        self.i, self.m, self.backup, self.source = installer, installer.m, backup, source
        self.safety, self.owner, self.installer_for = safety, owner, installer_for

    def steps(self):
        first = () if unfinished(self.m) or not in_use(self.i) else ((FIRST, 1),)
        return (*first, *self.i.STEPS, (LAST, 5))

    def run(self):
        record = unfinished(self.m) or self.begin()
        try:
            if parse(self.m.read(SETTINGS) or "") != self.i.settings:
                self.write_settings()
        except SettingsError:
            self.write_settings()
        try:
            self.i.apply()
            self.restore_pihole()
        except (InstallError, CommandError, OSError) as exc:
            raise self.go_back(record, re.sub(r"^Nothing was changed\S*\s*", "", str(exc))) from None
        self.m.path(RECORD).unlink(missing_ok=True)

    def begin(self):
        found = self.i.problems()
        if found:
            raise InstallError("Nothing was changed, because:\n" + "\n".join(f"  - {p}" for p in found))
        used, text = in_use(self.i), self.m.read(SETTINGS)
        if used:
            put_back_unfinished(self.i)
            self.i.say(f"== {FIRST}")
            now = self.installer_for(parse(text))
            now.say = self.i.say
            make(now, self.safety, self.owner, self.backup.history and self.m.path(DATABASE).is_file())      # otherwise the history here stays as it is
        record = {"file": str(self.source), "before": text if used else None}
        self.m.write(RECORD, json.dumps(record, indent=2) + "\n", 0o644)
        return record

    def write_settings(self):
        same = self.backup.settings == self.i.settings      # keeps the comments someone may have added
        self.m.write(SETTINGS, self.backup.text if same else render(self.i.settings), 0o644)

    def go_back(self, record, reason):
        """The error that says how that went."""
        if record["before"] is None:      # a new card: there's nothing to go back to
            return InstallError(f"{reason}\n\nThe backup isn't completely back yet. When that's solved, run the same command again:\n"
                                f"sudo pinest restore {self.source}")
        self.i.say(f"== {GOING_BACK}")
        self.m.write(SETTINGS, record["before"], 0o644)
        before = self.installer_for(parse(record["before"]))
        before.say = self.i.say
        end = "so everything is as it was before."
        try:
            before.apply()
        except (InstallError, CommandError, OSError) as exc:
            end = f"and what was here before doesn't work completely either: {exc}\nTo try that again: sudo pinest apply"
        self.i.restart_needed = self.i.restart_needed or before.restart_needed
        self.m.path(RECORD).unlink(missing_ok=True)
        return InstallError(f"The backup couldn't be put back, {end}\nWhat went wrong: {reason}")

    # ── Pi-hole ───────────────────────────────────────────────────────────

    def restore_pihole(self):
        i, m, update = self.i, self.m, Update(self.i)
        i.say(f"== {LAST}")
        if update.elsewhere():
            raise InstallError("This Pi-hole is in other folders than usual, so there would be no way back.")
        api, lists, waits = i.pihole_file().get("webserver", {}).get("api", {}), i.our_lists(), i.download_waits()
        interrupt = signal.signal(signal.SIGINT, signal.SIG_IGN)      # Ctrl+C doesn't stop it halfway
        try:
            history = self.unpack_history()
            update.save()
            try:
                self.import_pihole(api, history)
                update.check(False)
                if self.backup.about["blocks"] and not i.download_waits() and not i.wait_for(update.blocks):
                    raise InstallError("Pi-hole doesn't block ads with the settings from the backup.")
                self.restore_password()
            except (InstallError, CommandError, OSError):
                put_back(i)
                m.remember(lists=lists, download_waits=waits)
                raise
            finished(m)
        finally:
            m.path(UNPACKED).unlink(missing_ok=True)
            signal.signal(signal.SIGINT, interrupt)

    def unpack_history(self):
        """Next to Pi-hole's own, before Pi-hole stops, because it can take a while. None when there's none in the backup."""
        if not self.backup.history:
            return None
        m, new, here = self.m, self.m.path(UNPACKED), self.m.path(DATABASE)
        new.unlink(missing_ok=True)
        self.i.say("Unpacking the history")
        try:
            with tarfile.open(self.source, mode="r:gz") as archive:
                member = archive.getmember(f"{TOP}/{HISTORY}")
                if shutil.disk_usage(new.parent).free < member.size + SPARE:
                    raise InstallError("There isn't enough free space for the history in the backup.")
                with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
                    if copy_member(archive.extractfile(member), file) != self.backup.about["files"][HISTORY]:
                        raise InstallError("The backup's file changed meanwhile.")
                    file.flush()
                    os.fsync(file.fileno())
            if here.is_file() and database_version(new) > database_version(here):
                raise InstallError("The history is from a newer Pi-hole. First run: sudo pinest update pihole")
        except (EOFError, KeyError, ValueError, TypeError, zlib.error, tarfile.TarError, sqlite3.Error) as exc:
            raise InstallError(f"The history in the backup can't be used: {exc}") from None
        like = os.stat(m.path(PIHOLE_TOML))
        if hasattr(os, "chown"):
            os.chown(new, like.st_uid, like.st_gid)
        os.chmod(new, 0o640)
        return new

    def import_pihole(self, api, history):
        """api: what Pi-hole's file said here about signing in. The import replaces all of its settings, so ours go in again before it starts."""
        i, m, about = self.i, self.m, self.backup.about
        memory = m.state.setdefault("pihole", {})
        theirs = pihole_settings(self.backup.settings)["misc.dnsmasq_lines"]      # they have the old address, and would stay as if someone had added them
        memory["lines"] = list(dict.fromkeys([*memory.get("lines", []), *theirs]))
        m.save()
        m.do("systemctl", "stop", "pihole-FTL", timeout=120)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / PIHOLE
            file.write_bytes(self.backup.pihole)
            m.do("pihole-FTL", "--teleporter", str(file), timeout=300)
        if history:
            for more in ("-wal", "-shm"):      # of the history that goes
                m.path(DATABASE + more).unlink(missing_ok=True)
            os.replace(history, m.path(DATABASE))
        # The export says how many names each list had, but the names aren't in it.
        m.remember(lists=list(dict.fromkeys([*i.our_lists(), *about["lists"]])), download_waits=True)
        i.write_pihole({key: new for key, (_, new) in i.pihole_changes().items()} | self.only_here(api))

    def only_here(self, api):
        """{setting: value} for what has to be different on this Pi."""
        now, old, values = self.i.pihole_file(), self.backup.settings, {}
        # The dashboard signs in with an app password that was made here. Pi-hole has room for one.
        if api.get("app_pwhash") or not self.backup.about["other_app_password"]:
            values[APP_HASH] = api.get("app_pwhash") or ""
            if self.backup.about["other_app_password"]:
                self.i.say("Note: Another program used Pi-hole's app password. The dashboard has it here, so give that program Pi-hole's normal password.")
        if self.backup.about["random_password"]:
            values[PAGE_HASH] = api.get("pwhash") or ""
        if now.get("dns", {}).get("interface") == old.interface != self.i.settings.interface:
            values["dns.interface"] = self.i.settings.interface
        if now.get("dhcp", {}).get("active") and old.ip != self.i.settings.ip:
            values["dhcp.active"] = False      # two of them in one network, or one with the wrong router, and nobody has internet
            self.i.say("Note: Pi-hole gave your devices their addresses (DHCP). That's off now, because this Pi has another address. You can turn it on on Pi-hole's page.")
        return values

    # ── The password ──────────────────────────────────────────────────────

    def restore_password(self):
        m, text, random = self.m, self.backup.password, self.backup.about["random_password"]
        if text is None and not random:      # then only Pi-hole's page has the one from the backup
            now = m.read(ADMIN_FILE)
            text = now and f"{now.splitlines()[0]}\n{SEPARATE}\n"
        if text:
            m.write(ADMIN_FILE, text, 0o640, USER)
            m.do("chown", f"{USER}:{USER}", str(m.path(ADMIN_FILE)))      # so that it can be changed on the page
        if not random:
            m.path(PIHOLE_PASSWORD).unlink(missing_ok=True)      # the one from the installation isn't right any more
