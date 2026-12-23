"""Apps: what one may say about itself, the box it runs in, and getting it in and out.

An app is never trusted, also when it was reviewed. Nothing of it runs during the installation, app.toml has no commands in it, and the
unit below is written by pinest alone. The format is explained in docs/apps.md.
"""

import http.client
import re
import shutil
import socket
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .machine import CommandError, InstallError, digest
from .parts import BASE
from .settings import APP_ID, LABEL, RESERVED, AppSettings, SettingsError, with_app, without_app

SYSTEMD = "/etc/systemd/system"
CODE = "/opt/pinest-apps"          # <id>/app is the app, and <id>/root the folder it sees as the whole system
DATA = "/var/lib/pinest-apps"      # <id>, the only place an app can keep something
DOORS = "/run/pinest-apps"         # <id>.sock, the only way into an app's network
GROUP = "pinest-apps"              # who may ask an app whether it's all right: our own services
SLICE = "pinest-apps.slice"
PORT = 8080                        # the same for all: each one is alone in its network
FORMAT = 1
OWN, REPOSITORY = "folder", "repository"      # where an app came from

MAX_FILES, MAX_BYTES = 2000, 30 * 1024**2
MEMORY = (32, 1024)                # MB, from and to
VERSION = r"\d{1,5}\.\d{1,5}\.\d{1,5}"
FILE = r"[A-Za-z0-9_][A-Za-z0-9_.@-]*(/[A-Za-z0-9_][A-Za-z0-9_.@-]*)*"
TAKEN = {*BASE, *RESERVED, "web"}      # ids of the base, and names that would look like it

FIELDS = {"format", "id", "name", "description", "version", "start", "author", "license", "source", "address", "memory", "restart", "web"}
REQUIRED = ("format", "id", "name", "description", "version", "start")
LENGTHS = {"name": 40, "description": 120, "author": 60, "license": 40, "source": 200, "restart": 200}


class AppError(InstallError):
    pass


@dataclass(frozen=True)
class App:
    id: str
    name: str
    description: str
    version: str
    start: str
    author: str = ""
    license: str = ""
    source: str = ""
    address: str = ""
    memory: int = 128
    restart: str = ""
    files: str = ""      # the folder with its page

    @property
    def unit(self):
        return f"pinest-app-{self.id}.service"


# ── Reading an app ─────────────────────────────────────────────────────────

def describe(text):
    """app.toml, checked. AppError has every problem in it."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AppError(f"app.toml can't be read: {exc}") from None
    if type(data.get("format")) is int and data["format"] > FORMAT:
        raise AppError("This app needs a newer ThePiNest. First run: sudo pinest update")
    problems = [f"{key} is missing" for key in REQUIRED if key not in data]
    problems += [f"there's no setting called {key}" for key in sorted(set(data) - FIELDS)]

    def need(ok, what):
        if not ok:
            problems.append(what)

    def text_of(key):
        return data[key] if isinstance(data.get(key), str) else ""

    need("format" not in data or type(data["format"]) is int and data["format"] == FORMAT, f"format must be {FORMAT}")
    for key, longest in LENGTHS.items():
        if key in data:
            value = text_of(key)
            need(value.strip() == value and 0 < len(value) <= longest and value.isprintable(),
                 f"{key} must be text on one line, with at most {longest} characters")
    if "id" in data:
        need(re.fullmatch(APP_ID, text_of("id")), "id must be 2 to 20 lowercase letters, numbers and dashes, and begin with a letter")
        need(text_of("id") not in TAKEN and not text_of("id").startswith("link-"), f"id can't be {text_of('id')}, because ThePiNest uses that itself")
    if "version" in data:
        need(re.fullmatch(VERSION, text_of("version")), 'version must be three numbers, such as "1.0.0"')
    if "start" in data:
        need(re.fullmatch(FILE, text_of("start")) and re.fullmatch(r"server/.+\.py", text_of("start")),
             'start must be a Python file in the folder server, such as "server/server.py"')
    if "source" in data:
        need(re.fullmatch(r"https://[^\s\"'<>\\]+", text_of("source")), "source must be a web address that starts with https://")
    if "address" in data:
        need(re.fullmatch(LABEL, text_of("address")) and text_of("address") not in RESERVED, "address must be a free name such as \"notes\"")
    memory = re.fullmatch(r"(\d{1,5})M", data.get("memory", "128M") if isinstance(data.get("memory", "128M"), str) else "")
    need(memory and MEMORY[0] <= int(memory[1]) <= MEMORY[1], f'memory must be from "{MEMORY[0]}M" to "{MEMORY[1]}M"')
    web = data.get("web", {})
    files = web.get("files", "") if isinstance(web, dict) else None
    need(isinstance(web, dict) and set(web) <= {"files"} and isinstance(files, str)
         and (not web or re.fullmatch(FILE, files) and re.match(r"web(/|$)", files)),
         '[web] can only have files, the folder of the page, such as "web" or "web/dist"')
    if problems:
        raise AppError("app.toml isn't right yet:\n" + "\n".join(f"  - {p}" for p in problems))
    return App(**{key: data[key] for key in FIELDS - {"format", "web", "memory", "address"} if key in data},
               address=data.get("address", data["id"]), memory=int(memory[1]), files=files)


def check_files(files):
    """files: {name: content} of a whole app. Gives what app.toml says. Everything that gets installed comes through here."""
    if "app.toml" not in files:
        raise AppError("There's no app.toml in it.")
    try:
        app = describe(files["app.toml"].decode("utf-8"))
    except UnicodeDecodeError:
        raise AppError("app.toml isn't a normal text file (UTF-8).") from None
    for name in files:
        if not re.fullmatch(FILE, name) or len(name) > 200 or not allowed(app, name):
            raise AppError(f"This file can't be part of an app: {name!r}")
    if len(files) > MAX_FILES or sum(map(len, files.values())) > MAX_BYTES:
        raise AppError(f"It's too big. An app can have {MAX_FILES} files and {MAX_BYTES // 1024**2} MB.")
    if app.start not in files:
        raise AppError(f"start is {app.start}, but that file isn't there.")
    if app.files and f"{app.files}/index.html" not in files:
        raise AppError(f"There's no index.html in {app.files}. Does the page have to be built first?")
    return app


def allowed(app, name):
    return name in ("app.toml", "LICENSE", "README.md") or name.startswith("server/") or bool(app.files) and name.startswith(f"{app.files}/")


def read_folder(folder):
    """{name: content} of the app in a folder on this computer. Only what an app consists of, so notes and tools next to it stay out."""
    folder, files, size = Path(folder), {}, 0
    if not (folder / "app.toml").is_file():
        raise AppError(f"There's no app.toml in {folder}.")
    try:
        app = describe((folder / "app.toml").read_text(encoding="utf-8"))
        wanted = [folder / name for name in ("app.toml", "LICENSE", "README.md", "server", *([app.files] if app.files else []))]
        while wanted:
            path = wanted.pop()
            name = path.relative_to(folder).as_posix()
            if path.is_symlink():
                raise AppError(f"{name} is a link. An app can only have normal files.")
            if path.is_dir():
                wanted += [p for p in path.iterdir() if p.name != "__pycache__" and not p.name.startswith(".")]
            elif path.is_file():
                size += path.stat().st_size
                if len(files) >= MAX_FILES or size > MAX_BYTES:
                    raise AppError(f"It's too big. An app can have {MAX_FILES} files and {MAX_BYTES // 1024**2} MB.")
                files[name] = path.read_bytes()
    except (OSError, UnicodeDecodeError) as exc:
        raise AppError(f"The app can't be read: {exc}") from None
    return files


# ── What ThePiNest makes of it ─────────────────────────────────────────────

def as_part(app, address):
    """Like a part of the base, see parts.py. Without a place on the home page, because apps are opened from the apps page."""
    door = f"{DOORS}/{app.id}.sock"
    web = {"subdomain": address, "door": door}
    if app.files:
        web |= {"files": app.files, "root": f"{CODE}/{app.id}/app"}
    return {"id": app.id, "name": app.name, "the": app.name, "unit": app.unit, "check": f"unix:{door}", "web": web,
            "restart": app.restart or f"{app.name} is unavailable for a few seconds.", "app": app}


# What an app can't do is in here, and only in here. tests/debian has an app that tries to get out, so change this together with it.
BOX = """\
[Unit]
Description=App {id} of ThePiNest
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
ExecStart=/usr/bin/python3 {code}/{start}
WorkingDirectory={code}
Environment=PORT={port} DATA={data} HOME={data} ADDRESS={url} PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
User=pinest-app-{id}
Slice={slice}
Restart=on-failure
RestartSec=5
TimeoutStopSec=15

# A network of its own, with nothing and nobody in it. pinest-door-{id} is the only way in.
PrivateNetwork=yes
RestrictAddressFamilies=AF_INET AF_INET6
IPAddressDeny=any
IPAddressAllow=localhost

# It sees Python, its own files and its data, and nothing else of the Pi. Only Python can be started, and nothing it writes itself.
# The + means inside RootDirectory. Without it these paths are the Pi's own and do nothing here, and systemd doesn't say so.
RootDirectory={folder}/root
MountAPIVFS=yes
BindReadOnlyPaths=/usr/bin/python3 /usr/lib -/usr/lib64 -/usr/share/zoneinfo -/etc/localtime {code}
BindPaths={data}
TemporaryFileSystem=/tmp:rw,noexec,nosuid,nodev,size=64M,mode=1777 /dev/shm:rw,noexec,nosuid,nodev,size=16M,mode=1777 /var/tmp:ro
NoExecPaths=+/ +{data}
ExecPaths=+/usr/bin/python3 +/usr/lib -+/usr/lib64
ProtectSystem=strict
ReadWritePaths=+{data}
PrivateDevices=yes
DevicePolicy=closed
ProtectHome=yes
ProtectProc=invisible
ProcSubset=pid
UMask=0077

# No rights, and no way to get any
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateUsers=yes
PrivateIPC=yes
ProtectClock=yes
ProtectControlGroups=yes
ProtectHostname=yes
ProtectKernelLogs=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
RemoveIPC=yes
KeyringMode=private
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallFilter=~@privileged @resources
SystemCallErrorNumber=EPERM

# Limits. When the memory runs out, apps go first.
MemoryMax={memory}M
MemorySwapMax=0
TasksMax=64
LimitFSIZE=512M
LimitCORE=0
OOMPolicy=stop
OOMScoreAdjust=900
LogRateLimitIntervalSec=30
LogRateLimitBurst=300

[Install]
WantedBy=multi-user.target
"""

DOOR = """\
[Unit]
Description=The way into app {id} of ThePiNest

[Socket]
ListenStream={door}
SocketUser=caddy
SocketGroup={group}
SocketMode=0660
DirectoryMode=0755

[Install]
WantedBy=sockets.target
"""

# Goes along with every restart of the app, and comes back with the next question.
BEHIND_THE_DOOR = """\
[Unit]
Description=Brings visitors to app {id} of ThePiNest
Requires=pinest-app-{id}.service
After=pinest-app-{id}.service
JoinsNamespaceOf=pinest-app-{id}.service
StartLimitIntervalSec=0

[Service]
ExecStart=/usr/lib/systemd/systemd-socket-proxyd --connections-max=128 127.0.0.1:{port}
PrivateNetwork=yes
DynamicUser=yes
Slice={slice}
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
ProtectProc=invisible
PrivateDevices=yes
RestrictNamespaces=yes
MemoryMax=32M
"""

ALL_TOGETHER = f"""\
[Unit]
Description=All apps of ThePiNest

[Slice]
# The house needs its DNS more than any app, so the base always goes first.
MemoryMax=50%
MemorySwapMax=0
CPUWeight=20
IOWeight=20
TasksMax=1024
"""


def unit_files(app, address, domain):
    values = {"id": app.id, "start": app.start, "memory": app.memory, "port": PORT, "group": GROUP, "slice": SLICE, "folder": f"{CODE}/{app.id}",
              "code": f"{CODE}/{app.id}/app", "data": f"{DATA}/{app.id}", "door": f"{DOORS}/{app.id}.sock", "url": f"http://{address}.{domain}"}
    return {f"{SYSTEMD}/{app.unit}": BOX.format(**values), f"{SYSTEMD}/pinest-door-{app.id}.socket": DOOR.format(**values),
            f"{SYSTEMD}/pinest-door-{app.id}.service": BEHIND_THE_DOOR.format(**values), f"{SYSTEMD}/{SLICE}": ALL_TOGETHER}


def with_bar(page):
    """The app's index.html with ThePiNest's bar, see bar.js. Right at the start of <head>, so that it's there before the app draws anything."""
    line = '<script src="/.pinest/bar.js"></script>'
    begin = re.search(r"<head(\s[^>]*)?>", page, re.I) or re.search(r"<html(\s[^>]*)?>", page, re.I) or re.search(r"<!doctype[^>]*>", page, re.I)
    at = begin.end() if begin else 0
    return page[:at] + line + page[at:]


def units_in(files):
    """The app units among these paths."""
    return sorted(Path(p).name for p in files if re.fullmatch(rf"{SYSTEMD}/pinest-(app|door)-[a-z0-9-]+\.(service|socket)", p))


def ask_door(path, timeout=5):
    """The status of an app, or None when it doesn't answer. It never follows where the app sends it."""
    door = http.client.HTTPConnection("app", timeout=timeout)
    try:
        door.sock = socket.socket(socket.AF_UNIX)
        door.sock.settimeout(timeout)
        door.sock.connect(path)
        door.request("GET", "/", headers={"User-Agent": "pinest"})
        return door.getresponse().status
    except (AttributeError, OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        door.close()


# ── On the Pi ──────────────────────────────────────────────────────────────

def folders(machine, where):
    """The ids of apps with something in CODE or DATA."""
    try:
        return sorted(p.name for p in machine.path(where).iterdir() if re.fullmatch(APP_ID, p.name))
    except (FileNotFoundError, NotADirectoryError):
        return []


def origin(machine, name):
    return (machine.read(f"{CODE}/{name}/from") or "").strip()


def installed(machine, settings):
    """([(app, address)], notes) for the apps in the settings. One with a mistake in it is left out, and the rest goes on."""
    found, notes = [], []
    for wanted in settings.apps:
        text = machine.read(f"{CODE}/{wanted.id}/app/app.toml")
        try:
            if text is None:
                raise AppError(f"it isn't installed. To install it: sudo pinest install {wanted.id}")
            app = describe(text)
            if app.id != wanted.id:
                raise AppError(f"its app.toml says that it's {app.id}")
            found.append((app, wanted.address))
        except AppError as exc:
            notes.append(f"{wanted.id} is in the settings, but {exc}")
    return found, notes


def fingerprint(machine, app):
    """Changes with every file of the app."""
    folder = machine.path(f"{CODE}/{app.id}/app")
    return digest("\0".join(f"{p.relative_to(folder).as_posix()} {digest(p.read_bytes())}"
                            for p in sorted(folder.rglob("*")) if p.is_file()).encode())


def put_back_unfinished(machine, answers):
    """An installation that stopped halfway leaves the version before next to the new one. If the new one works it stays, and otherwise
    the old one comes back with its data. Looked at before anything else happens to the apps. True when there was one."""
    found = False
    for name in folders(machine, CODE):
        here = machine.path(f"{CODE}/{name}")
        for left in ("app.new", "app.gone"):
            shutil.rmtree(here / left, ignore_errors=True)
        if (here / "app.old").exists():
            found = True
            if (here / "app").exists() and answers(f"{DOORS}/{name}.sock") is not None:
                forget_old(machine, name)
            else:
                go_back(machine, name)
        else:      # only the copy of the data was made
            shutil.rmtree(here / "data.old", ignore_errors=True)
    return found


def forget_old(machine, name):
    here = machine.path(f"{CODE}/{name}")
    if (here / "app.old").exists():      # another name first, so half of one is never taken for a version to go back to
        (here / "app.old").rename(here / "app.gone")
    for old in ("app.gone", "data.old"):
        if (here / old).exists():
            shutil.rmtree(here / old)


def go_back(machine, name):
    stop(machine, name)
    here, data = machine.path(f"{CODE}/{name}"), machine.path(f"{DATA}/{name}")
    if (here / "data.old").exists():
        shutil.rmtree(f"{data}.pinest-new", ignore_errors=True)
        machine.do("cp", "-a", "-T", str(here / "data.old"), f"{data}.pinest-new", timeout=1800)
        if data.exists():
            shutil.rmtree(data)
        Path(f"{data}.pinest-new").rename(data)
    if (here / "app").exists():
        shutil.rmtree(here / "app")
    (here / "app.old").rename(here / "app")
    forget_old(machine, name)


def stop(machine, name):
    machine.run("systemctl", "stop", f"pinest-door-{name}.socket", f"pinest-door-{name}.service", f"pinest-app-{name}.service")


def in_place(apps, now):
    """These apps with this one's new settings: where it was, or at the end when it's new."""
    return tuple(now if a.id == now.id else a for a in apps) if any(a.id == now.id for a in apps) else (*apps, now)


class Changer:
    """Installs, changes and removes one app. Each time the settings file changes first, and then all of it is applied."""

    def __init__(self, installer, path, load, installer_for):
        self.i, self.m, self.path, self.load, self.installer_for = installer, installer.m, path, load, installer_for

    def write_settings(self, change, expected):
        """Only the app's own lines change. What someone wrote around them stays."""
        text = change(self.m.read(self.path))
        self.m.write(self.path, text)
        try:
            fine = self.load(self.m.path(self.path)).apps == expected
        except SettingsError:
            fine = False
        if not fine:
            raise AppError(f"The apps in {self.path} are written in a way that can't be changed from here. Change them there, and run: sudo pinest apply")

    def apply(self):
        """With the settings as they are now. Gives the installer that did it."""
        made = self.installer_for(self.m, self.load(self.m.path(self.path)))
        made.say, made.changing_apps = self.i.say, True
        for tool in ("dns", "http", "pihole_api", "sleep", "ask_app"):
            setattr(made, tool, getattr(self.i, tool))
        try:
            made.apply()
        finally:
            self.i.restart_needed = self.i.restart_needed or made.restart_needed
        return made

    def install(self, files, address, came_from):
        app = check_files(files)
        put_back_unfinished(self.m, self.i.ask_app)
        text, before = self.m.read(self.path), self.i.settings.apps
        now = AppSettings(app.id, address)
        here = self.m.path(f"{CODE}/{app.id}")
        old = (here / "app").exists()

        self.i.say(f"Copying {app.name}")
        for name, content in files.items():
            target = here / "app.new" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        self.m.do("chmod", "-R", "u=rwX,go=rX", str(here / "app.new"))
        self.m.run("sync", "-f", str(here / "app.new"))
        if old:
            stop(self.m, app.id)
            data = self.m.path(f"{DATA}/{app.id}")
            if data.exists():
                self.i.say("Keeping a copy of its data")
                self.m.do("cp", "-a", "-T", str(data), str(here / "data.old"), timeout=1800)
            (here / "app").rename(here / "app.old")
        (here / "app.new").rename(here / "app")
        self.m.write(f"{CODE}/{app.id}/from", came_from + "\n", 0o644)
        self.write_settings(lambda text: with_app(text, now), in_place(before, now))
        if app.id not in self.apply().silent_apps:
            forget_old(self.m, app.id)
            return
        _, why = self.m.run("journalctl", "-u", app.unit, "-n", "15", "-o", "cat", "--no-pager")
        self.i.say(f"{app.name} doesn't start, so it's taken out again")
        self.m.write(self.path, text)
        if old:
            go_back(self.m, app.id)
        else:
            stop(self.m, app.id)
        self.apply()
        if not old:
            shutil.rmtree(here)
        raise AppError(f"{app.name} {app.version} didn't start here, so " + ("the version before is back, with its data." if old else "it was taken out again.")
                       + f"\nThe last things it said:\n{why.strip()}")

    def change_address(self, name, address):
        put_back_unfinished(self.m, self.i.ask_app)
        now = AppSettings(name, address)
        self.write_settings(lambda text: with_app(text, now), in_place(self.i.settings.apps, now))
        self.apply()

    def remove(self, name, data):
        """data: whether what people saved in it goes too."""
        put_back_unfinished(self.m, self.i.ask_app)
        if any(a.id == name for a in self.i.settings.apps):
            self.write_settings(lambda text: without_app(text, name), tuple(a for a in self.i.settings.apps if a.id != name))
        self.apply()
        stop(self.m, name)
        delete(self.m, name, data)


def delete(machine, name, data):
    """The files of an app that doesn't run any more. Its user stays as long as its data: a new one could get the same number."""
    if machine.path(f"{CODE}/{name}").exists():
        shutil.rmtree(machine.path(f"{CODE}/{name}"))
    saved = machine.path(f"{DATA}/{name}")
    if data and saved.exists():
        shutil.rmtree(saved)
    if not saved.exists() and machine.run("id", "-u", f"pinest-app-{name}")[0]:
        machine.run("userdel", f"pinest-app-{name}")


def free_address(address, name, settings, listed):
    """Why this app can't have this address, or "". listed: the apps in the repository."""
    if any(a.address == address and a.id != name for a in settings.apps):
        return "is already used by another app"
    if any(app["address"] == address and app["id"] != name for app in listed or ()):
        return "belongs to an app in the repository"
    return ""


def memory_limits(machine):
    return "memory" in (machine.read("/sys/fs/cgroup/cgroup.controllers") or "").split()


def in_words(work):
    """For apart.start(): a command that failed is an answer too, and not something unexpected."""
    def run():
        try:
            work()
        except (CommandError, OSError) as exc:
            raise InstallError(f"{exc}\nWhen that's solved, run the same command again.") from None
    return run
