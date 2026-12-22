"""pinest update: installs the newest release from GitHub. Only when asked, never by itself.

Nothing changes until the download is complete, has the right checksum and can start. The new version then applies the settings itself,
because this program is still the old one. If that doesn't work, the version before comes back and applies them again.

It can stop at any moment, and the same command goes on. "updating" in added.json says what was going on, and /opt/pinest.old is always
the last version that worked. It's there until the new one works too.
"""

import hashlib
import http.client
import io
import json
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

from . import VERSION
from .generate import UPDATE_UNIT, USER
from .install import SYSTEMD, Installer, InstallError
from .machine import UPDATE, CommandError
from .settings import SettingsError

REPO = "countingticks/ThePiNest"
NEWEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
ARCHIVE = "thepinest.tar.gz"
COMMAND = "/usr/local/bin/pinest"
APP = "/opt/pinest"
OLD = "/opt/pinest.old"      # the last version that worked
NEW = "/opt/pinest.new"      # one that's being copied, or that can go
GOING_BACK = "Going back to"
WORKS_AGAIN = "It works again"
SILENT = {"error": "It ended unexpectedly."}
NO_ANSWER = (OSError, http.client.HTTPException)
AGAIN = "Try again later: sudo pinest update"


def fetch(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pinest"}), timeout=timeout) as answer:
        return answer.read()


def newest(timeout=30):
    """The number of the newest release, or None when GitHub doesn't say."""
    try:
        tag = json.loads(fetch(NEWEST, timeout))["tag_name"]
    except (*NO_ANSWER, ValueError, KeyError, TypeError):
        return None
    return tag.removeprefix("v") if isinstance(tag, str) and re.fullmatch(r"v\d+\.\d+\.\d+", tag) else None


def is_newer(version, than=None):
    return [int(n) for n in version.split(".")] > [int(n) for n in (than or VERSION).split(".")]


def version_in(machine, folder):
    """The version in a folder, or None."""
    found = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', machine.read(f"{folder}/pinest/__init__.py") or "", re.M)
    return found[1] if found else None


class Record:
    """How far an update is and how it ended, in a file for the dashboard. A restart or a closed browser doesn't change it.
    The dashboards of the version before and after this one read it too, so what a field means never changes."""

    def __init__(self, machine, wanted, steps, before, after):
        self.m, self.wanted, self.steps = machine, wanted, steps
        self.now = {"state": "running", "from": before, "to": after, "step": None, "percent": 0, "back": False, "restart": False, "error": None}

    def write(self, **more):
        self.now |= more
        if self.wanted:
            self.m.write(UPDATE, json.dumps({**self.now, "at": int(time.time())}, indent=2) + "\n", 0o640, group=USER)

    def heard(self, text):
        """What the installer says: "== Title" begins a step."""
        title = text.removeprefix("== ")
        names = [name for name, _ in self.steps]
        if title == text or title not in names:
            return
        weights = [weight for _, weight in self.steps]
        self.write(step=title, percent=round(100 * sum(weights[:names.index(title)]) / sum(weights)))


class Updater:
    def __init__(self, installer, version, options=()):
        """options: what the new version gets too, such as --any-machine."""
        self.i, self.m, self.version, self.options = installer, installer.m, version, options
        self.applies = bool(self.m.state)      # after undo, or before the setup, there's nothing to apply
        # What an earlier update that isn't finished was doing: {"from", "to"}, and "back" with the reason once it's going back.
        self.trying = self.m.added().get("updating") if self.applies else None
        if self.trying is True:      # 0.1.0 began it, and wrote down nothing else
            self.trying = {"from": version_in(self.m, OLD) or version_in(self.m, NEW), "to": VERSION}
        to = version if is_newer(version) else (self.trying or {}).get("to", version)
        self.record = Record(self.m, self.applies and installer.settings.dashboard, self.steps(), VERSION, to)

    def unfinished(self):
        """An earlier update got the new version in, but not all of its changes."""
        return bool(self.trying)

    def goes_back(self):
        """An earlier update didn't work, and going back was interrupted."""
        return bool(self.trying and self.trying.get("back"))

    def steps(self):
        if self.goes_back():
            return ((f"{GOING_BACK} {self.trying['from']}", 1),)
        return ((("Download", 2), ("New version", 1)) if is_newer(self.version) else ()) + (Installer.STEPS if self.applies else ())

    def run(self):
        say, record = self.i.say, self.record

        def tell(text):
            record.heard(text)
            say(text)
        self.i.say = tell
        record.write()
        try:
            self.work()
        except KeyboardInterrupt:
            record.write(state="interrupted")
            raise
        except InstallError as exc:
            record.write(state="failed", error=str(exc), restart=self.i.restart_needed)
            raise
        except Exception as exc:
            record.write(state="failed", error=f"Something unexpected went wrong: {type(exc).__name__}")
            raise
        record.write(state="done", percent=100, restart=self.i.restart_needed)

    def work(self):
        self.tidy()
        if self.goes_back():
            raise self.go_back(self.trying["back"])
        if self.applies:
            found = self.i.problems()
            if found:
                raise InstallError("Nothing was changed, because:\n" + "\n".join(f"  - {p}" for p in found))
        if is_newer(self.version):
            self.i.say("== Download")
            with tempfile.TemporaryDirectory(prefix="pinest-") as folder:
                release = self.download(Path(folder))
                self.i.say("== New version")
                self.replace(release)
        if self.applies:
            self.own_command()
            try:
                self.apply()
            except InstallError as exc:
                raise self.go_back(str(exc)) from None
        self.finished()

    # ── The versions in /opt ──────────────────────────────────────────────

    def there(self, folder):
        return self.m.path(folder).exists()

    def remove(self, folder):
        shutil.rmtree(self.m.path(folder), ignore_errors=True)

    def move(self, here, there):
        self.m.path(here).rename(self.m.path(there))

    def tidy(self):
        """Brings back the rule about OLD, after something stopped at a bad moment."""
        if not self.trying:
            self.remove(OLD)
        elif self.trying["to"] == VERSION and not self.there(OLD) and version_in(self.m, NEW) not in (None, VERSION):
            self.move(NEW, OLD)      # it stopped between changing places and giving it its name

    def own_command(self):
        """The command that belongs to the version in APP."""
        command = self.m.read(f"{APP}/command")
        if command and command != self.m.read(COMMAND):
            self.m.write(COMMAND, command, 0o755)

    def write_down(self, trying):
        """Before each change, so the same command can go on from there."""
        self.trying = trying
        if self.applies:
            self.m.remember(updating=trying)

    def finished(self):
        """What's in APP works, so the other one can go."""
        self.remove(NEW)
        if self.there(OLD):
            self.move(OLD, NEW)
        self.write_down(False)
        self.remove(NEW)

    def download(self, folder):
        """The unpacked release. It hasn't touched the installed one."""
        try:
            data = fetch(f"{DOWNLOAD}/v{self.version}/{ARCHIVE}")
            expected = fetch(f"{DOWNLOAD}/v{self.version}/{ARCHIVE}.sha256").decode("ascii", "replace").split()
        except NO_ANSWER as exc:
            raise InstallError(f"Nothing was changed, because the download didn't work: {exc}\n{AGAIN}") from None
        if expected[:1] != [hashlib.sha256(data).hexdigest()]:
            raise InstallError(f"Nothing was changed, because the download is damaged: its checksum is wrong.\n{AGAIN}")
        try:
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(folder, filter="data")
        except (tarfile.TarError, OSError, EOFError) as exc:
            raise InstallError(f"Nothing was changed, because the download can't be unpacked: {exc}\n{AGAIN}") from None
        release = folder / "thepinest"
        ok, out = self.m.run(sys.executable, "-m", "pinest", "--version",
                             env={"PYTHONPATH": str(release), "PYTHONSAFEPATH": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        if not ok or out.strip() != f"pinest {self.version}":
            raise InstallError(f"Nothing was changed, because the new version doesn't start here.\n{AGAIN}")
        return release

    def replace(self, release):
        earlier = self.trying
        worked = version_in(self.m, OLD) if earlier else None      # the one that's running now never got to work
        self.write_down({"from": worked or VERSION, "to": self.version,
                         "packages": (earlier or {}).get("packages", self.m.added().get("new", [])),
                         "units": (earlier or {}).get("units", self.units())})
        ok, out = self.m.run("bash", str(release / "install.sh"), "--update", timeout=300)
        if ok:
            return
        reason = f"The new version couldn't be put in place:\n{out.strip()[-1500:]}"
        if version_in(self.m, APP) == self.version:
            if not self.there(OLD):
                self.move(NEW, OLD)
            raise self.go_back(reason)
        self.write_down(earlier or False)
        raise InstallError(f"Nothing was changed. {reason}\n{AGAIN}")

    def apply(self):
        """In the version that's in APP now. What it says comes back as lines of JSON."""
        end, stops = SILENT, []
        # Ctrl+C reaches both. The other version decides what to do with it, and this one waits for that.
        before = signal.signal(signal.SIGINT, lambda *_: stops.append(True))
        try:
            with subprocess.Popen([COMMAND, "update", "--finish", *self.options], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  encoding="utf-8", errors="replace") as program:
                for line in program.stdout:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if "say" in event:
                        self.i.say(event["say"])
                    else:
                        end = event["end"]
                        self.i.restart_needed = self.i.restart_needed or event["restart"]
        except OSError as exc:
            end = {"error": str(exc)}
        finally:
            signal.signal(signal.SIGINT, before)
        self.m.reread()
        if end.get("stopped") or (stops and end is SILENT):      # the second when it was too early for the other one to say so
            raise KeyboardInterrupt
        if "error" in end:
            raise InstallError(end["error"])

    # ── Going back ────────────────────────────────────────────────────────

    def units(self):
        """The units pinest wrote. The one that may be running this update isn't one to turn off."""
        return sorted(name for path in self.m.state.get("files", {}) if path.startswith(f"{SYSTEMD}/") and "/" not in
                      (name := path.removeprefix(f"{SYSTEMD}/")) and name != UPDATE_UNIT)

    def go_back(self, reason):
        """Puts the version before back, which then applies the settings its own way. Gives the error that says how that went.

        That covers the program, the command, and every file, unit and Pi-hole setting that pinest writes. Packages that the new
        version installed stay, and so does what the dashboard saved meanwhile."""
        old, new = self.trying["from"], self.trying["to"]
        in_place = version_in(self.m, APP)
        if old is None or (in_place != old and version_in(self.m, OLD) != old):
            return InstallError(f"The new version is in, but it isn't finished yet. {reason}\nWhen that's solved, go on with: sudo pinest update")
        self.write_down({**self.trying, "back": reason})
        say = self.i.say
        say(f"== {GOING_BACK} {old}")
        self.record.write(step=f"{GOING_BACK} {old}", back=True, percent=None, **{"from": old, "to": new})
        # Its steps have the same names as the ones that didn't work, so they only count as details here.
        self.i.say = lambda text: say(text.removeprefix("== "))
        try:
            if "units" in self.trying:
                for unit in set(self.units()) - set(self.trying["units"]):
                    self.m.run("systemctl", "disable", "--now", unit)
            if in_place != old:
                self.change_places()
            self.own_command()
            if self.applies:
                self.apply()
        except (InstallError, CommandError, OSError) as exc:
            self.record.now["back"] = False
            return InstallError(f"{new} didn't work here, and {old} is back, but it isn't finished yet: {exc}\n"
                                f"What went wrong with {new}: {plain(reason)}\nWhen that's solved, go on with: sudo pinest update")
        finally:
            self.i.say = say
        more = set(self.m.added().get("new", [])) - set(self.trying.get("packages", self.m.added().get("new", [])))
        self.finished()
        say(WORKS_AGAIN)
        return InstallError(f"{new} didn't work here, so {old} is back and works as before.\nWhat went wrong: {plain(reason)}\n"
                            + (f"These packages came with {new} and stay: {', '.join(sorted(more))}\n" if more else "") + AGAIN)

    def change_places(self):
        # First its name, so OLD is never the version that didn't work.
        self.remove(NEW)
        self.move(OLD, NEW)
        self.m.run("sync", "-f", str(self.m.path(NEW)))
        # In one step where the disk can do that, as in install.sh.
        if not self.m.run("mv", "--exchange", "-T", str(self.m.path(NEW)), str(self.m.path(APP)))[0]:
            failed = f"{APP}.before"
            self.remove(failed)
            self.move(APP, failed)
            self.move(NEW, APP)
            self.move(failed, NEW)


def plain(reason):
    """Without words that aren't true any more."""
    return re.sub(r"^Nothing was changed, because:\s*", "", reason)


def began_with_010(installer):
    """0.1.0 can't go back by itself, so this version does it. Later ones do it themselves, and write down more than True."""
    return installer.m.added().get("updating") is True


def finish(load_installer):
    """The other side of Updater.apply(), called by the version before this one. So the format of these lines never changes.
    What it prints goes to that version, and errors go to the log."""
    def tell(**event):
        try:
            print(json.dumps(event), flush=True)
        except BrokenPipeError:
            pass      # nobody is listening any more, and it still has to finish

    def log(text):
        print("".join(f"{time.strftime('%H:%M:%S')}  {line}\n" for line in text.splitlines()), end="", file=sys.stderr, flush=True)

    end, restart = {}, False
    try:
        installer = load_installer()
        installer.say, installer.m.log = lambda text: tell(say=text), log
        try:
            installer.apply()
            if began_with_010(installer):
                Updater(installer, VERSION).finished()
        except Exception as exc:
            if not began_with_010(installer):
                raise
            if not isinstance(exc, InstallError):
                log(traceback.format_exc())
            updater = Updater(installer, VERSION, ["--any-machine"] if installer.any_machine else [])
            updater.record.wanted = False      # the dashboard of 0.1.0 doesn't read it
            raise InstallError(f"It was taken out again: {updater.go_back(str(exc))}") from None
        finally:
            restart = installer.restart_needed
    except KeyboardInterrupt:
        end = {"stopped": True}
    except (InstallError, SettingsError) as exc:
        end = {"error": str(exc)}
    except Exception as exc:
        log(traceback.format_exc())
        end = {"error": f"Something unexpected went wrong: {type(exc).__name__}: {exc}"}
    tell(end=end, restart=restart)
    return 1 if end else 0
