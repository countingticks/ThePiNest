"""pinest setup, router and doctor, on the made-up Pi."""

import json
import unittest
from dataclasses import replace
from unittest import mock

from pinest import VERSION, network, setup
from pinest.dns import Answer
from pinest.doctor import NOTE, PROBLEM, Doctor, report
from pinest.generate import PASSWORDS
from pinest.install import RESTART
from pinest.settings import BLOCKLISTS, STRONGER, Link, parse, render
from tests import test_install
from tests.test_install import HOME


class SetupTest(test_install.PiTest):
    def setUp(self):
        super().setUp()
        self.blocked_ports = set()
        self.dns.reachable = lambda address, port, timeout=3: port not in self.blocked_ports

    def run_setup(self, *answers, typed=("correct horse", "correct horse")):
        """Answers the questions in order, then with Enter. typed goes into the password fields."""
        said, left, hidden = [], list(answers), list(typed)
        self.password = None

        def ask_hidden(prompt):
            said.append(prompt)
            if not hidden:
                raise EOFError
            return hidden.pop(0)

        def set_password(password, pihole_too):
            self.password = password, pihole_too
            self.pi.write(f"{PASSWORDS}/password", "hash")

        def ask(prompt):
            said.append(prompt)
            if left and left[0] is EOFError:
                raise EOFError
            return left.pop(0) if left else ""

        questions = setup.Questions(ask, lambda text="": said.append(text), ask_hidden)
        try:
            setup.run(self.pi, self.installer, lambda path: parse(self.pi.read(path)), questions, self.dns, set_password)
        finally:
            self.said = "\n".join(said)
        self.assertEqual(left, [])

    def saved(self):
        return parse(self.pi.read(setup.SETTINGS))

    def test_only_enter(self):
        self.run_setup()
        self.assertEqual(self.saved(), replace(HOME, domain="home.internal"))
        self.assertIn("pihole-FTL", self.pi.running)
        self.assertIn("This Pi is 10.20.30.40 on eth0 (cable), and the router is 10.20.30.1", self.said)
        self.assertEqual(self.installer(self.saved()).plan(), [])
        self.assertEqual(self.password, ("correct horse", True))
        self.assertIn("password for the dashboard and Pi-hole.", self.said)
        self.assertLess(self.said.index("New password"), self.said.index("Go on?"))
        self.run_setup()
        self.assertIsNone(self.password, "it's only asked once")
        self.assertNotIn("New password", self.said)

    def test_a_password_is_required(self):
        before = self.pi.snapshot()
        with self.assertRaisesRegex(setup.Stopped, "Nothing was changed"):
            self.run_setup(typed=("", "bad \udce9 letter", "short", "x" * 201, "correct horse", "battery staple"))
        for hint in ("Use at least 10", "too long", "can't be used", "don't match"):
            self.assertIn(hint, self.said)
        self.assertEqual(self.pi.snapshot(), before)

    def test_without_the_dashboard_it_is_for_pihole(self):
        self.run_setup("", "", "", "", "n")
        self.assertIn("password for Pi-hole.", self.said)
        self.assertEqual(self.password, ("correct horse", True))

    def test_someones_own_pihole_keeps_its_password(self):
        self.existing_pihole()
        self.run_setup()
        self.assertIn("password for the dashboard.", self.said)
        self.assertEqual(self.password, ("correct horse", False))

    def test_the_limits_are_the_same_as_the_dashboards(self):
        code = (test_install.ROOT / "base/dashboard/server/auth.py").read_text(encoding="utf-8")
        self.assertIn(f"MIN_LENGTH = {setup.MIN_LENGTH}\nMAX_LENGTH = {setup.MAX_LENGTH}\n", code)

    def test_own_answers_and_mistakes(self):
        self.run_setup("maybe", "n", "", "10.20.30.400", "10.20.30.40", "10.20.30.40", "10.20.30.1",
                       "not a name", "nest.example.com", "7", "3", "", "n", "y")
        self.assertEqual(self.saved(), replace(HOME, providers=("quad9",), dashboard=False, disable_unused=False))
        for hint in ("Type y or n", "That's the address of the Pi", "Type a number from 1 to 3"):
            self.assertIn(hint, self.said)

    def test_saying_no_changes_nothing(self):
        before = self.pi.snapshot()
        for answers in (["", "", "", "", "", "", "n"], [EOFError]):
            with self.assertRaisesRegex(setup.Stopped, "Nothing was changed"):
                self.run_setup(*answers)
            self.assertEqual(self.pi.snapshot(), before)

    def test_the_password_belongs_to_the_installation(self):
        """So that it's also set when nobody is watching any more."""
        kept = []
        questions = mock.Mock(wraps=setup.Questions(lambda _: "", lambda text="": None, lambda _: "correct horse"))
        saved = mock.Mock(return_value="something to know")
        questions.install = lambda installer, work: work()

        def start(installer, work):
            installer.say = kept.append
            saved.assert_not_called()
            return work
        setup.run(self.pi, self.installer, lambda path: parse(self.pi.read(path)), questions, self.dns, saved, start)
        saved.assert_called_once_with("correct horse", True)
        self.assertEqual(kept[-1], "Note: something to know")

    def test_blocklists(self):
        mine, broken = "https://example.com/mine.txt", "https://example.com/broken.txt"
        self.http = lambda url, host=None: None if url == broken else 200
        self.run_setup("", "", "", "2")
        self.assertEqual(self.saved().blocklists, (*BLOCKLISTS, STRONGER))
        self.assertEqual(self.pi.lists(), sorted((*BLOCKLISTS, STRONGER)))
        self.run_setup()
        self.assertEqual(self.saved().blocklists, (*BLOCKLISTS, STRONGER), "Enter keeps them")
        self.run_setup("", "", "", "1")
        self.assertEqual(self.pi.lists(), list(BLOCKLISTS))
        self.run_setup("", "", "", "3", "my list", "https://github.com/a/b/blob/main/list.txt", mine, "y", broken, "n", "n")
        self.assertIn("press Raw", self.said)
        self.assertEqual(self.saved().blocklists, (*BLOCKLISTS, mine))
        self.run_setup()
        self.assertIn("The 2 in your settings file", self.said)
        self.assertEqual(self.saved().blocklists, (*BLOCKLISTS, mine))
        self.run_setup("", "", "", "4", broken, "y")
        self.assertEqual(self.saved().blocklists, (*BLOCKLISTS, mine, broken))

    def test_own_pihole_keeps_its_lists(self):
        self.existing_pihole()
        self.pi.lists("INSERT INTO adlist (address, number) VALUES ('https://example.com/theirs', 5)")
        self.run_setup()
        self.assertIn("The ones Pi-hole has now", self.said)
        self.assertEqual(self.pi.lists(), ["https://example.com/theirs"])

    def test_blocked_encryption(self):
        self.blocked_ports = {853}
        before = self.pi.snapshot()
        with self.assertRaises(setup.Stopped):
            self.run_setup("", "", "", "n")
        self.assertEqual(self.pi.snapshot(), before)
        self.run_setup()
        self.assertFalse(self.saved().encrypted)
        self.assertNotIn("unbound", self.pi.running)

    def test_again_keeps_the_rest_of_the_file(self):
        old = replace(HOME, providers=("quad9",), security_updates=False, links=(Link("Printer", "http://x", "d"),))
        text = "# mine\n" + render(old)
        self.pi.write(setup.SETTINGS, text)
        self.run_setup()
        self.assertEqual(self.pi.read(setup.SETTINGS), text)
        self.run_setup("", "other.internal")
        self.assertEqual(self.saved(), replace(old, domain="other.internal"))
        self.assertEqual(self.pi.read(setup.SETTINGS + ".before-setup"), text)

    def test_a_mistake_in_the_file_stops_it(self):
        self.pi.write(setup.SETTINGS, "[network]\nip = 5\n")
        with self.assertRaisesRegex(setup.Stopped, "has a mistake"):
            self.run_setup()

    def test_two_connections(self):
        both = {"address": [{"ifname": n, "addr_info": [{"local": ip}]} for n, ip in (("eth0", "10.20.30.40"), ("wlan0", "10.20.30.41"))],
                "route": [{"gateway": "10.20.30.1", "dev": "wlan0", "metric": 600}, {"gateway": "10.20.30.1", "dev": "eth0", "metric": 100}],
                "link": [{"ifname": "wlan0", "address": "02:00:00:00:00:02"}]}
        self.pi.run_ip = lambda *args: json.dumps(next(v for k, v in both.items() if k in args))
        self.assertEqual([c.name for c in network.cards(self.pi)], ["eth0", "wlan0"])
        self.run_setup("2")
        self.assertEqual((self.saved().interface, self.saved().ip), ("wlan0", "10.20.30.41"))

    def test_router_values(self):
        self.dns.internet_works = lambda server: server == HOME.router
        steps = network.router_steps(HOME, "02:00:00:00:00:01", network.second_dns(HOME, self.dns))
        self.assertRegex(steps, r"MAC address +02:00:00:00:00:01\n +IP address +10\.20\.30\.40\n")
        self.assertRegex(steps, r"Primary DNS +10\.20\.30\.40\n +Secondary DNS +10\.20\.30\.1\n")
        self.dns.internet_works = lambda server: False
        self.assertEqual(network.second_dns(HOME, self.dns), "1.1.1.1")


class DoctorTest(test_install.PiTest):
    def setUp(self):
        super().setUp()
        self.open, self.router_dns, self.http = (lambda address, port: True), ["10.20.30.40", "10.20.30.1"], lambda url, host=None: 200
        self.router_dns6, self.newest = [], None
        self.dns.reachable = lambda address, port, timeout=3: self.open(address, port)
        self.pi.has = lambda command: command == "nmcli"
        self.pi.run_nmcli = lambda *a: " | ".join(self.router_dns6 if "IP6.DNS" in a else self.router_dns) + "\n"
        self.installer().apply()
        self.pi.path(RESTART).unlink()      # it was restarted
        self.pi.write(f"{PASSWORDS}/password", "hash")

    def look(self, settings=HOME):
        installer = self.installer(settings)
        installer.http = self.http
        before, self.pi.commands = self.pi.snapshot(), []
        found = Doctor(installer, lambda: self.newest).run()
        self.assertEqual(self.pi.snapshot(), before)
        self.assertFalse([c for c in self.pi.commands if "restart" in c or "enable " in c or "--config" in c])
        return found

    def test_things_to_do_on_the_pi(self):
        versions = "CORE_VERSION=v6.7\nCORE_BRANCH=master\nGITHUB_CORE_VERSION={}\nFTL_VERSION=vDev\nFTL_BRANCH=mine\nGITHUB_FTL_VERSION=v9\n"
        self.pi.write("/etc/pihole/versions", versions.format("v6.7"))
        self.assertFalse([f for f in self.look() if f[0] != "ok"])
        for path, text, what, fix in ((RESTART, "", "restarted", "sudo reboot"), ("/run/sshwarn", "", "default password", "passwd"),
                                      ("/etc/pihole/versions", versions.format("v6.8"), "new version of Pi-hole", "sudo pihole -up")):
            with self.subTest(path):
                self.pi.write(path, text)
                self.only(NOTE, what, fix)
                self.pi.path(path).unlink()

    def test_a_new_release(self):
        for newest in (VERSION, "0.0.9"):
            self.newest = newest
            self.assertFalse([f for f in self.look() if f[0] != "ok"])
        self.newest = "10.0.0"
        self.only(NOTE, "new version of ThePiNest: 10.0.0", "sudo pinest update")

    def test_another_router(self):
        self.only(NOTE, "The router is 10.20.30.1, and the settings say 10.20.30.254", "sudo pinest setup", replace(HOME, router="10.20.30.254"))

    def test_an_empty_blocklist(self):
        self.pi.lists("UPDATE adlist SET number = 0")
        self.only(NOTE, "nothing to block in the list https://raw", "sudo pinest apply")

    def only(self, level, what, fix, settings=HOME):
        """Exactly one thing is wrong, and it says what to do."""
        bad = [f for f in self.look(settings) if f[0] in (NOTE, PROBLEM)]
        self.assertEqual(len(bad), 1, bad)
        self.assertEqual(bad[0][0], level)
        self.assertRegex(bad[0][1], what)
        self.assertIn(fix, bad[0][2])

    def test_everything_works(self):
        text = report(self.look())
        self.assertTrue(text.endswith("\nEverything works."), text)
        self.assertNotIn("02:00", text)

    def test_a_stopped_service(self):
        self.pi.running.discard("pihole-FTL")
        self.only(PROBLEM, "Pi-hole doesn't run", "sudo systemctl restart pihole-FTL")

    def test_no_internet_names(self):
        self.dns.internet_works = lambda server="127.0.0.1", port=53: False
        self.only(PROBLEM, "Unbound gets no answers", "restart unbound")
        self.open = lambda address, port: port != 853
        self.only(PROBLEM, "blocks encrypted DNS", "pinest setup")
        self.open = lambda address, port: False
        self.only(PROBLEM, "can't reach the internet", "restart the router")
        self.open = lambda address, port: True
        self.dns.internet_works = lambda server="127.0.0.1", port=53: port == 5335
        self.only(PROBLEM, "but Pi-hole doesn't", "pinest apply")

    def test_blocking_is_off(self):
        self.pi.blocklist = False
        self.only(PROBLEM, "aren't blocked", "pihole enable")

    def test_the_name_is_gone(self):
        answer = self.dns.ask
        self.dns.ask = lambda name, *a, **k: Answer("NXDOMAIN", []) if name == HOME.domain else answer(name, *a, **k)
        self.only(PROBLEM, "doesn't lead nest.example.com", "pinest apply")

    def test_a_silent_page(self):
        self.http = lambda url, host=None: 502 if host == "dashboard.nest.example.com" else 200
        self.only(PROBLEM, "http://dashboard.nest.example.com doesn't answer", "restart pinest-dashboard caddy")

    def test_the_router(self):
        for four, six, level, what in (
            (["10.20.30.1"], [], PROBLEM, "doesn't send devices to the Pi yet"),
            (["10.20.30.1", "10.20.30.40"], [], NOTE, "second choice"),
            (["10.20.30.40"], [], NOTE, "no second DNS server"),
            ([], [], NOTE, "no DNS servers"),
            (["10.20.30.40", "10.20.30.1"], ["fe80::1"], NOTE, "over IPv6"),
        ):
            with self.subTest(what):
                self.router_dns, self.router_dns6 = four, six
                self.only(level, what, "pinest router" if not six else "docs/router.md")
        self.pi.has = lambda command: False
        self.only(NOTE, "Can't see here", "pinest router")

    def test_the_address_changed(self):
        self.pi.run_ip = lambda *args: json.dumps(
            [{"gateway": "10.20.30.1", "dev": "eth0"}] if "route" in args else [{"ifname": "eth0", "addr_info": [{"local": "10.20.30.77"}]}])
        self.only(PROBLEM, "address is 10.20.30.77", "reserve it in the router")
        self.pi.run_ip = lambda *args: "[]"
        self.only(PROBLEM, "no connection to the router", "Wi-Fi")

    def test_small_things(self):
        self.pi.path(f"{PASSWORDS}/password").unlink()
        self.only(NOTE, "no password yet", "pinest password admin")
        self.pi.write(f"{PASSWORDS}/password", "hash")
        self.only(NOTE, "isn't as the settings file says", "apply --check", replace(HOME, disable_unused=False))


if __name__ == "__main__":
    unittest.main()
