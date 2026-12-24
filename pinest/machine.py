"""The system pinest works on: files, commands and services, and a memory of how things were before.

Everything goes through here, so tests can use a folder and made-up commands instead of a real Pi.
"""

import hashlib
import json
import os
import shutil
import subprocess
from contextlib import suppress
from pathlib import Path

ADDED = "/var/lib/pinest/added.json"
STATE = "/var/lib/pinest/state.json"
BEFORE = "/var/lib/pinest/before"
UPDATE = "/var/lib/pinest/update.json"                # how the last update went, for the dashboard
APP_WORK = "/var/lib/pinest/app-work.json"            # the same for what the apps page asked for
RESTORE = "/var/lib/pinest/restore.json"              # there until a backup is completely back
SECRET = ("setpassword", "webserver.api.app_pwhash", "webserver.api.pwhash")      # what comes after these is never shown or logged


class CommandError(Exception):
    pass


class InstallError(Exception):
    """In words for the person at the terminal."""


def failure(args, out):
    if any(word in args for word in SECRET):
        first = min(args.index(word) for word in SECRET if word in args) + 1
        args, out = (*args[:first], "..."), ""
    return f"This didn't work: {' '.join(args)}\n" + "\n".join(out.strip().splitlines()[-15:])


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Machine:
    def __init__(self, root="/"):
        self.root = Path(root)
        self._state = None
        self.log = None      # gets every command and what it answered

    # ── Commands ──────────────────────────────────────────────────────────

    def run(self, *args, timeout=60, env=None, answers=""):
        """(worked, output). answers: what to type when it asks something."""
        secret = any(word in args for word in SECRET)
        if self.log:
            self.log("$ " + ("(a command with a password in it)" if secret else " ".join(args)))
        ok, out = self._run(args, timeout, env, answers)
        if self.log:
            if out.strip() and not secret:
                self.log("\n".join(f"    {line}" for line in out.strip().splitlines()[-100:]))
            if not ok:
                self.log("    (didn't work)")
        return ok, out

    @staticmethod
    def _run(args, timeout, env, answers):
        try:
            done = subprocess.run(args, input=answers, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, errors="replace", timeout=timeout, env={**os.environ, **(env or {})})
            return done.returncode == 0, done.stdout
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)

    def do(self, *args, **options):
        """Runs a command that has to work."""
        ok, out = self.run(*args, **options)
        if not ok:
            raise CommandError(failure(args, out))
        return out

    def has(self, command):
        return shutil.which(command, path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin") is not None

    def is_root(self):
        return os.geteuid() == 0

    # ── Files ─────────────────────────────────────────────────────────────

    def path(self, path):
        return self.root / str(path).lstrip("/")

    def read(self, path):
        """The text, or None when it isn't there. PermissionError when only root may read it."""
        try:
            return self.path(path).read_bytes().decode("utf-8", "surrogateescape")
        except (FileNotFoundError, NotADirectoryError):
            return None

    def write(self, path, text, mode=None, group=None):
        """Replaces the whole file at once. Without a mode, an existing file keeps its own. group: who else may read it, if it exists."""
        target = self.path(path)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        temp = target.with_name(f".{target.name}.pinest-new")
        temp.unlink(missing_ok=True)
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(text.encode("utf-8", "surrogateescape"))
            f.flush()
            os.fsync(f.fileno())
        if mode is None and target.exists():
            old = target.stat()
            mode = old.st_mode & 0o7777
            if hasattr(os, "chown"):
                os.chown(temp, old.st_uid, old.st_gid)
        if group and hasattr(os, "chown"):
            with suppress(LookupError):
                shutil.chown(temp, group=group)
        os.chmod(temp, 0o644 if mode is None else mode)
        os.replace(temp, target)

    # ── What it was before ────────────────────────────────────────────────

    @property
    def state(self):
        if self._state is None:
            text = self.read(STATE)
            self._state = json.loads(text) if text else {}
        return self._state

    def reread(self):
        """After another process changed it."""
        self._state = None

    def save(self):
        self.write(STATE, json.dumps(self.state, indent=2) + "\n", 0o600)

    def added(self):
        """What pinest installed. Unlike the state it's still there after undo, for uninstall."""
        text = self.read(ADDED)
        if text:
            return {"packages": [], "pihole": False, **json.loads(text)}
        # Installed by a version that didn't write it down separately.
        return {"packages": self.state.get("packages", []), "pihole": bool(self.state.get("pihole", {}).get("installed"))}

    def remember(self, **more):
        self.write(ADDED, json.dumps({**self.added(), **more}, indent=2) + "\n", 0o600)

    def forget(self):
        self.path(STATE).unlink(missing_ok=True)
        self.path(UPDATE).unlink(missing_ok=True)
        self.path(APP_WORK).unlink(missing_ok=True)
        self.path(RESTORE).unlink(missing_ok=True)
        shutil.rmtree(self.path(BEFORE), ignore_errors=True)
        self._state = None

    def manage(self, path, text, mode=0o644):
        """Writes a file and remembers what was there the first time. True when something changed."""
        files = self.state.setdefault("files", {})
        now = self.read(path)
        if path not in files:
            kept = None
            if now is not None:
                kept = f"{BEFORE}/{digest(path.encode())[:12]}-{Path(path).name}"
                self.write(kept, now, 0o600)
            files[path] = {"before": kept, "mode": self.path(path).stat().st_mode & 0o7777 if kept else None}
        files[path]["wrote"] = digest(text.encode("utf-8", "surrogateescape"))
        self.save()      # before the change, so an interruption can still be undone
        if now == text:
            return False
        self.write(path, text, mode)
        return True

    def note(self, path):
        """Another program changed a file we manage, on our request. That's how we left it."""
        now = self.read(path)
        self.state["files"][path]["wrote"] = None if now is None else digest(now.encode("utf-8", "surrogateescape"))
        self.save()

    def untouched(self, path):
        """Is it still what we wrote?"""
        now = self.read(path)
        return now is not None and digest(now.encode("utf-8", "surrogateescape")) == self.state["files"][path]["wrote"]

    def restore(self, path):
        """Puts a file back how it was. Someone else's later changes are kept next to it."""
        entry = self.state["files"][path]
        if self.read(path) is not None and not self.untouched(path):
            self.write(f"{path}.changed-after-pinest", self.read(path), 0o600)
        if entry["before"] is None:
            self.path(path).unlink(missing_ok=True)
        else:
            self.write(path, self.read(entry["before"]), entry["mode"])
        del self.state["files"][path]
        self.save()
