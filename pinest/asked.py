"""What the apps page asked for, done as root by pinest-store-work.service.

The page's program isn't trusted here: someone could have broken into it. All it can say is install, move or remove, the id of an app, an
address, and whether the saved data goes too, or that Pi-hole should be updated. Which apps exist, and their files, come from GitHub and never from the request. So the worst
it can do is what the admin could do on the page.
"""

import json
import os
import re
import stat
import time

from . import apart, apps, pihole, store
from .generate import STORE_USER
from .install import Installer, InstallError
from .machine import APP_WORK
from .settings import APP_ID, check_value
from .update import Record

REQUEST = "/var/lib/pinest-store/request.json"
WORDS = {"install": {"address": str}, "move": {"address": str}, "remove": {"data": bool}, "update": {}}      # and what each one says besides ask, do and id
WRONG = "The apps page asked for something that isn't possible. Nothing was changed."


def read_request(machine):
    """The request, or InstallError. Nothing of a wrong one is repeated, because the file could lead to something secret."""
    try:
        number = os.open(machine.path(REQUEST), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with open(number, "rb") as file:
            if not stat.S_ISREG(os.fstat(number).st_mode):
                raise ValueError
            data = file.read(2001)
        request = json.loads(data) if len(data) <= 2000 else None
        more = WORDS[request["do"]]
        good = (set(request) == {"ask", "do", "id", *more} and all(type(request[key]) is kind for key, kind in more.items())
                and re.fullmatch(r"[0-9a-f]{32}", request["ask"]) and re.fullmatch(APP_ID, request["id"])
                and (request["do"] == "update") == (request["id"] == "pihole"))      # the only part of the base that's here, and nothing else is done to it
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        good = False
    if not good:
        raise InstallError(WRONG)
    return request


class Work(Record):
    """How far it is and how it ended, for the page."""

    def __init__(self, machine, request, steps):
        super().__init__(machine, True, steps, None, None)
        self.now = {"state": "running", "ask": request["ask"], "do": request["do"], "id": request["id"], "name": request["id"], "address": None,
                    "step": None, "percent": 0, "error": None}

    def write(self, **more):
        self.now |= more
        self.m.write(APP_WORK, json.dumps({**self.now, "at": int(time.time())}, indent=2) + "\n", 0o640, group=STORE_USER)


def steps(request):
    if request["do"] == "update":
        return pihole.STEPS
    return ((("Download", 2),) if request["do"] == "install" else ()) + Installer.STEPS


def run(installer, change):
    """change: an apps.Changer."""
    request = read_request(installer.m)
    record = Work(installer.m, request, steps(request))

    def work():
        say = installer.say

        def tell(text):
            record.heard(text)
            if text == f"== {pihole.BACK}":
                record.write(step=pihole.BACK, percent=None)
            say(text)
        installer.say = tell
        record.write()
        try:
            apps.in_words(lambda: do(installer, change, request, record))()
        except KeyboardInterrupt:
            record.write(state="interrupted")
            raise
        except InstallError as exc:
            record.write(state="failed", error=str(exc))
            raise
        except Exception as exc:
            record.write(state="failed", error=f"Something unexpected went wrong: {type(exc).__name__}")
            raise
        record.write(state="done", percent=100)
    try:
        follow = apart.start(installer, work)
    except InstallError as exc:      # another one is at work
        record.write(state="failed", error=str(exc).splitlines()[0])
        raise
    follow()


def do(installer, change, request, record):
    name, settings, machine = request["id"], installer.settings, installer.m
    if request["do"] == "update":
        record.write(name="Pi-hole")
        return pihole.Update(installer).run()
    now = next((a.address for a in settings.apps if a.id == name), None)
    known = next((app for app, _ in installer.apps if app.id == name), None)
    if known:
        record.write(name=known.name, address=now)
    if request["do"] == "remove":
        if now is None and name not in apps.folders(machine, apps.CODE):
            raise InstallError(WRONG)
        return change.remove(name, request["data"])
    if request["do"] == "move" and not known:
        raise InstallError(WRONG)
    if request["do"] == "install":
        installer.say("== Download")
    try:
        listed = store.listed()
    except apps.AppError:
        if request["do"] == "install":
            raise
        listed = []      # it only helps to choose a free address
    entry = next((app for app in listed if app["id"] == name), None)
    if request["do"] == "install" and entry is None:
        raise InstallError("That app isn't in the list any more. Nothing was changed.")
    address = request["address"]
    try:
        why = apps.free_address(check_value("app_address", address), name, settings, listed)
    except ValueError as exc:
        why = str(exc)
    if why:
        raise InstallError(f"The address {address if len(address) < 64 else 'you chose'} {why}. Nothing was changed.")
    if request["do"] == "move":
        record.write(address=address)
        return change.change_address(name, address)
    if apps.origin(machine, name) == apps.OWN:
        raise InstallError(f"You already have {entry['name']} from your own folder. Remove that one first. What you saved in it stays.")
    if not apps.memory_limits(machine):
        raise InstallError("Apps need memory limits, and those start working after a restart of the Pi. Nothing was changed.")
    record.write(name=entry["name"], address=address)
    return change.install(store.download(entry), address, apps.REPOSITORY)
