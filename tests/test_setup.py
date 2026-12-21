"""pinest setup, router and doctor, on the made-up Pi."""

import json
import unittest
from dataclasses import replace

from pinest import network, setup
from pinest.dns import Answer
from pinest.doctor import NOTE, PROBLEM, Doctor, report
from pinest.generate import PASSWORDS
from pinest.settings import Link, parse, render
from tests import test_install
from tests.test_install import HOME


class SetupTest(test_install.PiTest):
    def setUp(self):
        super().setUp()
        self.blocked_ports = set()
        self.dns.reachable = lambda address, port, timeout=3: port not in self.blocked_ports

    def run_setup(self, *answers):
        """Answers the questions in order, then with Enter. Returns what was said."""
        said, left = [], list(answers)

        def ask(prompt):
            said.append(prompt)
            if left and left[0] is EOFError:
                raise EOFError
            return left.pop(0) if left else ""

        questions = setup.Questions(ask, lambda text="": said.append(text))
        try:
            setup.run(self.pi, self.installer, lambda path: parse(self.pi.read(path)), questions, self.dns)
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

    def test_own_answers_and_mistakes(self):
        self.run_setup("maybe", "n", "", "10.20.30.400", "10.20.30.40", "10.20.30.40", "10.20.30.1",
                       "not a name", "nest.example.com", "7", "3", "n", "y")
        self.assertEqual(self.saved(), replace(HOME, providers=("quad9",), dashboard=False, disable_unused=False))
        for hint in ("Type y or n", "That's the address of the Pi", "Type a number from 1 to 3"):
            self.assertIn(hint, self.said)

    def test_saying_no_changes_nothing(self):
        before = self.pi.snapshot()
        for answers in (["", "", "", "", "", "n"], [EOFError]):
            with self.assertRaisesRegex(setup.Stopped, "Nothing was changed"):
                self.run_setup(*answers)
            self.assertEqual(self.pi.snapshot(), before)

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
        self.router_dns6 = []
        self.dns.reachable = lambda address, port, timeout=3: self.open(address, port)
        self.pi.has = lambda command: command == "nmcli"
        self.pi.run_nmcli = lambda *a: " | ".join(self.router_dns6 if "IP6.DNS" in a else self.router_dns) + "\n"
        self.installer().apply()
        self.pi.write(f"{PASSWORDS}/password", "hash")

    def look(self, settings=HOME):
        installer = self.installer(settings)
        installer.http = self.http
        before, self.pi.commands = self.pi.snapshot(), []
        found = Doctor(installer).run()
        self.assertEqual(self.pi.snapshot(), before)
        self.assertFalse([c for c in self.pi.commands if "restart" in c or "enable " in c or "--config" in c])
        return found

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
