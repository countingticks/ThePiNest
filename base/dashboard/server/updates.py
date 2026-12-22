"""Updates of ThePiNest itself: whether there's a new release, and how far one is that's being installed.

The dashboard never installs anything. It can only start pinest-update.service, which runs "pinest update" as root and always takes the
newest release. That program writes down how it goes in RECORD, so a restart of the dashboard or a closed browser doesn't matter.
"""

import json
import re
import threading
import time
import urllib.request
from pathlib import Path

REPO = "countingticks/ThePiNest"
NEWEST = f"https://api.github.com/repos/{REPO}/releases/latest"
NOTES = f"https://github.com/{REPO}/releases/tag/v"
RECORD = Path("/var/lib/pinest/update.json")
LOCK = Path("/run/pinest.lock")
PROGRAM = Path(__file__).resolve().parents[3] / "pinest/__init__.py"
VERSION = r"\d+\.\d+\.\d+"

ASK_EVERY = 24 * 3600     # seconds between questions to GitHub
ASK_AGAIN = 3600          # after no answer
START_TIME = 5            # seconds the unit gets to show up after it was asked for


def installed_version(program=PROGRAM):
    """Asked once at the start: an update replaces the file while this still runs, and then restarts it."""
    try:
        found = re.search(rf'^VERSION = "({VERSION})"', program.read_text(encoding="utf-8"), re.M)
    except OSError:
        return None
    return found[1] if found else None


def newest_release():
    """The number of the newest release, or None when GitHub doesn't say."""
    try:
        request = urllib.request.Request(NEWEST, headers={"User-Agent": "pinest"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            tag = json.loads(answer.read(1_000_000))["tag_name"]
    except Exception:       # whatever it is, there's just nothing new to say
        return None
    return tag[1:] if isinstance(tag, str) and re.fullmatch(f"v{VERSION}", tag) else None


def read_record(path=RECORD):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("state") and isinstance(data.get("at"), int) else {}
    except (OSError, ValueError):
        return {}


def at_work(path=LOCK):
    """Is a pinest command changing things right now, from here or from a terminal?"""
    import fcntl
    try:
        with open(path, encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def newer(version, than):
    return bool(version and than) and [int(n) for n in version.split(".")] > [int(n) for n in than.split(".")]


class Updates:
    def __init__(self, system, saved=None):
        saved = saved if isinstance(saved, dict) else {}
        self.system = system
        self.newest, self.next_question = saved.get("newest"), saved.get("next", 0)
        if not re.fullmatch(VERSION, str(self.newest)):
            self.newest = None
        self.lock = threading.Lock()
        self.asked = 0             # when an update was started from here, until it shows up
        self.silent_since = 0      # when it was, if it then never showed up

    def to_save(self):
        return {"newest": self.newest, "next": self.next_question}

    def ask(self):
        """About once a day. True when it asked."""
        now = int(time.time())
        if now < self.next_question <= now + ASK_EVERY:      # further away means that the clock was wrong
            return False
        version = self.system.newest_release()
        self.newest = version or self.newest
        self.next_question = now + (ASK_EVERY if version else ASK_AGAIN)
        return True

    def now(self):
        """(state, what the program wrote down). States: idle, running, interrupted, failed and done."""
        record = self.system.update_record()
        with self.lock:
            if self.asked:
                if record.get("at", 0) >= self.asked:
                    self.asked = 0
                elif time.time() - self.asked < START_TIME or self.system.update_starting():
                    return "running", {}
                else:
                    self.asked, self.silent_since = 0, self.asked      # it ended without a word
            if self.silent_since > record.get("at", 0):
                return "failed", {}
        state = record.get("state", "idle")
        if state == "running" and not self.system.pinest_at_work():
            record = self.system.update_record()      # it may have ended just now
            state = "interrupted" if record.get("state") == "running" else record.get("state", "idle")
        return state, record

    def running(self):
        return self.now()[0] == "running"

    def view(self, signed_in):
        """What the page gets. Signed out, that's only whether there's something new and whether it's being installed."""
        installed, (state, record) = self.system.version(), self.now()
        available = self.newest if newer(self.newest, installed) else None
        if state == "failed" and not available and (not record or not newer(record.get("to"), installed)):
            state = "idle"      # it's solved
        if state == "failed" and newer(available, record.get("to")):
            state = "idle"      # there's another one to try
        if state == "done" and (record.get("to") != installed or time.time() - record["at"] > 24 * 3600):
            state = "idle"
        view = {"version": installed, "available": available, "notes": f"{NOTES}{available or installed}",
                "state": state if signed_in or state == "running" else "idle"}
        if signed_in and state != "idle":
            view |= {key: record.get(key) for key in ("from", "to", "step", "percent", "back", "restart")}
            view["error"] = readable(record.get("error"))
        return view

    def start(self):
        """Starts the unit. True, or False when there's nothing to do or it's already going on, or None when it didn't work."""
        now = self.view(True)
        if now["state"] == "running" or not (now["available"] or now["state"] in ("interrupted", "failed")) or self.system.update_starting():
            return False
        with self.lock:
            if self.asked:
                return False
            self.asked, self.silent_since = int(time.time()), 0
        if self.system.start_update():
            return True
        with self.lock:
            self.asked, self.silent_since = 0, self.asked
        return None

    def events(self):
        """For the recent actions."""
        state, record = self.now()
        if state not in ("done", "failed", "interrupted") or not record.get("to"):
            return []
        what = {"done": "Updated ThePiNest to {to}", "interrupted": "The update to ThePiNest {to} was interrupted",
                "failed": "Tried to update ThePiNest to {to}, " + ("{from} is back" if record.get("back") else "it didn’t work")}[state]
        return [{"at": record["at"], "what": what.format(**record)}]


def readable(error):
    """Without the commands for a terminal: the page has a button."""
    return "\n".join(line for line in (error or "").splitlines() if "sudo pinest update" not in line) or None
