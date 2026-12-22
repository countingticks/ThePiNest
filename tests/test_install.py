"""The installer on a made-up Pi: a folder for its files, and commands that only pretend."""

import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import tomllib
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

from pinest.dns import Answer
from pinest.generate import PASSWORDS
from pinest.install import AGAIN, APP_PASSWORD, CADDYFILE, CMDLINE, GRAVITY, IMPORT, PIHOLE_CLI, PIHOLE_TOML, RESTART, UNUSED, Installer, InstallError
from pinest.machine import ADDED, STATE, CommandError, Machine
from pinest.parts import ROOT
from pinest.settings import BLOCKLISTS, Settings

HOME = Settings(ip="10.20.30.40", interface="eth0", router="10.20.30.1", domain="nest.example.com")
CADDY_DEFAULT = ":80 {\n\troot * /usr/share/caddy\n\tfile_server\n}\n"
BOOT = "console=tty1 root=PARTUUID=1234 rootwait\n"


class FakePi(Machine):
    def __init__(self, root):
        super().__init__(root)
        self.packages, self.running, self.enabled = set(), set(), set(UNUSED)
        self.masked, self.users, self.commands = set(), set(), []
        self.ports, self.fail, self.blocklist = "", None, False
        for path, text in {"/etc/os-release": 'ID=debian\nVERSION_ID="13"\nPRETTY_NAME="Debian 13"\n',
                           "/proc/device-tree/model": "Raspberry Pi 5 Model B\0", CMDLINE: BOOT}.items():
            self.write(path, text)

    def is_root(self):
        return True

    def has(self, command):
        return False

    def run(self, *args, timeout=60, env=None, answers=""):
        self.commands.append(" ".join(args))
        if self.fail and re.search(self.fail, self.commands[-1]):
            return False, "it failed"
        done = getattr(self, "run_" + re.sub(r"\W", "_", Path(args[0]).name), lambda *a: "")(*args[1:])
        return (done, "") if isinstance(done, bool) else (True, done)

    def run_ip(self, *args):
        if "route" in args:
            return json.dumps([{"dst": "default", "gateway": "10.20.30.1", "dev": "eth0"}])
        if "link" in args:
            return json.dumps([{"ifname": "lo"}, {"ifname": "eth0", "address": "02:00:00:00:00:01"}])
        return json.dumps([{"ifname": "lo", "addr_info": [{"local": "127.0.0.1"}]},
                           {"ifname": "eth0", "addr_info": [{"local": "10.20.30.40"}]}])

    def run_ss(self, *_):
        return self.ports

    def run_dpkg_query(self, _, wanted, name=None):
        if name is None:
            return "".join(f"{p} ii \n" for p in self.packages)
        if "Conffiles" in wanted:
            return f" {CADDYFILE} {hashlib.md5(CADDY_DEFAULT.encode()).hexdigest()}\n"
        return "install ok installed" if name in self.packages else False

    # What Debian's packages need, here: package: what came with it.
    along, needs = {"caddy": {"libnss3-tools"}, "pihole-meta": {"jq", "dialog"}}, {}

    def run_apt_get(self, *args):
        pretend = "-s" in args
        what, *args = [a for a in args if a != "-s"]
        if what in ("purge", "autoremove"):
            named = {a for a in args if not a.startswith("-")}
            gone = named | {p for p, needed in self.needs.items() if p in self.packages and needed & named}
            if "--autoremove" in args:
                gone |= {x for p in named for x in self.along.get(p, ())} & self.packages
            if not pretend:
                assert gone == named, "apt would remove more than was shown"
                self.packages -= gone
                if "caddy" in gone:
                    self.path(CADDYFILE).unlink()
            return "".join(f"Purg {p} [1.0]\n" for p in gone)
        if what == "install":
            new = {a for a in args if not a.startswith("-")} - self.packages
            self.packages |= new | {x for p in new for x in self.along.get(p, ())}
            self.running |= new & {"caddy", "unbound"}
            if "caddy" in new:
                self.write(CADDYFILE, CADDY_DEFAULT)
        return ""

    def run_systemctl(self, *args):
        what, *units = [a for a in args if not a.startswith("-")]
        units = [u.removesuffix(".service") if u not in UNUSED else u for u in units]
        if what == "is-active":
            return units[0] in self.running
        if what == "is-enabled":
            return ("enabled" if units[0] in self.enabled else "disabled")
        if what in ("start", "restart") or (what == "enable" and "--now" in args):
            self.running |= set(units)
        if what == "enable":
            self.enabled |= set(units)
        if what == "disable":
            self.enabled -= set(units)
            self.running -= set(units) if "--now" in args else set()
        if what == "stop":
            self.running -= set(units)
        if what == "mask":
            self.masked |= set(units)
        if what == "unmask":
            self.masked -= set(units)
        return ""

    def run_id(self, _, user):
        return user in self.users

    def run_userdel(self, user):
        self.users.discard(user)
        return ""

    def run_useradd(self, *args):
        self.users.add(args[-1])
        return ""

    def run_cp(self, *args):
        source, target = args[-2:]
        shutil.copytree(source, target, dirs_exist_ok=True)
        return ""

    def run_install(self, *args):
        for path in args[args.index("0700" if "0700" in args else "-m") + 1:]:
            if str(self.root) in path:
                Path(path).mkdir(parents=True, exist_ok=True)
        return ""

    def run_bash(self, script, *args):
        if script == "/opt/pihole/uninstall.sh":
            self.path("/usr/bin/pihole-FTL").unlink()
            self.packages.discard("pihole-meta")
            self.running.discard("pihole-FTL")
            return ""
        assert args == ("--unattended",) and self.read(PIHOLE_TOML), "Pi-hole's installer would ask questions"
        self.write("/usr/bin/pihole-FTL", "")
        self.write(PIHOLE_CLI, "cli")
        self.write("/opt/pihole/uninstall.sh", "")
        self.packages |= {"pihole-meta", "jq", "dialog"}
        self.running.add("pihole-FTL")
        self.lists()
        return ""

    def lists(self, sql="SELECT address FROM adlist ORDER BY address", *values):
        """Pi-hole's lists. Its own, not ours, so changes here are the owner's."""
        self.path(GRAVITY).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path(GRAVITY))) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS adlist (address TEXT, type INTEGER DEFAULT 0, number INTEGER DEFAULT 0)")
            return [row[0] for row in db.execute(sql, values)]

    def run_pihole(self, what, *_):
        if what == "-g":
            self.lists("UPDATE adlist SET number = 5 WHERE address NOT LIKE '%broken%'")
            self.blocklist = BLOCKLISTS[0] in self.lists()
        return ""

    def run_pihole_FTL(self, _, key, value):
        data = self.pihole()
        *sections, name = key.split(".")
        table = data
        for section in sections:
            table = table.setdefault(section, {})
        try:
            table[name] = json.loads(value)
        except ValueError:
            table[name] = value
        self.write(PIHOLE_TOML, self.toml(data))
        return ""

    def toml(self, table, name=""):
        lines = [f"{k} = {json.dumps(v)}\n" for k, v in table.items() if not isinstance(v, dict)]
        inner = [self.toml(v, f"{name}.{k}".strip(".")) for k, v in table.items() if isinstance(v, dict)]
        return (f"[{name}]\n" if name else "") + "".join(lines + inner)

    def pihole_api(self, method, path, body=None, sid=None):
        if (method, path) == ("POST", "/auth"):
            return {"session": {"valid": True, "sid": "s1"}} if body == {"password": "cli"} else None
        if sid == "s1" and (method, path) == ("POST", "/lists?type=block"):
            for address in body["address"]:
                self.lists("INSERT INTO adlist (address) VALUES (?)", address)
        if sid == "s1" and method == "DELETE" and path.startswith("/lists/"):
            assert path.endswith("?type=block")
            self.lists("DELETE FROM adlist WHERE address = ?", unquote(path[7:].partition("?")[0]))
        if (method, path) == ("GET", "/auth/app") and sid == "s1":
            return {"app": {"password": "app-password", "hash": "$BALLOON-SHA256$app"}}
        return None

    def pihole(self):
        return tomllib.loads(self.read(PIHOLE_TOML) or "")

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


class FakeDns:
    """Answers the way the made-up Pi-hole is set up."""
    def __init__(self, pi):
        self.pi, self.unbound_works, self.broken_with = pi, True, None

    def internet_works(self, server="127.0.0.1", port=53):
        if port == 5335:
            return self.unbound_works
        upstreams = self.pi.pihole().get("dns", {}).get("upstreams", [])
        return bool(upstreams) and self.broken_with not in upstreams

    def ask(self, name, kind="A", server="127.0.0.1", port=53):
        if name.endswith("doubleclick.net") and self.pi.blocklist:
            return Answer("NOERROR", ["0.0.0.0"])
        for line in self.pi.pihole().get("misc", {}).get("dnsmasq_lines", []):
            what, domain, *ip = line.strip("/").split("/")
            if what == "address=" and name == domain:
                return Answer("NOERROR", ip if kind == "A" else [])
        return Answer("NXDOMAIN", [])


class PiTest(unittest.TestCase):
    def setUp(self):
        slow = mock.patch("os.fsync")      # waits for the disk, which only matters on a real Pi
        slow.start()
        self.addCleanup(slow.stop)
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.pi = FakePi(self.folder / "pi")
        self.dns = FakeDns(self.pi)
        # The parts without their built pages, which a fresh checkout doesn't have.
        self.root = self.folder / "release"
        shutil.copytree(ROOT / "base", self.root / "base", ignore=shutil.ignore_patterns("node_modules", "dist", "src", "__pycache__"))
        for page in ("home", "dashboard", "apps"):
            (self.root / f"base/{page}/web/dist").mkdir(parents=True, exist_ok=True)
            (self.root / f"base/{page}/web/dist/index.html").write_text("page")

    def ask_app(self, door):
        """An app answers when it runs, unless its program says broken."""
        name = Path(door).stem
        code = self.pi.read(f"/opt/pinest-apps/{name}/app/server/server.py") or ""
        return 404 if f"pinest-app-{name}" in self.pi.running and "broken" not in code else None

    def installer(self, settings=HOME):
        self.pi._state = None      # as in a new run
        made = Installer(self.pi, settings, root=self.root, say=lambda *_: None)
        made.dns, made.http, made.sleep = self.dns, getattr(self, "http", lambda url, host=None: 200), lambda _: None
        made.pihole_api = self.pi.pihole_api
        made.ask_app = self.ask_app
        return made

    def existing_pihole(self, **more):
        self.pi.write("/usr/bin/pihole-FTL", "")
        self.pi.write(PIHOLE_CLI, "cli")
        self.pi.running.add("pihole-FTL")
        self.pi.write(PIHOLE_TOML, '[dns]\nupstreams = ["8.8.8.8"]\nignoreLocalhost = false\n'
                                   '[misc]\ndnsmasq_lines = ["address=/nas.lan/10.20.30.9"]\n[webserver]\nport = "80o"\n'
                                   '[webserver.api]\napp_pwhash = ""\n')


class InstallTest(PiTest):
    def test_the_dashboard_gets_an_app_password(self):
        self.pi.fail = "chgrp"      # the last command of that step
        with self.assertRaises(InstallError):
            self.installer().apply()
        self.pi.path(APP_PASSWORD).unlink()
        self.pi.fail = None
        self.assertIn("Let the dashboard read Pi-hole's numbers", self.installer().plan())
        self.installer().apply()
        self.assertEqual(self.pi.read(APP_PASSWORD), "app-password\n")
        self.assertEqual(self.pi.pihole()["webserver"]["api"]["app_pwhash"], "$BALLOON-SHA256$app")
        self.assertNotIn("app-password", " ".join(self.pi.commands))      # others can see commands
        self.installer().undo()
        self.assertEqual(self.pi.pihole()["webserver"]["api"]["app_pwhash"], "")
        self.assertIsNone(self.pi.read(APP_PASSWORD))

    def test_the_api_of_pihole_starts_a_bit_later(self):
        installer, silent = self.installer(), [None] * 3
        installer.pihole_api = lambda *a, **k: silent.pop() if silent else self.pi.pihole_api(*a, **k)
        installer.apply()
        self.assertEqual(self.pi.lists(), list(BLOCKLISTS))

    def test_the_dashboard_may_change_its_password_file(self):
        self.pi.write(f"{PASSWORDS}/password", "hash")
        self.installer().apply()
        self.assertIn(f"chown pinest:pinest {self.pi.path(PASSWORDS + '/password')}", self.pi.commands)

    def test_an_app_password_of_something_else_stays(self):
        self.existing_pihole()
        self.pi.run_pihole_FTL("--config", "webserver.api.app_pwhash", "$other")
        self.installer().apply()
        self.assertIsNone(self.pi.read(APP_PASSWORD))
        self.installer().undo()
        self.assertEqual(self.pi.pihole()["webserver"]["api"]["app_pwhash"], "$other")

    def test_fresh_install_then_nothing_left_to_do(self):
        self.assertIn("Install Pi-hole", " ".join(self.installer().plan()))
        self.installer().apply()
        self.assertEqual(self.pi.pihole()["dns"]["upstreams"], ["127.0.0.1#5335"])
        self.assertTrue({"pinest-home", "pinest-dashboard", "pinest-watchdog", "caddy", "unbound"} <= self.pi.running)
        self.assertEqual(self.pi.read(CADDYFILE).splitlines()[-1], IMPORT)
        self.assertNotIn("file_server", self.pi.read(CADDYFILE))     # Caddy's welcome page is gone
        self.assertTrue(self.pi.blocklist)
        self.assertEqual(self.pi.masked, {"rpcbind.socket", "rpcbind.service"})
        self.assertEqual(self.pi.read(CMDLINE), BOOT.rstrip() + " cgroup_enable=memory\n")
        self.assertEqual(self.installer().plan(), [])

        self.pi.commands.clear()
        before = self.pi.snapshot()
        self.installer().apply()
        self.assertEqual([c for c in self.pi.commands if re.search(r"restart|reload|apt-get|--config|disable", c)], [])
        self.assertEqual(self.pi.snapshot(), before)

    def test_unbound_config_is_there_before_the_package(self):
        self.pi.run_apt_get = lambda what, *a: self.assertIsNotNone(self.pi.read("/etc/unbound/unbound.conf.d/pinest.conf")) or ""
        self.pi.fail = "unbound-checkconf"
        with self.assertRaises(InstallError):
            self.installer().apply()

    def test_looking_changes_nothing(self):
        before = self.pi.snapshot()
        self.installer().plan()
        self.assertEqual(self.pi.snapshot(), before)

    def test_undo_after_a_fresh_install(self):
        self.installer().apply()
        self.installer().undo()
        self.assertFalse({"pinest-home", "pinest-dashboard", "pinest-watchdog", "unbound"} & self.pi.running)
        self.assertEqual(self.pi.pihole()["dns"]["upstreams"], ["1.1.1.1", "1.0.0.1", "9.9.9.10", "149.112.112.10"])
        self.assertEqual(self.pi.pihole()["misc"]["dnsmasq_lines"], [])
        self.assertEqual(self.pi.read(CADDYFILE), CADDY_DEFAULT)
        self.assertEqual(self.pi.read(CMDLINE), BOOT)
        self.assertEqual(self.pi.masked, set())
        self.assertTrue(set(UNUSED) <= self.pi.enabled)
        self.assertIsNone(self.pi.read(STATE))
        self.assertFalse([p for p in self.pi.snapshot() if "pinest" in p and "pihole-password" not in p and not ADDED.endswith(Path(p).name)])
        with self.assertRaisesRegex(InstallError, "Nothing to undo"):
            self.installer().undo()

    def test_an_existing_pihole_keeps_what_its_owner_set(self):
        self.existing_pihole()
        original = self.pi.pihole()
        self.installer().apply()
        self.assertEqual(self.pi.pihole()["misc"]["dnsmasq_lines"][0], "address=/nas.lan/10.20.30.9")
        self.assertEqual(self.pi.pihole()["webserver"]["port"], "8081o,[::]:8081o")
        self.assertFalse([c for c in self.pi.commands if c.startswith("bash") or "setpassword" in c or "addadlist" in c])
        self.installer().undo()
        self.assertEqual(self.pi.pihole(), original)

    def test_undo_leaves_programs_on_or_off_as_they_were(self):
        for on in (set(), {"caddy", "unbound"}):
            with self.subTest(on=on):
                self.setUp()
                self.existing_pihole()
                self.pi.packages |= {"caddy", "unbound"}
                self.pi.running |= on
                self.installer().apply()
                self.installer().apply()
                self.assertTrue({"caddy", "unbound"} <= self.pi.running)
                self.pi.commands.clear()
                self.installer().undo()
                self.assertEqual({"caddy", "unbound"} & self.pi.running, on)
        # Caddy lets go of port 80 before Pi-hole starts on it again.
        self.setUp()
        self.existing_pihole()
        self.installer().apply()
        self.pi.commands.clear()
        self.installer().undo()
        order = [c for c in self.pi.commands if c in ("systemctl disable --now caddy", "systemctl start pihole-FTL")]
        self.assertEqual(order, ["systemctl disable --now caddy", "systemctl start pihole-FTL"])

    def test_a_line_added_to_pihole_later_survives_undo(self):
        self.existing_pihole()
        self.installer().apply()
        lines = self.pi.pihole()["misc"]["dnsmasq_lines"] + ["address=/new.lan/10.20.30.8"]
        self.pi.run_pihole_FTL("--config", "misc.dnsmasq_lines", json.dumps(lines))
        self.assertEqual(self.installer().plan(), [])
        self.installer().undo()
        self.assertEqual(sorted(self.pi.pihole()["misc"]["dnsmasq_lines"]),
                         ["address=/nas.lan/10.20.30.9", "address=/new.lan/10.20.30.8"])

    def test_pihole_is_not_touched_when_unbound_gets_no_answers(self):
        self.existing_pihole()
        original = self.pi.pihole()
        self.dns.unbound_works = False
        with self.assertRaisesRegex(InstallError, "encrypted = false"):
            self.installer().apply()
        self.assertEqual(self.pi.pihole(), original)

    def test_pihole_goes_back_when_it_stops_answering(self):
        self.existing_pihole()
        original = self.pi.pihole()
        self.dns.broken_with = "127.0.0.1#5335"
        with self.assertRaisesRegex(InstallError, "old settings are back. It works as before"):
            self.installer().apply()
        self.assertEqual(self.pi.pihole(), original)

    def test_a_new_domain_replaces_the_old_one(self):
        self.installer().apply()
        self.installer(replace(HOME, domain="other.internal")).apply()
        self.assertEqual(self.pi.pihole()["misc"]["dnsmasq_lines"],
                         ["address=/other.internal/10.20.30.40", "local=/other.internal/"])
        self.assertNotIn("nest.example.com", self.pi.read("/etc/caddy/pinest/home.caddy"))

    def test_turning_things_off_later(self):
        self.installer().apply()
        less = replace(HOME, dashboard=False, encrypted=False, disable_unused=False)
        self.assertIn("Put back /etc/caddy/pinest/dashboard.caddy", self.installer(less).plan())
        self.installer(less).apply()
        self.assertFalse({"pinest-dashboard", "unbound"} & self.pi.running)
        self.assertIn("pinest-watchdog", self.pi.running)
        self.assertIsNone(self.pi.read("/etc/caddy/pinest/dashboard.caddy"))
        self.assertIsNone(self.pi.read("/etc/unbound/unbound.conf.d/pinest.conf"))
        self.assertEqual(self.pi.masked, set())
        self.assertEqual(self.installer(less).plan(), [])

    def test_own_caddy_sites_stay(self):
        self.pi.packages.add("caddy")
        self.pi.write(CADDYFILE, "http://mine {\n\trespond hi\n}\n")
        self.installer().apply()
        self.assertTrue(self.pi.read(CADDYFILE).startswith("http://mine {"))
        self.pi.write(CADDYFILE, self.pi.read(CADDYFILE) + "http://later {\n}\n")
        self.installer().apply()
        self.installer().undo()
        self.assertIn("http://later", self.pi.read(CADDYFILE))
        self.assertIn("http://mine", self.pi.read(CADDYFILE))
        self.assertNotIn(IMPORT, self.pi.read(CADDYFILE))

    def test_a_site_caddy_refuses_never_reaches_it(self):
        self.pi.packages.add("caddy")
        self.pi.write(CADDYFILE, "http://mine {\n}\n")
        self.pi.fail = "caddy validate"
        with self.assertRaisesRegex(InstallError, "doesn't accept"):
            self.installer().apply()
        self.assertEqual(self.pi.read(CADDYFILE), "http://mine {\n}\n")

    def test_a_new_version_restarts_only_what_changed(self):
        self.installer().apply()
        with open(self.root / "base/home/server/server.py", "a", encoding="utf-8") as f:
            f.write("# new\n")
        self.assertEqual(self.installer().plan(), ["Start or restart pinest-home"])

    def test_it_can_go_on_after_stopping_halfway(self):
        self.pi.fail = "useradd"
        with self.assertRaises(InstallError):
            self.installer().apply()
        self.pi.fail = None
        self.installer().apply()
        self.assertEqual(self.installer().plan(), [])
        self.installer().undo()
        self.assertEqual(self.pi.read(CADDYFILE), CADDY_DEFAULT)

    def test_reasons_not_to_start(self):
        listening = 'tcp LISTEN 0 511 0.0.0.0:{} 0.0.0.0:* users:(("{}",pid=7,fd=3))\n'
        for change, message in (
            (lambda: self.pi.write("/etc/os-release", 'ID=ubuntu\nVERSION_ID="24.04"\n'), "Debian 13"),
            (lambda: self.pi.write("/proc/device-tree/model", "Other board"), "isn't a Raspberry Pi"),
            (lambda: setattr(self.pi, "ports", listening.format(80, "nginx")), "Port 80 is already used by nginx"),
            (lambda: setattr(self.pi, "ports", listening.format(9000, "python3")), "Port 9000 is already used by python3"),
            (lambda: (self.root / "base/home/web/dist/index.html").unlink(), "home page isn't built"),
        ):
            with self.subTest(message):
                self.setUp()
                change()
                before = self.pi.snapshot()
                with self.assertRaisesRegex(InstallError, message):
                    self.installer().apply()
                self.assertEqual(self.pi.snapshot(), before)
        self.setUp()
        with self.assertRaisesRegex(InstallError, "this Pi has 10.20.30.40"):
            self.installer(replace(HOME, ip="10.20.30.41")).apply()
        self.pi.ports = listening.format(80, "pihole-FTL") + listening.format(53, "pihole-FTL")
        self.assertEqual(self.installer().problems(), [])

    def test_pihole_changes_while_stopped_and_always_starts_again(self):
        self.existing_pihole()
        self.pi.commands.clear()
        self.installer().write_pihole({"dns.ignoreLocalhost": True})
        self.assertEqual(self.pi.commands, ["systemctl stop pihole-FTL", "pihole-FTL --config dns.ignoreLocalhost true",
                                            "systemctl start pihole-FTL"])
        self.pi.fail = "--config"
        with self.assertRaises(CommandError):
            self.installer().write_pihole({"dns.ignoreLocalhost": False})
        self.assertIn("pihole-FTL", self.pi.running)



MINE, OTHER = "https://example.com/mine.txt", "https://example.com/other.txt"


class BlocklistTest(PiTest):
    def apply(self, *lists):
        installer = self.installer(replace(HOME, blocklists=lists))
        said = []
        installer.say = said.append
        installer.apply()
        self.assertEqual(self.installer(replace(HOME, blocklists=lists)).plan(), [f"{AGAIN} {a}" for a in lists if "broken" in a])
        return "\n".join(said)

    def test_from_the_settings_and_back(self):
        self.apply(*BLOCKLISTS, MINE)
        self.assertEqual(self.pi.lists(), sorted([*BLOCKLISTS, MINE]))
        self.assertEqual(self.installer(replace(HOME, blocklists=(MINE, OTHER))).plan(),
                         [f"Add the blocklist {OTHER}", f"Remove the blocklist {BLOCKLISTS[0]}"])
        self.apply(MINE, OTHER)
        self.assertEqual(self.pi.lists(), [MINE, OTHER])

    def test_lists_from_the_page_stay(self):
        self.apply(*BLOCKLISTS)
        self.pi.lists("INSERT INTO adlist (address, number) VALUES (?, 5)", OTHER)
        self.apply(MINE)
        self.assertEqual(self.pi.lists(), [MINE, OTHER])

    def test_no_lists_at_all(self):
        self.assertIn("no blocklists", self.apply())
        self.assertEqual(self.pi.lists(), [])

    def test_a_wrong_address_is_told(self):
        self.assertIn("Is the address right? https://example.com/broken", self.apply(*BLOCKLISTS, "https://example.com/broken"))

    def test_someones_own_pihole(self):
        self.existing_pihole()
        self.pi.lists("INSERT INTO adlist (address, number) VALUES (?, 5)", OTHER)
        self.apply(*BLOCKLISTS)
        self.assertEqual(self.pi.lists(), [OTHER], "it doesn't get the default one")
        self.apply(*BLOCKLISTS, MINE)
        self.assertIn(MINE, self.pi.lists())
        self.installer().undo()
        self.assertEqual(self.pi.lists(), [OTHER])

    def test_our_own_pihole_keeps_them_after_undo(self):
        self.apply(*BLOCKLISTS, MINE)
        self.installer().undo()
        self.assertIn(MINE, self.pi.lists())
        self.apply(*BLOCKLISTS)      # and they're still known as ours
        self.assertEqual(self.pi.lists(), list(BLOCKLISTS))

    def test_when_pihole_refuses_nothing_is_forgotten(self):
        self.apply(*BLOCKLISTS)
        self.pi.write(PIHOLE_CLI, "wrong")
        with self.assertRaisesRegex(InstallError, "didn't take the new blocklists"):
            self.apply(*BLOCKLISTS, MINE)
        self.pi.write(PIHOLE_CLI, "cli")
        self.apply(*BLOCKLISTS, MINE)
        self.assertIn(MINE, self.pi.lists())

    def test_an_installation_from_before_the_setting(self):
        self.apply(*BLOCKLISTS)
        added = json.loads(self.pi.read(ADDED))
        del added["lists"]
        self.pi.write(ADDED, json.dumps(added))
        self.apply(MINE)
        self.assertEqual(self.pi.lists(), [MINE])


class UpdateUnitTest(PiTest):
    UNIT = "/etc/systemd/system/pinest-update.service"

    def test_it_comes_and_goes_with_the_dashboard(self):
        self.assertIn(f"Create {self.UNIT}", self.installer().plan())
        self.installer().apply()
        self.assertEqual(self.installer().plan(), [])
        self.assertNotIn("systemctl restart pinest-update", self.pi.commands)      # only the button starts it
        without = replace(HOME, dashboard=False)
        self.assertIn(f"Put back {self.UNIT}", self.installer(without).plan())
        self.installer(without).apply()
        self.assertIsNone(self.pi.read(self.UNIT))
        self.installer().apply()
        self.pi.write("/var/lib/pinest/update.json", "{}")
        self.installer().undo()
        self.assertIsNone(self.pi.read(self.UNIT))
        self.assertIsNone(self.pi.read("/var/lib/pinest/update.json"))

    def test_systemd_hears_about_a_change(self):
        self.installer().apply()
        (self.root / "base/dashboard/pinest-update.service").write_text("another one", encoding="utf-8")
        self.pi.commands.clear()
        self.installer().apply()
        self.assertIn("systemctl daemon-reload", self.pi.commands)


if __name__ == "__main__":
    unittest.main()


class InterruptedTest(PiTest):
    """Stopped at a bad moment. The same command again has to finish it."""

    def stops_at(self, command):
        """The next installation stops right before this command."""
        real = self.pi.run

        def run(*args, **more):
            if " ".join(args).startswith(command):
                raise KeyboardInterrupt
            return real(*args, **more)
        self.pi.run = run
        with self.assertRaises(KeyboardInterrupt):
            self.installer().apply()
        self.pi.run, self.pi.commands = real, []

    def finishes(self):
        installer = self.installer()
        self.assertNotEqual(installer.plan(), [])
        installer.apply()
        self.assertEqual(self.installer().plan(), [])
        self.assertTrue(self.pi.blocklist)

    def test_before_the_password_of_pihole(self):
        self.stops_at("pihole setpassword")
        self.finishes()
        self.assertTrue([c for c in self.pi.commands if c.startswith("pihole setpassword ")])
        self.pi.commands = []
        self.installer().apply()
        self.assertFalse([c for c in self.pi.commands if "setpassword" in c or "--unattended" in c], "only once")

    def test_while_getting_the_blocklists(self):
        self.stops_at("pihole -g")
        self.finishes()

    def test_while_removing_a_blocklist(self):
        self.installer(replace(HOME, blocklists=(*BLOCKLISTS, "https://example.com/mine"))).apply()
        self.stops_at("pihole -g")
        self.assertEqual(self.installer().plan(), ["Download the blocklists"])
        self.finishes()

    def test_a_download_that_fails(self):
        for how in ("no answer", "nothing in it"):
            with self.subTest(how):
                self.setUp()
                real = self.pi.run_pihole
                self.pi.run_pihole = lambda what, *more: (how != "no answer" and "") if what == "-g" else real(what, *more)
                with self.assertRaisesRegex(InstallError, "couldn't be downloaded"):
                    self.installer().apply()
                self.assertIn("caddy", self.pi.running)
                self.pi.run_pihole = real
                self.finishes()

    def test_it_waits_for_the_updates_of_the_pi(self):
        real, busy, said = self.pi.run, [3], []

        def run(*args, **more):
            if args[0] == "apt-get" and busy[0]:
                busy[0] -= 1
                return False, "E: Could not get lock /var/lib/apt/lists/lock. It is held by process 321 (apt-get)"
            return real(*args, **more)
        self.pi.run = run
        installer = self.installer()
        installer.say = said.append
        installer.apply()
        self.assertEqual(sum("own updates" in text for text in said), 1)
        self.assertIn("caddy", self.pi.packages)

    def test_a_real_problem_with_apt_does_not_wait(self):
        self.pi.fail = "^apt-get update"
        with self.assertRaisesRegex(InstallError, "apt-get update"):
            self.installer().apply()

    def test_apt_was_interrupted_earlier(self):
        real, broken = self.pi.run, [True]

        def run(*args, **more):
            if args[:2] == ("dpkg", "--configure"):
                broken[0] = False
            if args[:2] == ("apt-get", "install") and broken[0]:
                return False, "E: dpkg was interrupted, you must manually run 'dpkg --configure -a' to correct the problem."
            return real(*args, **more)
        self.pi.run = run
        self.installer().apply()
        self.assertIn("caddy", self.pi.packages)

    def test_the_sign_for_a_restart(self):
        self.installer().apply()
        self.assertTrue(self.pi.path(RESTART).exists())
        self.pi.path(RESTART).unlink()
        again = self.installer()
        again.apply()
        self.assertFalse(again.restart_needed or self.pi.path(RESTART).exists())
