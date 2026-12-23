"""Installs, updates and undoes everything the settings ask for.

plan() lists what apply() would change, from the same questions, so an empty plan means there's nothing to do.
The order protects the house: Pi-hole is only pointed at Unbound after Unbound has answered, and goes back if a test fails.
"""

import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import quote

from . import VERSION, apps
from . import dns as dns_client
from .generate import PASSWORDS, PROVIDERS, STORE_UNIT, STORE_USER, UPDATE_UNIT, USER, bar_copy, generate, host, pihole_settings, web_address
from .machine import CommandError, InstallError, failure
from .parts import ROOT, base_parts
from .pihole import put_back_unfinished, unfinished
from .settings import BLOCKLISTS

SYSTEMD = "/etc/systemd/system"
CADDYFILE = "/etc/caddy/Caddyfile"
CADDY_SITES = "/etc/caddy/pinest"
IMPORT = f"import {CADDY_SITES}/*.caddy"
PIHOLE_TOML = "/etc/pihole/pihole.toml"
PIHOLE_PASSWORD = "/etc/pinest/pihole-password"
PIHOLE_CLI = "/etc/pihole/cli_pw"                    # a password Pi-hole makes for programs that run as root
PIHOLE_API = "http://127.0.0.1:8081/api"
APP_HASH = "webserver.api.app_pwhash"
APP_PASSWORD = f"{PASSWORDS}/pihole-password"        # what the dashboard signs in to Pi-hole with
PIHOLE_INSTALLER = "https://raw.githubusercontent.com/pi-hole/pi-hole/master/automated%20install/basic-install.sh"
GRAVITY = "/etc/pihole/gravity.db"
AD_NAMES = ("ad.doubleclick.net", "googleads.g.doubleclick.net", "pagead2.googlesyndication.com")
LIGHTDM = "/etc/lightdm/lightdm.conf"
CONSOLE_LOGIN = f"{SYSTEMD}/getty@tty1.service.d/autologin.conf"
CMDLINE = "/boot/firmware/cmdline.txt"
MEMORY = "cgroup_enable=memory"
RESTART = "/run/reboot-required"      # Debian's own sign, gone after a restart. The dashboard and doctor look at it
UNUSED = ("nfs-client.target", "nfs-blkmap.service", "rpcbind.socket", "rpcbind.service", "bluetooth.service")
MASKED = ("rpcbind.socket", "rpcbind.service")   # other programs would start these again
SPECIAL = (CADDYFILE, LIGHTDM, CONSOLE_LOGIN)     # changed, not generated

# port: (the program that may already have it, the unit that proves it's ours)
PORTS = {53: ("pihole-FTL", None), 80: ("caddy", None), 5335: ("unbound", None), 8081: ("pihole-FTL", None),
         9000: ("python3", "pinest-home"), 9001: ("python3", "pinest-dashboard"),
         9002: ("python3", "pinest-store")}
NEEDS_SUDO = "Some of it can only be seen with sudo: sudo pinest apply --check"


AGAIN = "Try the blocklist again that had nothing in it:"


def http_status(url, host=None, timeout=5):
    """The status code, or None when nothing answers."""
    try:
        request = urllib.request.Request(url, headers={"Host": host} if host else {})
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code
    except (OSError, ValueError):
        return None


def pihole_api(method, path, body=None, sid=None):
    """Pi-hole's answer, or None."""
    try:
        request = urllib.request.Request(PIHOLE_API + path, method=method, data=json.dumps(body).encode() if body else None,
                                         headers={"Content-Type": "application/json", **({"X-FTL-SID": sid} if sid else {})})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.loads(answer.read() or b"{}")
    except (OSError, ValueError):
        return None


def apps_units(app):
    return app.unit, f"pinest-door-{app.id}.socket", f"pinest-door-{app.id}.service"


def digest_of(*texts):
    return hashlib.sha256("\0".join(texts).encode()).hexdigest()


class Installer:
    def __init__(self, machine, settings, root=ROOT, say=print, any_machine=False):
        self.m, self.settings, self.root, self.say = machine, settings, Path(root), say
        self.any_machine = any_machine      # for tests: allows something that isn't a Raspberry Pi
        self.read_parts()
        self.dns, self.http, self.pihole_api, self.sleep = dns_client, http_status, pihole_api, time.sleep
        self.ask_app = apps.ask_door
        self.silent_apps = []      # after apply: the ones that didn't start
        self.changing_apps = False      # apps.py is in the middle of an installation, and takes care of it
        self.restart_needed = False

    def read_parts(self):
        # Mistakes in an app never stop the rest, so those are only notes.
        self.apps, self.app_notes = apps.installed(self.m, self.settings)
        self.parts = base_parts(self.settings, self.root) + [apps.as_part(app, address) for app, address in self.apps]
        self.files = {**generate(self.settings, self.parts), **self.unit_files()}

    def unit_files(self):
        base = self.root / "base"
        sources = {f"{SYSTEMD}/pinest-home.service": base / "home/pinest-home.service",
                   f"{SYSTEMD}/pinest-watchdog.service": base / "dashboard/pinest-watchdog.service",
                   f"{SYSTEMD}/caddy.service.d/pinest.conf": base / "system/restart.conf"}
        if self.settings.dashboard:
            sources[f"{SYSTEMD}/pinest-dashboard.service"] = base / "dashboard/pinest-dashboard.service"
            sources[f"{SYSTEMD}/{UPDATE_UNIT}"] = base / f"dashboard/{UPDATE_UNIT}"
            sources[f"{SYSTEMD}/pinest-store.service"] = base / "apps/pinest-store.service"
            sources[f"{SYSTEMD}/{STORE_UNIT}"] = base / f"apps/{STORE_UNIT}"
        if self.settings.encrypted:
            sources[f"{SYSTEMD}/unbound.service.d/pinest.conf"] = base / "unbound/restart.conf"
        files = {path: source.read_text(encoding="utf-8") for path, source in sources.items()}
        for app, address in self.apps:
            files |= apps.unit_files(app, address, self.settings.domain)
            page = self.m.read(f"{apps.CODE}/{app.id}/app/{app.files}/index.html") if app.files else None
            if page is not None:
                files[f"{bar_copy(app.id)}/index.html"] = apps.with_bar(page)
        return files

    # ── Questions about the system ────────────────────────────────────────

    def host(self, part):
        return host(self.settings, part)

    def address(self, part):
        return web_address(self.settings, part)

    def active(self, unit):
        return self.m.run("systemctl", "is-active", "--quiet", unit)[0]

    def package(self, name):
        ok, out = self.m.run("dpkg-query", "-W", "-f=${Status}", name)
        return ok and out.strip() == "install ok installed"

    def missing_packages(self):
        wanted = ["caddy", "curl", "polkitd"]
        wanted += ["unbound"] if self.settings.encrypted else []
        wanted += ["unattended-upgrades"] if self.settings.security_updates else []
        return [p for p in wanted if not self.package(p)]

    def pihole_installed(self):
        return self.m.path("/usr/bin/pihole-FTL").exists()

    def needs_pihole(self):
        """Not there, or its installation stopped halfway."""
        try:
            return not self.pihole_installed() or bool(self.m.state.get("pihole", {}).get("unfinished"))
        except PermissionError:
            return False

    def changed_files(self, prefix=""):
        return [p for p, text in self.files.items() if p.startswith(prefix) and self.m.read(p) != text]

    def stale_files(self):
        """Written earlier, but these settings don't need them any more."""
        return [p for p in self.m.state.get("files", {}) if p not in self.files and p not in SPECIAL]

    def pihole_file(self):
        try:
            return tomllib.loads(self.m.read(PIHOLE_TOML) or "")
        except tomllib.TOMLDecodeError as exc:
            raise InstallError(f"Pi-hole's settings file {PIHOLE_TOML} can't be read: {exc}") from None

    def pihole_now(self):
        data = self.pihole_file()
        return {key: data.get(key.split(".")[0], {}).get(key.split(".")[1]) for key in pihole_settings(self.settings)}

    def app_hash(self):
        return self.pihole_file().get("webserver", {}).get("api", {}).get("app_pwhash") or ""

    def needs_app_password(self):
        """Pi-hole has room for one app password. One that something else uses stays."""
        if not self.settings.dashboard or self.m.read(APP_PASSWORD) is not None:
            return False
        # Ours without the password file: it stopped halfway last time.
        return self.app_hash() in ("", self.m.state.get("pihole", {}).get("app_hash"))

    def pihole_changes(self):
        """{setting: (now, new)}. Lines the owner added to dnsmasq_lines stay."""
        now, wanted = self.pihole_now(), pihole_settings(self.settings)
        lines = "misc.dnsmasq_lines"
        current = now[lines] or []
        earlier = self.m.state.get("pihole", {}).get("lines", [])
        about_us = re.compile(rf"(address|local)=/{re.escape(self.settings.domain)}/")
        others = [x for x in current if x not in earlier and not about_us.match(x)]
        merged = others + wanted[lines]
        wanted[lines] = current if sorted(current) == sorted(merged) else merged
        return {key: (now[key], new) for key, new in wanted.items() if now[key] != new}

    # Blocklists. Ours are the ones in the settings; what the owner adds on Pi-hole's page is never touched.

    def lists_now(self):
        """{address: could it be used}"""
        path = self.m.path(GRAVITY)
        try:
            path.open("rb").close()      # PermissionError when only root may read it
        except FileNotFoundError:
            return {}
        try:
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
                return {address: bool(number) for address, number in db.execute("SELECT address, number FROM adlist WHERE type = 0")}
        except sqlite3.Error as exc:
            raise InstallError(f"Pi-hole's blocklists can't be read from {GRAVITY}: {exc}. Try again in a minute.") from None

    def our_lists(self):
        added = self.m.added()
        return added.get("lists", list(BLOCKLISTS) if added["pihole"] else [])

    def wanted_lists(self):
        # Someone's own Pi-hole already has the lists they chose, so it doesn't get the default one.
        return () if self.settings.blocklists == BLOCKLISTS and not self.m.added()["pihole"] else self.settings.blocklists

    def list_changes(self):
        """(to add, to remove)"""
        now, wanted = self.lists_now(), self.wanted_lists()
        return [a for a in wanted if a not in now], [a for a in self.our_lists() if a in now and a not in wanted]

    def empty_lists(self):
        """In Pi-hole, but without anything to block: a wrong address, or the download failed."""
        now = self.lists_now()
        return [a for a in self.wanted_lists() if a in now and not now[a]]

    def download_waits(self):
        """The lists changed, but Pi-hole doesn't use that yet."""
        return bool(self.m.added().get("download_waits"))

    def set_up_lists(self):
        add, remove = self.list_changes()
        if add or remove:
            self.change_lists(add, remove)
        if self.download_waits() or self.empty_lists():
            self.download_lists()
            for address in [] if self.download_waits() else self.empty_lists():
                self.say(f"Note: Pi-hole found nothing to block in this list. Is the address right? {address}")

    def download_lists(self):
        self.say("Getting the blocklists")
        if self.m.run("pihole", "-g", timeout=1800)[0]:
            self.m.remember(download_waits=False)
        else:
            self.m.remember(download_waits=True)
            self.say("Note: The blocklists couldn't be downloaded. To try again: sudo pinest apply")

    def change_lists(self, add, remove):
        # Before the change, so an interruption can still be undone.
        self.m.remember(lists=[*dict.fromkeys([*self.our_lists(), *add])], download_waits=True)
        with self.pihole_session() as sid:
            if add:
                self.pihole_api("POST", "/lists?type=block", {"address": add, "comment": "From pinest.toml"}, sid)
            for address in remove:
                self.pihole_api("DELETE", f"/lists/{quote(address, safe='')}?type=block", sid=sid)
        now = self.lists_now()
        if any(a not in now for a in add) or any(a in now for a in remove):
            raise InstallError("Pi-hole didn't take the new blocklists. Look at: systemctl status pihole-FTL")
        self.m.remember(lists=[a for a in self.our_lists() if a not in remove])

    def caddyfile(self):
        """The main Caddyfile with our import in it. Sites that are already there stay."""
        now = self.m.read(CADDYFILE)
        if now is not None and IMPORT in (line.strip() for line in now.splitlines()):
            return now
        ours = f"# pinest's sites. Your own sites can go in this file too.\n{IMPORT}\n"
        if now is None or self.is_package_default(CADDYFILE, "caddy", now):
            return ours
        return now.rstrip("\n") + "\n\n" + ours

    def is_package_default(self, path, package, text):
        ok, out = self.m.run("dpkg-query", "-W", "-f=${Conffiles}", package)
        found = re.search(rf"^\s*{re.escape(path)} ([0-9a-f]{{32}})", out, re.M) if ok else None
        return bool(found) and hashlib.md5(text.encode("utf-8", "surrogateescape")).hexdigest() == found[1]

    def units_to_turn_off(self):
        if not self.settings.disable_unused or re.search(r"\snfs4?\s", self.m.read("/proc/mounts") or ""):
            return []       # wanted, or someone uses a network drive
        return [u for u in UNUSED if self.m.run("systemctl", "is-enabled", u)[1].strip() == "enabled"]

    def units_to_turn_on(self):
        return [] if self.settings.disable_unused else list(self.m.state.get("units_off", []))

    def logs_in_by_itself(self):
        return bool(re.search(r"^autologin-user=.", self.m.read(LIGHTDM) or "", re.M)) or self.m.read(CONSOLE_LOGIN) is not None

    def login_changes(self):
        return self.settings.desktop_login == "ask" and self.m.has("raspi-config") and self.logs_in_by_itself()

    def memory_changes(self):
        """Raspberry Pi OS starts without memory limits, which apps need."""
        text = self.m.read(CMDLINE)
        return text is not None and len(text.splitlines()) == 1 and MEMORY not in text.split()

    def code(self, folder):
        """Changes when the program does, so an update restarts it."""
        return digest_of(*(p.name + p.read_text(encoding="utf-8") for p in sorted((self.root / folder).glob("*.py"))))

    def own_units(self):
        """{unit: a fingerprint of everything it reads when it starts}"""
        lists = "/etc/pinest/generated"
        # With the version, so the dashboard always says which one this is, and open pages know when to load themselves again.
        dashboard = VERSION + self.code("base/dashboard/server"), [f"{lists}/dashboard.env", f"{lists}/dashboard.json"]
        units = {"pinest-home": (self.code("base/home/server"), [f"{lists}/home.env"]), "pinest-watchdog": dashboard}
        if self.settings.dashboard:
            units["pinest-dashboard"] = dashboard
            units["pinest-store"] = VERSION + self.code("base/apps/server") + self.code("pinest"), [f"{lists}/apps.env"]
        return {name: digest_of(code, *(self.files[p] for p in [*paths, f"{SYSTEMD}/{name}.service"]))
                for name, (code, paths) in units.items()}

    def units_to_start(self):
        running = self.m.state.get("running", {})
        return [name for name, version in self.own_units().items() if running.get(name) != version or not self.active(name)]

    def app_version(self, app):
        return digest_of(apps.fingerprint(self.m, app), *(text for path, text in self.files.items() if Path(path).name in apps_units(app)))

    def apps_to_start(self):
        running = self.m.state.get("apps", {})
        return [app for app, _ in self.apps if running.get(app.id) != self.app_version(app)
                or not all(self.active(unit) for unit in (app.unit, f"pinest-door-{app.id}.socket"))]

    # ── Before anything changes ───────────────────────────────────────────

    def problems(self):
        """Reasons not to start."""
        found = []
        release = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', self.m.read("/etc/os-release") or "", re.M))
        if release.get("ID") not in ("debian", "raspbian") or release.get("VERSION_ID") != "13":
            found.append(f"This needs Raspberry Pi OS based on Debian 13, and this is {release.get('PRETTY_NAME', 'something else')}.")
        if not self.any_machine and not (self.m.read("/proc/device-tree/model") or "").startswith("Raspberry Pi"):
            found.append("This isn't a Raspberry Pi.")
        if not (self.root / "base/web/dist/index.html").is_file():
            found.append("The pages aren't built. Use a release download, or run: npm --prefix base/web run build")
        free = shutil.disk_usage(self.m.root).free
        if free < 2 * 1024**3:
            found.append(f"There's only {free / 1024**3:.1f} GB free. It needs 2 GB.")
        found += self.address_problems() + self.port_problems()
        if (self.missing_packages() or self.needs_pihole()) and self.http("https://raw.githubusercontent.com/") is None:
            found.append("The internet can't be reached, and some programs have to be downloaded.")
        return found

    def address_problems(self):
        ok, out = self.m.run("ip", "-j", "-4", "address")
        here = {a["local"]: card["ifname"] for card in json.loads(out) for a in card.get("addr_info", [])
                if card["ifname"] != "lo"} if ok else {}
        s = self.settings
        if s.ip not in here:
            return [f"network.ip is {s.ip}, but this Pi has {', '.join(here) or 'no address'}. Correct it in the settings file."]
        if here[s.ip] != s.interface:
            return [f"network.interface is {s.interface}, but {s.ip} is on {here[s.ip]}. Correct it in the settings file."]
        return []

    def port_problems(self):
        found = []
        _, out = self.m.run("ss", "-Hltunp")
        for line in out.splitlines():
            fields = line.split()
            port = fields[4].rsplit(":", 1)[-1] if len(fields) > 4 else ""
            if not port.isdigit() or int(port) not in PORTS:
                continue
            port, program = int(port), re.search(r'\(\("([^"]+)"', line)
            allowed, unit = PORTS[port]
            if program is None and not self.m.is_root():
                continue      # only root sees which program it is
            program = program[1] if program else "another program"
            if program == allowed and (unit is None or self.active(unit)):
                continue
            # Pi-hole is moved away from 80 before Caddy starts. Its installer turns off systemd's own DNS on 53.
            if (port, program) in ((80, "pihole-FTL"), (53, "systemd-resolve")):
                continue
            text = f"Port {port} is already used by {program}. Stop or remove it first."
            if text not in found:
                found.append(text)
        return found

    # ── Preview ───────────────────────────────────────────────────────────

    def plan(self):
        steps, hidden = [], []

        def look(question, otherwise=()):
            try:
                return question()
            except PermissionError:
                hidden.append(question)
                return otherwise

        if look(lambda: unfinished(self.m)):
            steps.append("Put the Pi-hole from before an interrupted update back")
        packages = self.missing_packages()
        if packages:
            steps.append(f"Install {', '.join(packages)}")
        if self.needs_pihole():
            count = len(self.settings.blocklists)
            steps.append("Install Pi-hole with its official installer"
                         + (f", and add {'a blocklist' if count == 1 else f'{count} blocklists'}" if count else ""))
        else:
            for key, (now, new) in dict(look(self.pihole_changes)).items():
                steps.append(f"Pi-hole's {key}: {json.dumps(now)} -> {json.dumps(new)}")
            add, remove = look(self.list_changes, ((), ()))
            steps += [f"Add the blocklist {a}" for a in add] + [f"Remove the blocklist {a}" for a in remove]
            again = look(self.empty_lists)
            steps += [f"{AGAIN} {a}" for a in again]
            if not (add or remove or again) and look(self.download_waits, False):
                steps.append("Download the blocklists")
        for path, text in self.files.items():
            now = look(lambda: self.m.read(path), text)
            if now != text:
                steps.append(f"{'Create' if now is None else 'Change'} {path}")
        if look(lambda: self.m.read(CADDYFILE) != self.caddyfile(), False):
            steps.append(f"Add pinest's sites to {CADDYFILE}")
        steps += [f"Put back {path}" for path in look(self.stale_files)]
        steps += [f"Start or restart {name}" for name in look(self.units_to_start)]
        steps += [f"Start or restart the app {app.name}" for app in look(self.apps_to_start)]
        steps += [f"Turn off {unit}" for unit in self.units_to_turn_off()]
        steps += [f"Turn on {unit}" for unit in look(self.units_to_turn_on)]
        if look(self.needs_app_password, False):
            steps.append("Let the dashboard read Pi-hole's numbers")
        if look(self.login_changes, False):
            steps.append("Ask for a password when the Pi starts (after a restart)")
        if look(self.memory_changes, False):
            steps.append("Make memory limits available (after a restart)")
        if hidden:
            steps.append(NEEDS_SUDO)
        return steps

    # What apply and undo say at the start of each step, and about how long each takes compared to the others.
    STEPS = (("Programs", 5), ("Encrypted DNS", 1), ("Pi-hole", 8), ("Web server", 1), ("Home page and dashboard", 2),
             ("The Pi itself", 1), ("Last checks", 1), ("Apps", 1))
    UNDO_STEPS = (("Home page and dashboard", 1), ("Pi-hole", 2), ("The rest", 1))

    # ── Apply ─────────────────────────────────────────────────────────────

    def apply(self):
        found = self.problems()
        if found:
            raise InstallError("Nothing was changed, because:\n" + "\n".join(f"  - {p}" for p in found))
        try:
            put_back_unfinished(self)
            if not self.changing_apps and apps.put_back_unfinished(self.m, self.ask_app):
                self.read_parts()
            for (title, _), step in zip(self.STEPS, (
                    self.install_programs, self.set_up_unbound, self.set_up_pihole, self.set_up_caddy, self.set_up_apps,
                    self.set_up_system, self.last_checks, self.start_apps), strict=True):
                self.say(f"== {title}")
                step()
        except CommandError as exc:
            raise InstallError(str(exc)) from None

    def wait_for(self, question, tries=20):
        for number in range(tries):
            if number:
                self.sleep(1)
            if question():
                return True
        return False

    def apt(self, *args, **options):
        """Waits while the Pi installs its own updates, which it often does soon after its first start."""
        waited, repaired = 0, False
        while True:
            ok, out = self.m.run("apt-get", *args, env={"DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8", "LANGUAGE": "C"}, **options)
            if ok:
                return
            if "dpkg --configure -a" in out and not repaired:      # something stopped apt halfway, such as a power cut
                self.say("Finishing an installation that was interrupted earlier")
                self.m.do("dpkg", "--configure", "-a", timeout=1800, env={"DEBIAN_FRONTEND": "noninteractive"})
                repaired = True
            elif re.search(r"Could not get lock|Unable to acquire the dpkg", out) and waited < 1800:
                if not waited:
                    self.say("Waiting until the Pi has installed its own updates")
                self.sleep(5)
                waited += 5
            else:
                raise CommandError(failure(("apt-get", *args), out))

    def install_programs(self):
        # Its config goes in first, so Unbound never tries to take port 53 from Pi-hole.
        self.unbound_changed = [p for p in self.changed_files() if "/unbound" in p]
        for path in self.unbound_changed:
            self.m.manage(path, self.files[path])
        packages = self.missing_packages()
        if "was_off" not in self.m.state:      # so undo doesn't start something its owner had stopped
            self.m.state["was_off"] = [u for u in ("caddy", "unbound") if u in packages or (self.package(u) and not self.active(u))]
            self.m.save()
        if not packages:
            return
        self.m.state["packages"] = sorted({*self.m.state.get("packages", []), *packages})
        self.m.save()
        self.m.remember(packages=sorted({*self.m.added()["packages"], *packages}))
        self.say(f"Installing {', '.join(packages)}")
        self.apt("update", "-q", timeout=600)
        before = self.all_packages()
        try:
            self.apt("install", "-y", "-q", *packages, timeout=1800)
        finally:
            self.remember_new(before)

    def all_packages(self):
        return set(re.findall(r"^(\S+) ii", self.m.do("dpkg-query", "-W", "-f=${Package} ${db:Status-Abbrev}\\n"), re.M))

    def remember_new(self, before):
        """Also what came along, so uninstall can take out exactly that."""
        self.m.remember(new=sorted({*self.m.added().get("new", []), *(self.all_packages() - before)}))

    def set_up_unbound(self):
        if not self.settings.encrypted:
            self.say("Off in the settings: Pi-hole asks the providers itself")
            return
        if self.unbound_changed or not self.active("unbound"):
            self.m.do("unbound-checkconf")
            self.m.do("systemctl", "daemon-reload")
            self.m.do("systemctl", "enable", "--quiet", "unbound")
            self.m.do("systemctl", "restart", "unbound")
        if not self.wait_for(lambda: self.dns.internet_works(port=5335)):
            raise InstallError(
                "Unbound doesn't get answers, so Pi-hole wasn't changed. Some internet providers block encrypted DNS.\n"
                "To go on without it, set encrypted = false under [dns] in the settings file and run this again.")

    def set_up_pihole(self):
        if self.needs_pihole():
            self.install_pihole()
        changes = self.pihole_changes()
        memory = self.m.state.setdefault("pihole", {})
        earlier_lines = memory.get("lines", [])
        before = memory.setdefault("before", {})
        for key, (now, _) in changes.items():
            before.setdefault(key, now)
        memory["lines"] = pihole_settings(self.settings)["misc.dnsmasq_lines"]
        self.m.save()
        if changes:
            self.write_pihole({key: new for key, (_, new) in changes.items()})
        if self.wait_for(self.pihole_works):
            self.set_up_lists()
            return
        if not changes:
            raise InstallError("Pi-hole doesn't answer as it should. Look at: systemctl status pihole-FTL")
        self.write_pihole({key: now for key, (now, _) in changes.items() if now is not None})
        memory["lines"] = earlier_lines
        self.m.save()
        back = self.wait_for(self.dns.internet_works)
        raise InstallError("Pi-hole didn't answer as it should with the new settings, so its old settings are back. "
                           + ("It works as before." if back else "Look at: systemctl status pihole-FTL"))

    def write_pihole(self, values):
        """Pi-hole is stopped meanwhile. It restarts itself when its settings change, and can then miss the signal
        to stop, which holds up a normal restart for a minute."""
        self.m.do("systemctl", "stop", "pihole-FTL", timeout=120)
        try:
            for key, value in values.items():
                self.m.do("pihole-FTL", "--config", key, value if isinstance(value, str) else json.dumps(value))
        finally:
            self.m.do("systemctl", "start", "pihole-FTL", timeout=120)

    def pihole_works(self):
        a, aaaa = self.dns.ask(self.settings.domain), self.dns.ask(self.settings.domain, "AAAA")
        return (a is not None and a.addresses == [self.settings.ip] and aaaa is not None and aaaa.code == "NOERROR"
                and self.dns.internet_works())

    def install_pihole(self):
        """Its installer only runs without questions when a settings file is already there. It then thinks it's
        updating, so the blocklist and the password are left to us."""
        self.say("Installing Pi-hole (this can take a few minutes)")
        plain = [address for name in self.settings.providers for address in PROVIDERS[name][0]]
        self.m.state["pihole"] = {"installed": True, "unfinished": True, "before": {
            "dns.upstreams": plain, "misc.dnsmasq_lines": [], "dns.ignoreLocalhost": False}}
        self.m.save()
        self.m.remember(pihole=True, lists=[])
        if self.m.read(PIHOLE_TOML) is None:
            sections = {}
            for key, value in pihole_settings(self.settings).items():
                section, name = key.split(".")
                sections.setdefault(section, []).append(f"{name} = {json.dumps(value)}\n")
            self.m.write(PIHOLE_TOML, "\n".join(f"[{name}]\n{''.join(lines)}" for name, lines in sections.items()), 0o644)
        with tempfile.TemporaryDirectory() as folder:
            script = str(Path(folder) / "basic-install.sh")
            self.m.do("curl", "-fsSL", "--proto", "=https", "-o", script, PIHOLE_INSTALLER, timeout=120)
            self.apt("check", timeout=600)      # its installer doesn't wait for other ones
            before = self.all_packages()
            try:
                self.m.do("bash", script, "--unattended", timeout=1800)
            finally:
                self.remember_new(before)
        password = secrets.token_urlsafe(12)
        self.m.write(PIHOLE_PASSWORD, password + "\n", 0o600)
        self.m.do("pihole", "setpassword", password)
        del self.m.state["pihole"]["unfinished"]
        self.m.save()

    def put_back_stale(self):
        """After Pi-hole has its new settings, so it never depends on something that's gone."""
        stale = self.stale_files()
        self.stop_apps(stale)
        for path in stale:
            if path in (f"{SYSTEMD}/pinest-dashboard.service", f"{SYSTEMD}/pinest-store.service"):
                name = Path(path).stem
                self.m.run("systemctl", "disable", "--now", name)
                self.m.state.get("running", {}).pop(name, None)
            self.m.restore(path)
        if stale:
            self.m.do("systemctl", "daemon-reload")
        if any("/unbound" in p for p in stale):
            self.leave_unbound()
        return any(p.startswith(CADDY_SITES) for p in stale)

    def leave_unbound(self):
        if "unbound" in self.m.state.get("was_off", []) + self.m.state.get("packages", []):
            self.m.run("systemctl", "disable", "--now", "unbound")
        elif self.package("unbound"):
            self.m.run("systemctl", "restart", "unbound")

    def set_up_caddy(self):
        new = self.caddyfile()
        changed = self.m.read(CADDYFILE) != new or bool(self.changed_files(CADDY_SITES))
        if changed:
            self.validate_caddy(new)
        changed = self.put_back_stale() or changed
        for path in self.changed_files(CADDY_SITES):
            self.m.manage(path, self.files[path])
        if self.m.read(CADDYFILE) != new:
            self.m.manage(CADDYFILE, new)
        crash_rule = f"{SYSTEMD}/caddy.service.d/pinest.conf"
        if self.m.manage(crash_rule, self.files[crash_rule]):
            self.m.do("systemctl", "daemon-reload")
        self.m.do("systemctl", "enable", "--quiet", "caddy")
        if not self.active("caddy"):
            self.m.run("systemctl", "reset-failed", "caddy")
            self.m.do("systemctl", "restart", "caddy")
        elif changed:
            self.m.do("systemctl", "reload", "caddy")

    def validate_caddy(self, caddyfile):
        """Checks a copy first, so a mistake never reaches the running web server."""
        with tempfile.TemporaryDirectory() as folder:
            for path, text in self.files.items():
                if path.startswith(CADDY_SITES):
                    (Path(folder) / Path(path).name).write_text(text, encoding="utf-8")
            copy = Path(folder) / "Caddyfile"
            copy.write_text(caddyfile.replace(IMPORT, f"import {folder}/*.caddy"), encoding="utf-8")
            ok, out = self.m.run("caddy", "validate", "--adapter", "caddyfile", "--config", str(copy),
                                 env={"HOME": folder, "XDG_DATA_HOME": folder, "XDG_CONFIG_HOME": folder})
            if not ok:
                raise InstallError("Caddy doesn't accept the new sites, so it wasn't changed:\n" + out.strip()[-1500:])

    def set_up_apps(self):
        for user in (USER, *([STORE_USER] if self.settings.dashboard else [])):
            if not self.m.run("id", "-u", user)[0]:
                self.m.do("useradd", "--system", "--user-group", "--no-create-home", "--home-dir", "/nonexistent",
                          "--shell", "/usr/sbin/nologin", user)
        if not self.m.run("getent", "group", apps.GROUP)[0]:      # the units below need it, also without any app
            self.m.do("groupadd", "--system", apps.GROUP)
        self.m.do("install", "-d", "-o", "root", "-g", USER, "-m", "0750", str(self.m.path(PASSWORDS)))
        admin = f"{PASSWORDS}/password"
        if self.m.read(admin) is not None:      # so that it can be changed on the page
            self.m.do("chown", f"{USER}:{USER}", str(self.m.path(admin)))
        changed = [path for path in self.files if self.m.manage(path, self.files[path])]
        start = self.units_to_start()
        if start or any(path.startswith(SYSTEMD) for path in changed):
            self.m.do("systemctl", "daemon-reload")
        for name in start:
            self.m.do("systemctl", "enable", "--quiet", name)
            self.m.run("systemctl", "reset-failed", name)      # several installs in a row aren't crashes
            self.m.do("systemctl", "restart", name)
        self.m.state["running"] = self.own_units()
        self.m.save()
        if self.needs_app_password():
            self.make_app_password()

    @contextmanager
    def pihole_session(self):
        """Signs in to Pi-hole's API. Gives None when that doesn't work."""
        password, session = (self.m.read(PIHOLE_CLI) or "").strip(), {}

        def sign_in():
            session.update((self.pihole_api("POST", "/auth", {"password": password}) or {}).get("session") or {})
            return session
        if password:
            self.wait_for(sign_in, 10)      # after a start it answers DNS questions a bit earlier than this
        try:
            yield session.get("sid")
        finally:
            if session.get("sid"):
                self.pihole_api("DELETE", "/auth", sid=session["sid"])

    def make_app_password(self):
        """Makes Pi-hole's app password and gives it to the dashboard, which works without it too."""
        with self.pihole_session() as sid:
            app = (self.pihole_api("GET", "/auth/app", sid=sid) or {}).get("app") or {}
        if not app.get("password") or not app.get("hash"):
            self.say("Note: Pi-hole gave no app password, so the dashboard can't show its numbers. "
                     "To add one yourself: sudo pinest password pihole")
            return
        self.m.state.setdefault("pihole", {})["app_hash"] = app["hash"]
        self.m.save()
        self.m.do("pihole-FTL", "--config", APP_HASH, app["hash"])
        self.m.write(APP_PASSWORD, app["password"] + "\n", 0o640)
        self.m.do("chgrp", USER, str(self.m.path(APP_PASSWORD)))

    def set_up_system(self):
        for unit in self.units_to_turn_off():
            self.m.state["units_off"] = sorted({*self.m.state.get("units_off", []), unit})
            self.m.save()
            self.m.do("systemctl", "disable", "--quiet", "--now", unit)
            if unit in MASKED:
                self.m.do("systemctl", "mask", "--quiet", unit)
        self.turn_on(self.units_to_turn_on())
        self.wifi_power_saving(self.settings.wifi_power_saving)
        if self.settings.security_updates:
            self.m.do("systemctl", "enable", "--quiet", "--now", "apt-daily.timer", "apt-daily-upgrade.timer")
        if self.login_changes():
            self.ask_for_a_login()
        if self.memory_changes():
            self.m.state["memory"] = True
            self.m.save()
            self.m.write(CMDLINE, self.m.read(CMDLINE).rstrip() + f" {MEMORY}\n")
            self.needs_restart()

    def ask_for_a_login(self):
        managed = self.m.state.get("files", {})
        for path in (LIGHTDM, CONSOLE_LOGIN):
            if self.m.read(path) is not None and path not in managed:
                self.m.manage(path, self.m.read(path))      # only remembers it
        desktop = self.m.read(LIGHTDM) is not None
        self.m.do("raspi-config", "nonint", "do_boot_behaviour", "B3" if desktop else "B1")
        for path in (LIGHTDM, CONSOLE_LOGIN):
            if path in managed:
                self.m.note(path)
        self.needs_restart()

    def needs_restart(self):
        self.restart_needed = True
        self.m.write(RESTART, "*** System restart required ***\n", 0o644)

    def turn_on(self, units):
        for unit in units:
            if unit in MASKED:
                self.m.run("systemctl", "unmask", "--quiet", unit)
        for unit in units:
            self.m.run("systemctl", "enable", "--quiet", "--now", unit)
        if units:
            self.m.state["units_off"] = [u for u in self.m.state["units_off"] if u not in units]
            self.m.save()

    def wifi_power_saving(self, on):
        card = self.settings.interface
        if card.startswith("wl") and self.m.has("iw"):
            self.m.run("nmcli", "general", "reload", "conf")
            # Now, without dropping the connection. The file does it from the next start on.
            self.m.run("iw", "dev", card, "set", "power_save", "on" if on else "off")

    def last_checks(self):
        s = self.settings
        pages = {f"http://{s.domain}": (s.domain, "/"), "the home page's list": (s.domain, "/api/services"),
                 f"http://pihole.{s.domain}": (f"pihole.{s.domain}", "/admin/login")}
        if s.dashboard:
            pages["the dashboard"] = (s.domain, "/api/dashboard/status")
            pages["the apps page"] = (s.domain, "/api/apps")
        silent = [name for name, (host, path) in pages.items()
                  if not self.wait_for(lambda: self.http(f"http://127.0.0.1{path}", host) == 200)]
        if not self.wait_for(lambda: self.active("pinest-watchdog"), 5):
            silent.append("the watchdog")
        if silent:
            raise InstallError(f"It's installed, but this doesn't answer yet: {', '.join(silent)}.\n"
                               "Look at: sudo journalctl -b -n 50 -u pinest-home -u pinest-dashboard -u pinest-store -u pinest-watchdog -u caddy")
        # Through the Pi's address: lookups through 127.0.0.1 skip blocking.
        answers = [self.dns.ask(name, server=s.ip) for name in AD_NAMES]
        if any(a and a.blocked for a in answers):
            self.say("Everything answers, and ads are blocked.")
            return
        if not self.wanted_lists():
            self.say("Everything answers. Note: there are no blocklists in the settings file.")
            return
        if self.download_waits() or self.empty_lists() == list(self.wanted_lists()):
            raise InstallError("It's installed, but ads aren't blocked yet, because the blocklists couldn't be downloaded.\n"
                               "Try again in a few minutes: sudo pinest apply")
        text = "Pi-hole answers, but doesn't block known ad addresses. Is blocking paused, or is there no blocklist?"
        if self.m.state.get("pihole", {}).get("installed") and BLOCKLISTS[0] in self.wanted_lists():
            raise InstallError(text)
        self.say(f"Everything answers. Note: {text}")

    # ── Apps ──────────────────────────────────────────────────────────────

    def start_apps(self):
        """After the base has passed its checks. Whatever is wrong with an app is only a note, so it can't stop the rest."""
        for note in self.app_notes:
            self.say(f"Note: {note}")
        for app in self.apps_to_start():
            self.say(f"Starting {app.name}")
            try:
                self.start_app(app)
            except CommandError as exc:
                self.say(f"Note: {app.name} can't be started. {exc}")
                self.silent_apps.append(app.id)
        for app, _ in self.apps:
            if app.id not in self.silent_apps and not self.app_answers(app):
                self.say(f"Note: {app.name} doesn't answer. Look at: sudo journalctl -u {app.unit.removesuffix('.service')} -n 50")
                self.silent_apps.append(app.id)

    def app_answers(self, app):
        """Waits for it, but not for one that already crashed: systemd then waits a few seconds and tries again."""
        ended = []

        def look():
            if self.ask_app(f"{apps.DOORS}/{app.id}.sock") is not None:
                return True
            if self.m.run("systemctl", "is-active", app.unit)[1].strip() in ("activating", "failed"):
                ended.append(True)
            return bool(ended)
        return self.wait_for(look) and not ended

    def start_app(self, app):
        m, user, here = self.m, f"pinest-app-{app.id}", f"{apps.CODE}/{app.id}"
        if not m.run("id", "-u", user)[0]:
            m.do("useradd", "--system", "--user-group", "--no-create-home", "--home-dir", "/nonexistent", "--shell", "/usr/sbin/nologin", user)
        # What it sees as the whole system: empty, except for what its unit puts there.
        m.do("install", "-d", "-m", "0755", *(str(m.path(p)) for p in (f"{here}/root", f"{here}/root/usr", apps.DATA)))
        for name in ("bin", "lib", "lib64", "sbin"):
            m.do("ln", "-sfn", f"usr/{name}", str(m.path(f"{here}/root/{name}")))
        m.do("install", "-d", "-m", "0700", "-o", user, "-g", user, str(m.path(f"{apps.DATA}/{app.id}")))
        socket = f"pinest-door-{app.id}.socket"
        m.run("systemctl", "stop", socket, f"pinest-door-{app.id}.service")
        m.do("systemctl", "enable", "--quiet", app.unit, socket)
        m.run("systemctl", "reset-failed", app.unit, socket)
        m.do("systemctl", "restart", app.unit)
        m.do("systemctl", "start", socket)
        m.state.setdefault("apps", {})[app.id] = self.app_version(app)
        m.save()

    def stop_apps(self, files):
        """The ones whose units are among these files."""
        units = apps.units_in(files)
        if units:
            self.m.run("systemctl", "disable", "--now", *units)
            self.m.run("systemctl", "reset-failed", *units)      # or systemd keeps a crashed one in its lists
            for unit in units:
                self.m.state.get("apps", {}).pop(re.sub(r"^pinest-(app|door)-|\.\w+$", "", unit), None)
            self.m.save()

    # ── Undo ──────────────────────────────────────────────────────────────

    def undo(self, pihole=None):
        """pihole: what to do with Pi-hole instead of putting its settings back. uninstall removes it."""
        m = self.m
        if not m.state:
            raise InstallError("Nothing to undo: pinest hasn't changed anything here.")
        try:
            m.remember()      # it outlives the state
            put_back_unfinished(self)
            self.say("== Home page and dashboard")
            self.stop_apps(m.state.get("files", {}))
            for name in ("pinest-store", "pinest-dashboard", "pinest-watchdog", "pinest-home"):
                m.run("systemctl", "disable", "--now", name)
            m.state.pop("running", None)
            m.save()
            if "caddy" in m.state.get("was_off", []):      # before Pi-hole, which may want port 80 back
                m.run("systemctl", "disable", "--now", "caddy")
            self.say("== Pi-hole")
            (pihole or self.undo_pihole)()
            self.say("== The rest")
            self.undo_the_rest()
        except CommandError as exc:
            raise InstallError(str(exc)) from None

    def pihole_moved(self):
        """Is Pi-hole's page still on our port? After undo it is, if pinest installed Pi-hole."""
        return self.pihole_installed() and self.pihole_now()["webserver.port"] == pihole_settings(self.settings)["webserver.port"]

    def undo_pihole(self):
        pihole = self.m.state.get("pihole", {})
        if not self.pihole_installed() or not (pihole.get("before") or pihole.get("app_hash")):
            return
        if not self.m.added()["pihole"]:      # ours stays as it is, with its lists. Someone's own gets back what it had
            ours = [a for a in self.our_lists() if a in self.lists_now()]
            if ours:
                self.change_lists([], ours)
                self.download_lists()
        now, new = self.pihole_now(), {}
        for key, value in pihole.get("before", {}).items():
            if key == "misc.dnsmasq_lines":      # lines the owner added since then stay
                value = value or []
                value = [x for x in now[key] or [] if x not in pihole.get("lines", []) and x not in value] + value
            if value is not None and now[key] != value:
                new[key] = value
        if pihole.get("app_hash") and self.app_hash() == pihole["app_hash"]:
            new[APP_HASH] = ""
            self.m.path(APP_PASSWORD).unlink(missing_ok=True)
        if new:
            self.write_pihole(new)
        if not self.wait_for(self.dns.internet_works):
            raise InstallError("Pi-hole doesn't answer with its old settings. The rest wasn't undone yet.\n"
                               "Look at: systemctl status pihole-FTL. Then run this again.")
        del self.m.state["pihole"]
        self.m.save()

    def undo_the_rest(self):
        m = self.m
        files = m.state.get("files", {})
        login = LIGHTDM in files or CONSOLE_LOGIN in files
        if CADDYFILE in files and m.read(CADDYFILE) is not None and not m.untouched(CADDYFILE):
            # Someone added their own sites since: only take ours out.
            m.write(CADDYFILE, "".join(x for x in m.read(CADDYFILE).splitlines(True) if x.strip() != IMPORT))
            del files[CADDYFILE]
        for path in list(files):
            m.restore(path)
        m.run("systemctl", "daemon-reload")
        if self.package("caddy") and "caddy" not in m.state.get("was_off", []):
            m.run("systemctl", "restart", "caddy")
        self.leave_unbound()
        self.turn_on(list(m.state.get("units_off", [])))
        self.wifi_power_saving(True)
        text = m.read(CMDLINE)
        if m.state.get("memory") and text is not None:
            m.write(CMDLINE, " ".join(w for w in text.split() if w != MEMORY) + "\n")
        if login or m.state.get("memory"):
            self.needs_restart()
        m.forget()
