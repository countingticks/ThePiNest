#!/usr/bin/env python3
"""Sets the dashboard's two passwords. Run on the Pi:

    sudo pinest password admin     the password for signing in to the dashboard
    sudo pinest password pihole    the app password made in Pi-hole

Nothing is shown while typing. The dashboard notices the change by itself.
"""

import getpass
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

import auth

CONFIG_DIR = Path(os.environ.get("DASHBOARD_CONFIG", "/etc/pinest/dashboard"))
GROUP = os.environ.get("DASHBOARD_GROUP", "pinest")   # the dashboard's user, who must be able to read them
PIHOLE_URL = "http://127.0.0.1:8081"


def save(name, text):
    """Readable by root and the dashboard's own user only."""
    temp = CONFIG_DIR / f".{name}.new"
    temp.unlink(missing_ok=True)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    shutil.chown(temp, "root", GROUP)
    os.chmod(temp, 0o640)
    os.replace(temp, CONFIG_DIR / name)


def set_admin():
    print("Choose the dashboard's admin password.")
    print("It crosses the home network unencrypted, so don't use it anywhere else.")
    while True:
        password = getpass.getpass("New password: ")
        if not auth.MIN_LENGTH <= len(password) <= auth.MAX_LENGTH:
            print(f"Use at least {auth.MIN_LENGTH} characters.")
        elif getpass.getpass("Again: ") != password:
            print("They don't match. Try again.")
        else:
            break
    save("password", auth.hash_password(password))
    print("Admin password saved. Anyone signed in is signed out.")


def pihole_accepts(password):
    """True or False, or None when Pi-hole can't be asked."""
    req = urllib.request.Request(f"{PIHOLE_URL}/api/auth", data=json.dumps({"password": password}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            session = json.load(res)["session"]
    except urllib.error.HTTPError as exc:
        return False if exc.code == 401 else None
    except (OSError, ValueError, KeyError):
        return None
    if session.get("valid") and session.get("sid"):
        # Only a test, so don't leave the session open.
        end = urllib.request.Request(f"{PIHOLE_URL}/api/auth", method="DELETE", headers={"X-FTL-SID": session["sid"]})
        try:
            urllib.request.urlopen(end, timeout=10).close()
        except OSError:
            pass
    return bool(session.get("valid"))


def set_pihole():
    print("Paste the app password made in Pi-hole (the README says where). Press Enter to skip.")
    while True:
        password = getpass.getpass("Pi-hole app password: ").strip()
        if not password:
            print("Skipped. The dashboard works, but without Pi-hole's numbers and pausing.")
            return
        accepted = pihole_accepts(password)
        if accepted is False:
            print("Pi-hole refused it. Try again, or press Enter to skip.")
            continue
        save("pihole-password", password)
        print("Pi-hole app password saved." if accepted else "Saved, but Pi-hole didn't answer, so it isn't tested.")
        return


if __name__ == "__main__":
    what = {"admin": set_admin, "pihole": set_pihole}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if not what:
        sys.exit(__doc__)
    if os.geteuid() != 0:
        sys.exit("Run it with sudo.")
    try:
        what()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Nothing was changed.")
