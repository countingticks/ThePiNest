import unittest
from pathlib import Path

from pinest.settings import Settings, SettingsError, load, parse, render

NETWORK = '[network]\nip = "10.1.2.3"\ninterface = "wlan0"\nrouter = "10.1.2.1"\n'


class SettingsTest(unittest.TestCase):
    def problems(self, text):
        with self.assertRaises(SettingsError) as caught:
            parse(text)
        return caught.exception.problems

    def test_example_file_shows_the_defaults(self):
        example = load(Path(__file__).parent.parent / "pinest" / "pinest.example.toml")
        self.assertEqual(example, Settings(ip="192.168.1.50", interface="eth0", router="192.168.1.1"))

    def test_a_long_value_stays_apart_from_its_explanation(self):
        text = render(parse(NETWORK + 'domain = "a-much-longer-name.example.com"\n'))
        self.assertIn('domain = "a-much-longer-name.example.com"  # pages', text)
        self.assertEqual(render(parse(text)), text)

    def test_only_the_network_is_required(self):
        self.assertEqual(parse(NETWORK), Settings(ip="10.1.2.3", interface="wlan0", router="10.1.2.1"))
        self.assertEqual(self.problems(""), [f"network.{k}: is missing" for k in ("ip", "interface", "router")])

    def test_every_problem_is_reported_at_once(self):
        found = self.problems('[network]\nip = "8.8.8.8"\ninterface = "eth0; reboot"\n[dns]\nproviders = ["google"]\nencrypted = "yes"\n')
        self.assertEqual([p.split(":")[0] for p in found],
                         ["network.ip", "network.interface", "dns.providers", "dns.encrypted", "network.router"])

    def test_addresses(self):
        for bad in ('"192.168.1"', '"192.168.1.300"', '"127.0.0.1"', '"100.64.0.1"', '"172.32.0.1"', '"fe80::1"', "5"):
            with self.subTest(bad):
                self.assertTrue(self.problems(NETWORK.replace('"10.1.2.3"', bad))[0].startswith("network.ip:"))
        self.assertIn("are the same", self.problems(NETWORK.replace("10.1.2.3", "10.1.2.1"))[0])

    def test_domains(self):
        for bad in ("home", "home.local", "Home.internal", "home..internal", "home.internal/", "a b.internal", "-a.internal",
                    "home.internal {", "192.168.1.5", "home.internal\\n"):
            with self.subTest(bad):
                self.assertTrue(self.problems(NETWORK + f'domain = "{bad}"\n')[0].startswith("network.domain:"))
        for good in ("home.arpa", "my-house.internal", "pi.example.com"):
            self.assertEqual(parse(NETWORK + f'domain = "{good}"\n').domain, good)

    def test_typing_mistakes_get_a_suggestion(self):
        self.assertIn("Did you mean dashboard?", self.problems(NETWORK + "[parts]\ndashbord = true\n")[0])
        self.assertIn("[sytem]", self.problems(NETWORK + "[sytem]\n")[0])
        self.assertIn("can't be read", self.problems("[network]\nip = 10.1.2.3\n")[0])
        self.assertIn("must be a section", self.problems(NETWORK.replace("[network]", "dns = 1\n[network]"))[0])

    def test_blocklists(self):
        def lists(text):
            return parse(NETWORK + f"[dns]\nblocklists = {text}\n")
        self.assertEqual(lists("[]").blocklists, ())
        two = lists('["https://example.com/a.txt", "https://example.com/b#c", "https://example.com/a.txt"]')
        self.assertEqual(two.blocklists, ("https://example.com/a.txt", "https://example.com/b#c"))
        self.assertIn('blocklists = [\n  "https://example.com/a.txt",\n', render(two))
        self.assertEqual(parse(render(two)), two)
        for bad in ('"https://example.com"', '["ads.example.com"]', '["file:///etc/passwd"]', "[1]"):
            with self.assertRaisesRegex(SettingsError, "dns.blocklists: "):
                lists(bad)

    def test_links(self):
        link = '[[links]]\nname = "Printer"\nurl = "http://10.1.2.9"\n'
        self.assertEqual(parse(NETWORK + link).links[0].name, "Printer")
        for bad in ("javascript:alert(1)", "10.1.2.9", "http://", "http://a:port", "http://a b", "http://me:secret@nas"):
            with self.subTest(bad):
                self.assertIn("links, number 1: url", self.problems(NETWORK + link.replace("http://10.1.2.9", bad))[0])
        self.assertIn("needs a name", self.problems(NETWORK + '[[links]]\nurl = "http://a"\n')[0])


if __name__ == "__main__":
    unittest.main()
