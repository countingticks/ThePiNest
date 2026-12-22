"""Removes ThePiNest and what it installed. Only what pinest added goes, and of that only what nothing else needs."""

import re
import shutil

from . import apps
from .generate import STORE_USER, USER
from .install import CADDY_SITES, CADDYFILE, IMPORT, SYSTEMD, Installer, InstallError
from .machine import CommandError

QUIET = {"DEBIAN_FRONTEND": "noninteractive"}
UNBOUND_CONF = "/etc/unbound/unbound.conf.d"
UNBOUND_OWN = ("remote-control.conf", "root-auto-trust-anchor-file.conf")      # from Debian's package
PIHOLE_UNINSTALLER = "/opt/pihole/uninstall.sh"
PIHOLE_LEFT = ("/etc/pihole", "/etc/.pihole", "/opt/pihole", "/var/log/pihole", "/run/pihole", "/usr/bin/pihole-FTL", "/usr/local/bin/pihole",
               "/etc/cron.d/pihole", "/etc/logrotate.d/pihole", f"{SYSTEMD}/pihole-FTL.service")
CADDY_LEFT = ("/var/lib/caddy", "/var/log/caddy", CADDY_SITES)
UNBOUND_LEFT = ("/var/lib/unbound", *(f"/etc/unbound/unbound_{name}" for name in ("server.key", "server.pem", "control.key", "control.pem")))
OURS = ("/var/lib/pinest-dashboard", "/var/lib/pinest-store", "/etc/pinest", "/var/lib/pinest", "/opt/pinest.new", "/opt/pinest.old",
        "/usr/local/bin/pinest.new", "/usr/local/bin/pinest", "/opt/pinest",
        "/var/log/pinest.log", "/var/log/pinest.log.1")      # the command goes last


class Uninstaller:
    STEPS = (*Installer.UNDO_STEPS, ("Programs", 3), ("ThePiNest itself", 1))

    def __init__(self, installer):
        self.i, self.m = installer, installer.m
        self.pihole = self.has_our_pihole()
        self.kept = {}      # package: why it stays

    def has_our_pihole(self):
        return self.m.added()["pihole"] and self.i.pihole_installed()

    # ── What goes ─────────────────────────────────────────────────────────

    def choose(self, pihole):
        """pihole: whether Pi-hole goes too. Looks up which packages can go, as (ours, the ones that came with them)."""
        self.pihole, self.kept = pihole and self.has_our_pihole(), {}
        ours = [p for p in self.m.added()["packages"] if self.i.package(p)]
        for package, has_own in (("caddy", self.own_sites), ("unbound", self.own_unbound_settings)):
            if package in ours and has_own():
                self.kept[package] = "it has settings of your own"
        if self.pihole and self.i.package("pihole-meta"):
            ours.append("pihole-meta")
        ours = [p for p in ours if p not in self.kept]
        while True:      # one that stays may need another one
            needed = [p for p in ours if self.removes("purge", p) - set(ours)]
            if not needed:
                break
            self.kept |= {p: "something else needs it" for p in needed}
            ours = [p for p in ours if p not in needed]
        came_along = self.nobody_needs(ours) if ours else set()
        # What an earlier try that stopped halfway still had to do.
        came_along |= {p for p in self.m.added().get("going", []) if p not in ours and p not in self.kept and self.i.package(p)}
        self.ours, self.came_along = ours, sorted(came_along)
        return self.ours, self.came_along

    def nobody_needs(self, ours):
        """What came along with ours, and has no other use now."""
        new = self.m.added().get("new")
        # Without the exact list, apt also keeps what others only suggest: it may have been here before.
        careful = [] if new is None else ["-oAPT::AutoRemove::SuggestsImportant=false"]
        orphans = self.removes("purge", "--autoremove", *careful, *ours) - self.removes("autoremove", *careful) - set(ours)
        return orphans if new is None else orphans & set(new)

    def removes(self, *what):
        """The packages apt would remove. It only pretends."""
        return set(re.findall(r"^(?:Remv|Purg) ([^\s:]+)", self.m.do("apt-get", "-s", *what), re.M))

    def own_sites(self):
        """Did someone put sites in Caddy's file besides ours?"""
        text = "".join(line for line in (self.m.read(CADDYFILE) or "").splitlines(True)
                       if line.strip() != IMPORT and not line.startswith("# pinest's sites."))
        return bool(text.strip()) and not self.i.is_package_default(CADDYFILE, "caddy", text)

    def own_unbound_settings(self):
        folder = self.m.path(UNBOUND_CONF)
        ours = self.m.state.get("files", {})
        return folder.is_dir() and any(f.name not in UNBOUND_OWN and f"{UNBOUND_CONF}/{f.name}" not in ours for f in folder.iterdir())

    # ── Doing it ──────────────────────────────────────────────────────────

    def run(self):
        packages = [*self.ours, *self.came_along]
        try:
            self.m.remember(going=packages)
            if self.m.state:
                self.i.undo(self.remove_pihole if self.pihole else None)
            elif self.pihole:
                self.i.say("== Pi-hole")
                self.remove_pihole()
            self.i.say("== Programs")
            self.remove_programs([p for p in packages if self.i.package(p)])
            self.i.say("== ThePiNest itself")
            self.remove_itself()
        except CommandError as exc:
            raise InstallError(str(exc)) from None

    def remove_pihole(self):
        """With its own uninstaller, and then what that leaves."""
        self.i.say("Removing Pi-hole")
        if self.m.path(PIHOLE_UNINSTALLER).exists():
            self.m.run("bash", PIHOLE_UNINSTALLER, timeout=600, env=QUIET, answers="y\ny\n")
        self.m.run("systemctl", "disable", "--now", "pihole-FTL")
        for path in PIHOLE_LEFT:
            self.remove(path)
        for folder in ("/var/www/html", "/var/www"):
            self.remove_if_empty(folder)
        self.remove_user("pihole")
        self.m.run("systemctl", "daemon-reload")
        self.m.state.pop("pihole", None)
        if self.m.state:
            self.m.save()

    def remove_programs(self, packages):
        if packages:
            self.i.say(f"Removing {len(packages)} packages")
            # Waits a bit when the system is installing updates.
            self.m.do("apt-get", "purge", "-y", "-q", "-oDPkg::Lock::Timeout=300", *packages, timeout=1800, env=QUIET)
        for name, left in (("caddy", CADDY_LEFT), ("unbound", UNBOUND_LEFT)):
            if name in self.m.added()["packages"] and name not in self.kept:
                for path in left:
                    self.remove(path)
                for folder in (UNBOUND_CONF, "/etc/unbound") if name == "unbound" else ("/etc/caddy",):
                    self.remove_if_empty(folder)
                self.remove_user(name)

    def remove_itself(self):
        for name in {*apps.folders(self.m, apps.CODE), *apps.folders(self.m, apps.DATA)}:
            apps.delete(self.m, name, data=True)
        for folder in (apps.CODE, apps.DATA):
            self.remove(folder)
        if self.m.run("getent", "group", apps.GROUP)[0]:
            self.m.run("groupdel", apps.GROUP)
        self.remove_user(USER)
        self.remove_user(STORE_USER)
        for path in OURS:
            self.remove(path)

    def remove(self, path):
        target = self.m.path(path)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)

    def remove_if_empty(self, path):
        folder = self.m.path(path)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()

    def remove_user(self, name):
        if self.m.run("id", "-u", name)[0]:
            self.m.run("userdel", name)      # takes the group of the same name with it
