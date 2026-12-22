"""Pi-hole numbers and pausing, through Pi-hole's own API with an app password."""

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

STATS_EVERY = 60          # seconds; Pi-hole saves queries to its database once a minute
RETRY_LOGIN_AFTER = 300   # seconds to wait after Pi-hole refuses the app password...
RETRY_LOGIN_SOON = 10     # ...and after the first time: it also refuses for a moment while its settings change


class PiholeError(Exception):
    pass


def midnight():
    now = time.localtime()
    return int(time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1)))


class Pihole:
    def __init__(self, base, password_file):
        self.base = base
        self.password_file = Path(password_file)
        self.call_lock = threading.Lock()
        self.sid = None
        self.refused = None       # (password, when, how many times in a row) of the last refused sign-in
        self.stats = None
        self.stats_at = 0.0
        self.view = {"state": "loading"}

    # ── Talking to Pi-hole ────────────────────────────────────────────────

    def _http(self, method, path, body=None, sid=None):
        headers = {"Content-Type": "application/json", "User-Agent": "dashboard"}
        if sid:
            headers["X-FTL-SID"] = sid
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as res:
            return json.loads(res.read() or b"{}")

    def _password(self):
        try:
            return self.password_file.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def _sign_in(self):
        password = self._password()
        if not password:
            raise PiholeError("setup")
        _, when, times = self.refused if self.refused and self.refused[0] == password else (None, 0, 0)
        if times and time.monotonic() - when < (RETRY_LOGIN_SOON if times == 1 else RETRY_LOGIN_AFTER):
            raise PiholeError("loading" if times == 1 else "refused")
        try:
            session = self._http("POST", "/api/auth", {"password": password}).get("session", {})
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code != 401:
                raise PiholeError("unavailable") from None
            session = {}
        if not session.get("valid"):
            self.refused = (password, time.monotonic(), times + 1)
            raise PiholeError("refused" if times else "loading")
        self.refused = None
        self.sid = session.get("sid")

    def call(self, method, path, body=None):
        with self.call_lock:
            try:
                if not self.sid:
                    self._sign_in()
                try:
                    return self._http(method, path, body, self.sid)
                except urllib.error.HTTPError as exc:
                    exc.close()
                    if exc.code != 401:
                        raise PiholeError("unavailable") from None
                self.sid = None   # the session ended, for example because Pi-hole restarted
                self._sign_in()
                return self._http(method, path, body, self.sid)
            except urllib.error.HTTPError as exc:
                exc.close()
                raise PiholeError("unavailable") from None
            except (OSError, ValueError):
                raise PiholeError("unavailable") from None

    def _page_session(self, password):
        """A session with the password of Pi-hole's page, or None if it has another one. The words matter: without a password
        Pi-hole calls everything valid, and it also takes the app password. PiholeError when it can't tell, such as with
        two-step sign-in."""
        try:
            session = self._http("POST", "/api/auth", {"password": password})["session"]
            sid = session["sid"]
            if session["message"] == "password correct" and sid:
                return sid
            if sid:
                self._end(sid)
            return None
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 401:
                return None
            raise PiholeError("unavailable") from None
        except (OSError, ValueError, KeyError, TypeError):
            raise PiholeError("unavailable") from None

    def _end(self, sid):
        try:
            self._http("DELETE", "/api/auth", sid=sid)
        except (OSError, ValueError):
            pass

    def accepts(self, password):
        """Is this the password of Pi-hole's page?"""
        try:
            sid = self._page_session(password)
        except PiholeError:
            return False
        if sid:
            self._end(sid)
        return bool(sid)

    def change_password(self, current, new):
        """Changes the password of Pi-hole's page: "changed", "different" if it had another one or none, or "failed"."""
        try:
            sid = self._page_session(current)
        except PiholeError:
            return "failed"
        if not sid:
            return "different"
        try:
            self._http("PATCH", "/api/config", {"config": {"webserver": {"api": {"password": new}}}}, sid)
            result = "changed"
        except (OSError, ValueError):
            result = "failed"
        self._end(sid)
        return result

    # ── What the page shows ───────────────────────────────────────────────

    def _fetch_stats(self):
        span = {"from": midnight(), "until": int(time.time())}

        def get(what, **extra):
            return self.call("GET", f"/api/stats/database/{what}?" + urllib.parse.urlencode({**span, **extra}))

        summary = get("summary")
        blocked = get("top_domains", blocked="true", count=5)["domains"]
        # Pi-hole counts a device's blocked and allowed requests separately, so add them up.
        devices = {}
        for flag in ("true", "false"):
            for client in get("top_clients", blocked=flag, count=100)["clients"]:
                entry = devices.setdefault(client["ip"], {"name": client.get("name") or client["ip"], "count": 0})
                entry["count"] += client["count"]
        return {
            "total": summary["sum_queries"],
            "blocked": summary["sum_blocked"],
            "percent": round(summary["percent_blocked"], 1),
            "domains": [{"name": d["domain"], "count": d["count"]} for d in blocked],
            "devices": sorted(devices.values(), key=lambda d: -d["count"])[:5],
        }

    def refresh(self):
        """Called every few seconds. The blocking state is always fresh, the numbers once a minute."""
        try:
            blocking = self.call("GET", "/api/dns/blocking")
            if self.stats is None or time.monotonic() - self.stats_at >= STATS_EVERY:
                self.stats = self._fetch_stats()
                self.stats_at = time.monotonic()
            self._set_view(blocking)
        except PiholeError as exc:
            self.stats = None
            self.view = {"state": str(exc)}
        except (KeyError, TypeError) as exc:
            print("unexpected answer from Pi-hole:", repr(exc), flush=True)
            self.stats = None
            self.view = {"state": "unavailable"}

    def _set_view(self, blocking):
        paused = blocking.get("blocking") == "disabled"
        timer = blocking.get("timer")
        self.view = {
            "state": "ok",
            **(self.stats or {}),
            "paused": paused,
            "pausedUntil": time.time() + timer if paused and timer else None,
        }

    def set_blocking(self, on, seconds=None):
        body = {"blocking": on}
        if seconds:
            body["timer"] = seconds
        self._set_view(self.call("POST", "/api/dns/blocking", body))
