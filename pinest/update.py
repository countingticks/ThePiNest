"""pinest update: installs the newest release from GitHub. Only when asked, never by itself.

Nothing changes until the download is complete, has the right checksum and can start. The new version then applies the settings itself,
because this program is still the old one.
"""

import hashlib
import http.client
import io
import json
import re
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
from .install import Installer, InstallError
from .settings import SettingsError

REPO = "countingticks/ThePiNest"
NEWEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
ARCHIVE = "thepinest.tar.gz"
COMMAND = "/usr/local/bin/pinest"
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


def is_newer(version, than=VERSION):
    return [int(n) for n in version.split(".")] > [int(n) for n in than.split(".")]


class Updater:
    def __init__(self, installer, version, options=()):
        """options: what the new version gets too, such as --any-machine."""
        self.i, self.m, self.version, self.options = installer, installer.m, version, options
        self.applies = bool(self.m.state)      # after undo, or before the setup, there's nothing to apply

    def unfinished(self):
        """An earlier update got the new version in, but not all of its changes."""
        return self.applies and bool(self.m.added().get("updating"))

    def steps(self):
        return ((("Download", 2), ("New version", 1)) if is_newer(self.version) else ()) + (Installer.STEPS if self.applies else ())

    def run(self):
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
            self.apply()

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
        if self.applies:
            self.m.remember(updating=True)      # before the change, so the same command can finish it
        ok, out = self.m.run("bash", str(release / "install.sh"), "--update", timeout=300)
        if not ok:
            raise InstallError(f"The new version couldn't be put in place:\n{out.strip()[-1500:]}\nTo try again: sudo pinest update")

    def apply(self):
        """In the new version. What it says comes back as lines of JSON."""
        end = {"error": "It ended unexpectedly."}
        # Ctrl+C reaches both. The new version decides what to do with it, and this one waits for that.
        before = signal.signal(signal.SIGINT, lambda *_: None)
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
                        end, self.i.restart_needed = event["end"], event["restart"]
        except OSError as exc:
            end = {"error": str(exc)}
        finally:
            signal.signal(signal.SIGINT, before)
        self.m.reread()
        if end.get("stopped"):
            raise KeyboardInterrupt
        if "error" in end:
            raise InstallError(f"The new version is in, but it isn't finished yet. {end['error']}\nWhen that's solved, go on with: sudo pinest update")
        self.m.remember(updating=False)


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
