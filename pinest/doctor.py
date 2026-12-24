"""pinest doctor: tests every part and says what to do about each problem. It changes nothing.

The report can be shared: it has home network addresses in it, but no passwords, MAC addresses or names anyone looked up.
"""

import shutil

from . import VERSION, apps, backup, network, pihole, update
from .generate import PASSWORDS, PROVIDERS
from .install import AD_NAMES, AGAIN, NEEDS_SUDO, RESTART

OK, NOTE, PROBLEM = "ok", "note", "problem"


class Doctor:
    def __init__(self, installer, newest=lambda: update.newest(timeout=5)):
        self.i, self.m, self.s = installer, installer.m, installer.settings
        self.dns, self.http = installer.dns, installer.http
        self.newest = newest
        self.found = []

    def add(self, level, what, fix=""):
        self.found.append((level, what, fix))

    def run(self):
        """[(level, what, fix)], in the order in which things depend on each other."""
        self.address()
        services = self.services()
        self.lookups(services)
        self.pages(services)
        self.router()
        self.the_rest()
        return self.found

    def address(self):
        s, cards = self.s, network.cards(self.m)
        here = {c.name: c.ip for c in cards}
        if here.get(s.interface) == s.ip:
            self.add(OK, f"The Pi is {s.ip} on {s.interface}")
            router = next(c.router for c in cards if c.name == s.interface)
            if router != s.router:
                self.add(NOTE, f"The router is {router}, and the settings say {s.router}. Is it a new one?",
                         "Run: sudo pinest setup. A new router also needs the changes from: pinest router")
        elif s.ip in here.values():
            name = next(n for n, ip in here.items() if ip == s.ip)
            self.add(PROBLEM, f"The Pi is {s.ip} on {name}, and the settings say {s.interface}", "Run: sudo pinest setup")
        elif cards:
            self.add(PROBLEM, f"The Pi's address is {cards[0].ip} on {cards[0].name}, and the settings say {s.ip} on {s.interface}",
                     f"To get {s.ip} back, reserve it in the router (see: pinest router) and restart the Pi. "
                     "To keep the new address, run: sudo pinest setup. Then change the router too")
        else:
            self.add(PROBLEM, "The Pi has no connection to the router", "Check the cable, or the Wi-Fi name and password")

    def services(self):
        """The units that run."""
        units = [(p["name"], p["unit"].removesuffix(".service")) for p in self.i.parts] + [("Watchdog", "pinest-watchdog")]
        off = [(name, unit) for name, unit in units if not self.i.active(unit)]
        if not off:
            self.add(OK, "All services run")
        for name, unit in off:
            self.add(PROBLEM, f"{name} doesn't run", f"Run: sudo systemctl restart {unit}. If it stops again: sudo journalctl -u {unit} -n 50")
        return {unit for _, unit in units} - {unit for _, unit in off}

    def lookups(self, services):
        s = self.s
        if "pihole-FTL" not in services:
            return      # already said, and everything below would fail because of it
        if self.dns.internet_works(server=s.ip):
            self.add(OK, "Pi-hole finds names on the internet")
        else:
            self.no_internet_names(services)
        answer = self.dns.ask(s.domain, server=s.ip)
        if answer and answer.addresses == [s.ip]:
            self.add(OK, f"{s.domain} leads to the Pi")
        else:
            self.add(PROBLEM, f"Pi-hole doesn't lead {s.domain} to the Pi", "Run: sudo pinest apply")
        # Through the Pi's address: lookups through 127.0.0.1 skip blocking.
        if any(a and a.blocked for a in (self.dns.ask(name, server=s.ip) for name in AD_NAMES)):
            self.add(OK, "Ads are blocked")
        elif not s.blocklists:
            self.add(NOTE, "There are no blocklists in the settings file, so ads aren't blocked",
                     "Add one under [dns] in /etc/pinest/pinest.toml. Then: sudo pinest apply")
        else:
            self.add(PROBLEM, "Known ad addresses aren't blocked",
                     "If blocking is paused, turn it on: sudo pihole enable. Otherwise update the blocklists: sudo pihole -g")

    def no_internet_names(self, services):
        s = self.s
        addresses = [a for name in s.providers for a in PROVIDERS[name][0]]
        if not any(self.dns.reachable(a, 443) for a in addresses):
            self.add(PROBLEM, "The Pi can't reach the internet", "Check whether other devices can. If not, restart the router")
        elif not s.encrypted:
            self.add(PROBLEM, "The internet works, but Pi-hole gets no answers", "Run: sudo pinest apply")
        elif not any(self.dns.reachable(a, 853) for a in addresses):
            self.add(PROBLEM, "The internet provider or the router blocks encrypted DNS",
                     "Run sudo pinest setup again. It offers to go on without encryption")
        elif "unbound" in services and self.dns.internet_works(port=5335):
            self.add(PROBLEM, "Unbound gets answers, but Pi-hole doesn't", "Run: sudo pinest apply")
        else:
            self.add(PROBLEM, "Unbound gets no answers", "Run: sudo systemctl restart unbound. If that doesn't help: sudo journalctl -u unbound -n 50")

    def pages(self, services):
        if "caddy" not in services:
            return
        silent = [part for part in self.i.parts if "web" in part and "app" not in part and part["unit"].removesuffix(".service") in services
                  and self.http(f"http://127.0.0.1{self.path(part)}", self.i.host(part)) != 200]
        for part in silent:
            unit = part["unit"].removesuffix(".service")
            self.add(PROBLEM, f"{self.i.address(part)} doesn't answer", f"Run: sudo systemctl restart {unit} caddy")
        if not silent:
            self.add(OK, "The pages answer")
        for note in self.i.app_notes:
            self.add(NOTE, note)
        for app, _ in self.i.apps:
            unit = app.unit.removesuffix(".service")
            # Only root and our own services get in there. Without sudo it just isn't tested.
            if unit in services and self.m.is_root() and self.i.ask_app(f"{apps.DOORS}/{app.id}.sock") is None:
                self.add(PROBLEM, f"The app {app.name} doesn't answer", f"Run: sudo systemctl restart {unit}. If that doesn't help: sudo journalctl -u {unit} -n 50")

    @staticmethod
    def path(part):
        return {"pihole": "/admin/login", "home": "/api/services", "dashboard": "/api/dashboard/status", "apps": "/api/apps"}[part["id"]]

    def router(self):
        s = self.s
        given = network.handed_out_dns(self.m, s.interface)
        if given is None:
            self.add(NOTE, "Can't see here which DNS servers the router gives to devices", "Compare with: pinest router")
            return
        four, six = given
        if not four:
            self.add(NOTE, "The router gives the Pi no DNS servers", "Compare with: pinest router")
        elif s.ip not in four:
            self.add(PROBLEM, "The router doesn't send devices to the Pi yet, so they see ads",
                     "Do the second step of: pinest router. If you've just done it, restart the Pi first")
        elif four[0] != s.ip:
            self.add(NOTE, "The Pi is only the router's second choice for DNS", "Make it the primary one, see: pinest router")
        elif len(four) == 1:
            self.add(NOTE, "There's no second DNS server, so the internet stops when the Pi is off",
                     "Add one, see: pinest router")
        else:
            self.add(OK, "The router sends devices to the Pi")
        if six:
            self.add(NOTE, "The router also gives out a DNS server over IPv6. Devices that use it skip the Pi and see ads",
                     "Turn that off in the router, see IPv6 in /opt/pinest/docs/router.md")

    def the_rest(self):
        free = shutil.disk_usage(self.m.root).free / 1024**3
        if free < 1:
            self.add(PROBLEM, f"The disk is almost full: {free:.1f} GB left", "Delete what you don't need, or run: sudo apt clean")
        plan = self.i.plan()
        for step in plan:
            if step.startswith(AGAIN):
                self.add(NOTE, f"Pi-hole found nothing to block in the list{step.removeprefix(AGAIN)}",
                         "Is the address right? It's in /etc/pinest/pinest.toml. To try it again: sudo pinest apply")
        waiting = [s for s in plan if s != NEEDS_SUDO and not s.startswith(AGAIN)]
        if waiting:
            self.add(NOTE, f"The Pi isn't as the settings file says ({len(waiting)} differences)",
                     "See them with: sudo pinest apply --check. Then: sudo pinest apply")
        try:
            if self.s.dashboard and self.m.read(f"{PASSWORDS}/password") is None:
                self.add(NOTE, "The dashboard has no password yet, so nobody can sign in", "Run: sudo pinest password admin")
        except PermissionError:
            pass      # only root can see that
        if self.m.path(RESTART).exists():
            self.add(NOTE, "The Pi still has to be restarted, for settings or updates that need it", "Run: sudo reboot")
        if self.m.path("/run/sshwarn").exists():      # Raspberry Pi OS looks when it starts
            self.add(NOTE, "The user pi had the default password when the Pi started, and anyone on your network can use it over SSH",
                     "Sign in as pi and choose another one with: passwd")
        restoring = backup.unfinished(self.m)
        if restoring:
            self.add(PROBLEM, "Restoring a backup was interrupted", f"To finish it: sudo pinest restore {restoring['file']}")
        self.pihole_versions()
        self.own_version()

    def pihole_versions(self):
        """Pi-hole looks for new versions every day and writes down what it finds."""
        if pihole.unfinished(self.m):
            self.add(PROBLEM, "An update of Pi-hole was interrupted", "To put the version before back and try again: sudo pinest update pihole")
        _, new = pihole.versions(self.m.read(pihole.VERSIONS))
        if new:
            self.add(NOTE, f"There's a new version of Pi-hole: {pihole.in_words(new)}", "To update it: sudo pinest update pihole" + (", or the button on the apps page" if self.s.dashboard else ""))

    def own_version(self):
        self.add(OK, f"This is ThePiNest {VERSION}")
        newest = self.newest()      # None when GitHub can't be asked, and whether the internet works is already said
        if newest and update.is_newer(newest):
            self.add(NOTE, f"There's a new version of ThePiNest: {newest}", "To update it: sudo pinest update")


def report(found):
    marks = {OK: "ok     ", NOTE: "note   ", PROBLEM: "PROBLEM"}
    lines = []
    for level, what, fix in found:
        lines.append(f"{marks[level]}  {what}")
        if fix:
            lines.append(f"         {fix}")
    problems = sum(level == PROBLEM for level, _, _ in found)
    notes = sum(level == NOTE for level, _, _ in found)
    if problems:
        end = f"{problems} problem{'s' if problems > 1 else ''} to solve. Start with the first one: it may cause the others."
    else:
        end = "Everything works." + (" The notes above are worth a look." if notes else "")
    return "\n".join([*lines, "", end])
