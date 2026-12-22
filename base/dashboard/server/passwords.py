#!/usr/bin/env python3
"""Saves the passwords for pinest, which asks for them:

    sudo pinest password admin     the password for the dashboard, and for Pi-hole's page if you want
    sudo pinest password pihole    the app password made in Pi-hole, for the numbers on the dashboard

They come through its input, because everyone on the Pi can see the words of a command. The dashboard notices the change by itself.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import auth

CONFIG_DIR = Path(os.environ.get("DASHBOARD_CONFIG", "/etc/pinest/dashboard"))
GROUP = os.environ.get("DASHBOARD_GROUP", "pinest")   # the dashboard's user, who must be able to read them
FIRST_PIHOLE_PASSWORD = CONFIG_DIR.parent / "pihole-password"   # the random one from the installation
PIHOLE_URL = "http://127.0.0.1:8081"
PIHOLE_HASH = "webserver.api.pwhash"


def save(name, text):
    """Readable by root and the dashboard's own user only. That user may also change the admin password."""
    temp = CONFIG_DIR / f".{name}.new"
    temp.unlink(missing_ok=True)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    shutil.chown(temp, GROUP if name == "password" else "root", GROUP)
    os.chmod(temp, 0o640)
    os.replace(temp, CONFIG_DIR / name)


def save_admin(password, pihole_too):
    """True if Pi-hole's page has it too. Otherwise the dashboard remembers that the two are separate."""
    hashed = auth.hash_password(password)
    save("password", f"{hashed}\n{auth.SEPARATE}")
    if not pihole_too or not set_pihole_page(password):
        return False
    save("password", hashed)
    return True


def set_admin(pihole_too):
    """0 when it's saved everywhere it should be."""
    password = sys.stdin.buffer.read().decode()
    if not auth.MIN_LENGTH <= len(password) <= auth.MAX_LENGTH:
        return 1
    return 0 if save_admin(password, pihole_too) == pihole_too else 1


# ── Pi-hole ───────────────────────────────────────────────────────────────

def pihole(method, path, body=None, sid=None):
    """Pi-hole's answer. OSError when it refuses or doesn't answer."""
    headers = {"Content-Type": "application/json", **({"X-FTL-SID": sid} if sid else {})}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{PIHOLE_URL}/api{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read() or b"{}")


def sign_in(password):
    """Pi-hole needs a moment before it knows a password that was just set."""
    for tries_left in reversed(range(10)):
        try:
            return pihole("POST", "/auth", {"password": password})["session"]["sid"]
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code != 401 or not tries_left:
                raise
            time.sleep(0.5)


def sign_out(sid):
    try:
        pihole("DELETE", "/auth", sid=sid)
    except (OSError, ValueError):
        pass


def pihole_setting(*args):
    return subprocess.run(["pihole-FTL", "--config", *args], capture_output=True, text=True, timeout=30, check=True).stdout.strip()


def set_pihole_page(password):
    """Pi-hole's own command would show the password in the list of running programs. So that one only sets a random
    password, and Pi-hole's API replaces it with the real one. If that fails, the old one comes back."""
    try:
        before = pihole_setting(PIHOLE_HASH)
    except (OSError, subprocess.SubprocessError):
        return False
    done = False
    try:
        passing = secrets.token_urlsafe(24)
        pihole_setting("webserver.api.password", passing)
        sid = sign_in(passing)
        pihole("PATCH", "/config", {"config": {"webserver": {"api": {"password": password}}}}, sid)
        done = pihole_accepts(password) is True
        sign_out(sid)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    finally:
        if done:
            FIRST_PIHOLE_PASSWORD.unlink(missing_ok=True)
        else:
            try:
                pihole_setting(PIHOLE_HASH, before)
            except (OSError, subprocess.SubprocessError):
                print("Pi-hole's page has a random password now. To set one: sudo pihole setpassword")
    return done


def pihole_accepts(password):
    """True or False, or None when Pi-hole can't be asked."""
    try:
        session = pihole("POST", "/auth", {"password": password})["session"]
    except urllib.error.HTTPError as exc:
        return False if exc.code == 401 else None
    except (OSError, ValueError, KeyError):
        return None
    if session.get("valid") and session.get("sid"):
        sign_out(session["sid"])      # only a test, so don't leave the session open
    return bool(session.get("valid"))


def set_app_password():
    """0: saved. 2: Pi-hole refused it. 3: saved, but Pi-hole didn't answer, so it isn't tested."""
    password = sys.stdin.buffer.read().decode()
    accepted = pihole_accepts(password)
    if accepted is False:
        return 2
    save("pihole-password", password)
    return 0 if accepted else 3


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["admin"]:
            sys.exit(set_admin(False))
        case ["admin", "pihole"]:
            sys.exit(set_admin(True))
        case ["app"]:
            sys.exit(set_app_password())
    sys.exit(__doc__)
