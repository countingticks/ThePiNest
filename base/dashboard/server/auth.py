"""The admin password, sessions and the limit on sign-in attempts."""

import hashlib
import hmac
import os
import secrets
import threading
import time
from pathlib import Path

IDLE_LIMIT = 30 * 60       # seconds without activity before a session ends
MAX_ATTEMPTS = 5           # wrong passwords from one device...
MAX_ATTEMPTS_ALL = 30      # ...or from all devices together...
LOCK_FOR = 5 * 60          # ...within this many seconds lock sign-in for as long
MIN_LENGTH = 10
MAX_LENGTH = 200

N, R, P = 2 ** 15, 8, 1    # scrypt cost: about 32 MB and a tenth of a second on the Pi


def hash_password(password):
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=128 * 1024 * 1024)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(got, bytes.fromhex(digest))
    except (ValueError, UnicodeError):
        return False


class Auth:
    def __init__(self, password_file, saved=None, clock=time.time):
        self.password_file = Path(password_file)
        self.clock = clock
        self.lock = threading.Lock()
        self.check_lock = threading.Lock()   # one scrypt at a time, so attempts can't use up the memory
        self.failures = {}                   # address -> times of wrong passwords
        self.sessions = {}                   # sha256 of the token -> last activity
        self.fingerprint = self._fingerprint()
        saved = saved or {}
        if saved.get("password") == self.fingerprint:
            self.sessions = {k: float(v) for k, v in saved.get("sessions", {}).items()}

    def _stored(self):
        try:
            return self.password_file.read_text().strip()
        except OSError:
            return ""

    def _fingerprint(self):
        """Changes with the password, so a new password ends every session."""
        return hashlib.sha256(self._stored().encode()).hexdigest()

    def _end_sessions_if_password_changed(self):
        current = self._fingerprint()
        if current != self.fingerprint:
            self.sessions.clear()
            self.fingerprint = current

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def _locked_for(self, address):
        """Seconds until this address may try again, 0 if it may try now."""
        now = self.clock()
        for key in list(self.failures):
            self.failures[key] = [t for t in self.failures[key] if now - t < LOCK_FOR]
            if not self.failures[key]:
                del self.failures[key]
        mine = self.failures.get(address, [])
        everyone = sorted(t for times in self.failures.values() for t in times)
        wait = 0
        if len(mine) >= MAX_ATTEMPTS:
            wait = mine[-1] + LOCK_FOR - now
        if len(everyone) >= MAX_ATTEMPTS_ALL:
            wait = max(wait, everyone[-MAX_ATTEMPTS_ALL] + LOCK_FOR - now)
        return max(0, int(wait + 0.999))

    def _try_password(self, address, password):
        """("ok", None), ("wrong", None), ("locked", seconds) or ("setup", None). Call it with check_lock held."""
        stored = self._stored()
        if not stored:
            return "setup", None
        wait = self._locked_for(address)
        if wait:
            return "locked", wait
        if len(password) > MAX_LENGTH or not verify_password(password, stored):
            self.failures.setdefault(address, []).append(self.clock())
            wait = self._locked_for(address)
            return ("locked", wait) if wait else ("wrong", None)
        self.failures.pop(address, None)
        return "ok", None

    def sign_in(self, address, password):
        """Like _try_password, with a token when it's "ok"."""
        with self.check_lock:
            result, value = self._try_password(address, password)
        if result != "ok":
            return result, value
        token = secrets.token_urlsafe(32)
        with self.lock:
            self._end_sessions_if_password_changed()
            self.sessions[self._key(token)] = self.clock()
        return "ok", token

    def change_password(self, address, token, current, new):
        """Like _try_password, or ("failed", None) if it can't be saved. Only this session stays signed in."""
        with self.check_lock:
            result, value = self._try_password(address, current)
            if result != "ok":
                return result, value
            hashed = hash_password(new)
            with self.lock:
                try:
                    self._store(hashed)
                except OSError as exc:
                    print("saving the password failed:", repr(exc), flush=True)
                    return "failed", None
                self.fingerprint = self._fingerprint()
                self.sessions = {self._key(token): self.clock()}
        return "ok", None

    def _store(self, hashed):
        """Written over the old one: the folder belongs to root, so no new file can be made in it."""
        with open(self.password_file, "r+b") as f:
            f.write(hashed.encode() + b"\n")
            f.truncate()
            f.flush()
            os.fsync(f.fileno())

    def check(self, token, active):
        """Is this session signed in? `active` says whether a person did something, which keeps it alive."""
        if not token:
            return False
        key, now = self._key(token), self.clock()
        with self.lock:
            self._end_sessions_if_password_changed()
            for old in [k for k, last in self.sessions.items() if now - last > IDLE_LIMIT]:
                del self.sessions[old]
            if key not in self.sessions:
                return False
            if active:
                self.sessions[key] = now
            return True

    def sign_out(self, token):
        with self.lock:
            self.sessions.pop(self._key(token or ""), None)

    def to_save(self):
        """Only hashes of tokens are saved, so the file is no use for signing in."""
        with self.lock:
            return {"password": self.fingerprint, "sessions": dict(self.sessions)}
