import json
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from pinest.generate import bar, generate
from pinest.parts import BASE, ROOT, PartError, base_parts, load_part
from pinest.settings import Link, Settings

# Nothing like the defaults, so a default that slips through shows.
OTHER = Settings(ip="10.20.30.40", interface="eth0", router="10.20.30.1", domain="nest.example.com")

GAME = """
id = "game"
name = "Game"
the = "the game"
unit = "game.service"
port = 25565
check = "tcp://127.0.0.1:25565"
restart = "Everyone playing is disconnected."
[home_page]
description = "A game."
"""


def app(text=GAME):
    folder = Path(tempfile.mkdtemp()) / "apps" / "game"
    folder.mkdir(parents=True)
    (folder / "part.toml").write_text(text, encoding="utf-8")
    return load_part(folder)


def files(settings=OTHER, extra=()):
    return generate(settings, [*base_parts(settings), *extra])


class GenerateTest(unittest.TestCase):
    def lists(self, made):
        return [json.loads(made[f"/etc/pinest/generated/{n}.json"]) for n in ("home", "dashboard")]

    def test_everything_comes_from_the_settings(self):
        for path, content in files().items():
            with self.subTest(path):
                self.assertNotRegex(path + content, r"192\.168\.|home\.internal|\{domain\}")
                self.assertTrue(content.endswith("\n"))
                self.assertNotIn("\r", content)

    def test_caddy(self):
        made = files()
        first = lambda name: re.search(r"^http://\S+", made[f"/etc/caddy/pinest/{name}.caddy"], re.M)[0]
        self.assertEqual([first(n) for n in ("home", "pihole", "dashboard")],
                         ["http://nest.example.com", "http://pihole.nest.example.com", "http://dashboard.nest.example.com"])
        self.assertIn("root * /opt/pinest/base/web/dist\n", made["/etc/caddy/pinest/home.caddy"])
        self.assertIn("frame-ancestors 'none'", made["/etc/caddy/pinest/home.caddy"])
        self.assertIn("header_up -Cookie", made["/etc/caddy/pinest/home.caddy"])
        for content in (v for k, v in made.items() if k.endswith(".caddy")):
            self.assertEqual(content.count("{"), content.count("}"))

    def test_only_the_sign_in_goes_on(self):
        site = files()["/etc/caddy/pinest/home.caddy"]
        rules = re.findall(r'header_up Cookie `(.+)` "(.+)"', site)
        self.assertEqual((len(rules), len(set(rules))), (site.count("localhost:9001") + site.count("localhost:9002"), 1))
        find, put = rules[0][0], rules[0][1].replace("$1", r"\1")
        left = lambda cookies: [c for c in re.sub(find, put, cookies).split(";") if c]
        self.assertEqual(left("a=1; pinest_session=one; big=zz; pinest_session=two;b"), ["pinest_session=one", "pinest_session=two"])
        self.assertEqual(left("my_pinest_session=x; a=pinest_session=x"), [])

    def test_the_pages_have_one_address(self):
        made = files()
        urls = {e["id"]: e.get("url") for e in self.lists(made)[0]}
        self.assertEqual((urls["dashboard"], urls["apps"]), ("http://nest.example.com/dashboard", "http://nest.example.com/apps"))
        for name in ("dashboard", "apps"):
            self.assertIn("DASHBOARD_ORIGINS=http://nest.example.com\n" if name == "dashboard" else "STORE_ORIGIN=http://nest.example.com\n",
                          made[f"/etc/pinest/generated/{name}.env"])
            old = made[f"/etc/caddy/pinest/{name}.caddy"]
            self.assertIn(f"redir http://nest.example.com/{name}\n", old)
            self.assertNotRegex(old, "permanent|301|308")      # going back to an older version has to work

    def test_the_dashboard_knows_who_answers_lookups(self):
        env = lambda **changes: files(replace(OTHER, **changes))["/etc/pinest/generated/dashboard.env"]
        self.assertIn("DASHBOARD_PROVIDERS=9.9.9.10 149.112.112.10\nDASHBOARD_ENCRYPTED=yes\n", env(providers=("quad9",), encrypted=True))
        self.assertIn("DASHBOARD_PROVIDERS=1.1.1.1 1.0.0.1 9.9.9.10 149.112.112.10\nDASHBOARD_ENCRYPTED=no\n",
                      env(providers=("cloudflare", "quad9"), encrypted=False))

    def test_every_page_is_known_to_caddy(self):
        """Without the dashboard, its pages lead to the home page. The list in the page and the one here have to be the same."""
        paths = set(re.findall(r'^export const [A-Z_]+ = "(/[a-z-]+)/?', (ROOT / "base/web/src/nav.tsx").read_text(encoding="utf-8"), re.M))
        made = files(replace(OTHER, dashboard=False))["/etc/caddy/pinest/home.caddy"]
        self.assertEqual({p.rstrip("*") for p in re.search(r"@pages path (.*)", made)[1].split()}, paths)
        self.assertNotIn("9001", made)

    def test_dns(self):
        made = files()
        pihole = json.loads(made["/etc/pinest/generated/pihole.json"])
        self.assertEqual(pihole["misc.dnsmasq_lines"], ["address=/nest.example.com/10.20.30.40", "local=/nest.example.com/"])
        self.assertEqual(pihole["dns.upstreams"], ["127.0.0.1#5335"])
        self.assertEqual(made["/etc/unbound/unbound.conf.d/pinest.conf"].count("forward-addr:"), 4)
        one = files(replace(OTHER, providers=("quad9",)))["/etc/unbound/unbound.conf.d/pinest.conf"]
        self.assertNotIn("cloudflare", one)
        self.assertEqual(one.count("forward-addr:"), 2)

    def test_without_encryption_pihole_asks_the_providers_itself(self):
        made = files(replace(OTHER, encrypted=False, providers=("cloudflare",)))
        self.assertNotIn("/etc/unbound/unbound.conf.d/pinest.conf", made)
        self.assertEqual(json.loads(made["/etc/pinest/generated/pihole.json"])["dns.upstreams"], ["1.1.1.1", "1.0.0.1"])
        self.assertNotIn("unbound", str(self.lists(made)) + made["/etc/polkit-1/rules.d/50-pinest.rules"])

    def test_the_bar_only_leads_to_pages_that_are_there(self):
        self.assertEqual(bar("a.b", False).count("http://"), 1)
        self.assertEqual(bar("a.b", True).count("http://a.b/"), 2)
        self.assertIn('  const pages = [["Home", "http://a.b/"]];\n', bar("a.b", False))

    def test_the_bar_over_pihole(self):
        made = files()
        site = made["/etc/caddy/pinest/pihole.caddy"]
        self.assertIn("/etc/pinest/generated/bar.js", made)
        self.assertIn("path /admin/scripts/js/utils.js\n", site)
        self.assertIn("reverse_proxy localhost:8081\n", site)
        self.assertNotIn("Content-Security-Policy", site, "Pi-hole's own rules stay")
        self.assertTrue((ROOT / "base/web/bar-part.js").is_file())

    def test_the_script_for_the_bar_is_only_a_path(self):
        part = GAME.replace("port = 25565\n", "") + '[web]\nsubdomain = "game"\nport = 9100\nbar = "%s"\n'
        self.assertEqual(app(part % "/js/all.js")["web"]["bar"], "/js/all.js")
        for wrong in ("js/all.js", "/js/all.js }", "/js/", "/../all.js"):
            with self.subTest(wrong), self.assertRaises(PartError):
                app(part % wrong)

    def test_without_the_dashboard(self):
        made = files(replace(OTHER, dashboard=False))
        self.assertNotIn("/etc/caddy/pinest/dashboard.caddy", made)
        self.assertFalse([path for path in made if "store" in path or "apps." in path])      # the apps page needs it for the password
        self.assertNotIn("dashboard", made["/etc/pinest/generated/home.json"])
        # The watchdog stays, and may restart what's left.
        self.assertNotIn("pinest-dashboard", made["/etc/polkit-1/rules.d/50-pinest.rules"])
        self.assertIn("pihole-FTL.service", made["/etc/polkit-1/rules.d/50-pinest.rules"])
        self.assertNotIn("pinest-update", made["/etc/polkit-1/rules.d/50-pinest.rules"])

    def test_system_choices(self):
        made = files(replace(OTHER, wifi_power_saving=True, security_updates=False))
        self.assertFalse([p for p in made if "NetworkManager" in p or "apt" in p])

    def test_the_dashboard_may_restart_exactly_what_it_lists(self):
        made = files(extra=[app()])
        units = json.loads(re.search(r"var units = (\[.*\]);", made["/etc/polkit-1/rules.d/50-pinest.rules"])[1])
        self.assertEqual(units, [s["unit"] for s in self.lists(made)[1]])
        self.assertIn("game.service", units)

    def test_the_dashboard_may_start_only_the_update(self):
        rules = files()["/etc/polkit-1/rules.d/50-pinest.rules"]
        start = rules[rules.index('"verb") === "start"'):]
        self.assertTrue(start.startswith('"verb") === "start" &&\n        action.lookup("unit") === "pinest-update.service") {\n        return polkit.Result.YES;'))
        self.assertEqual(rules.count('=== "start"'), 1)
        self.assertNotIn("pinest-update", re.search(r"var units = (.*);", rules)[1])

    def test_the_apps_page_may_start_only_its_own_unit(self):
        rules = files()["/etc/polkit-1/rules.d/50-pinest-store.rules"]
        self.assertEqual(re.findall(r'=== "([^"]+)"', rules), ["pinest-store", "org.freedesktop.systemd1.manage-units", "start", "pinest-store-work.service"])
        self.assertEqual(rules.count("Result.YES"), 1)
        self.assertIn("polkit.addRule", rules)

    def test_an_app_that_is_not_a_website(self):
        made = files(extra=[app()])
        self.assertNotIn("/etc/caddy/pinest/game.caddy", made)
        self.assertEqual(self.lists(made)[0][-1], {
            "id": "game", "name": "Game", "description": "A game.", "address": "game.nest.example.com:25565",
            "check": "tcp://127.0.0.1:25565"})

    def test_links_get_their_own_id_and_check(self):
        links = (Link("Printer", "http://10.20.30.9"), Link("Printer!", "https://nas:8443/x"), Link("打印", "https://[fd00::1]/"))
        made = self.lists(files(replace(OTHER, links=links)))[0][-3:]
        self.assertEqual([e["id"] for e in made], ["link-printer", "link-printer-2", "link-3"])
        self.assertEqual([e["check"] for e in made], ["tcp://10.20.30.9:80", "tcp://nas:8443", "tcp://[fd00::1]:443"])

    def test_clashes_are_refused(self):
        for old, new, what in (('"game"', '"home"', "id"), ("25565\ncheck", "9001\ncheck", "port")):
            with self.subTest(what), self.assertRaisesRegex(ValueError, f"same {what}"):
                files(extra=[app(GAME.replace(old, new))])


class PartsTest(unittest.TestCase):
    def test_every_part_in_the_base_loads(self):
        self.assertEqual({p.parent.name for p in (ROOT / "base").glob("*/part.toml")}, set(BASE))
        self.assertEqual(len(base_parts(OTHER)), len(BASE))

    def test_mistakes_are_refused(self):
        for old, new in (('unit = "game.service"', 'unit = "game.service; x"'), ('unit = "game.service"', 'unit = "*.service"'),
                         ("port = 25565", "port = 99999"), ("port = 25565", "prot = 25565"), ('the = "the game"', ""),
                         ('id = "game"', 'id = "../x"'), ("port = 25565", ""),
                         ("[home_page]", '[web]\nport = 80\npath = "/x"\nsubdomain = "x"\n[home_page]'), ("[home_page]", '[web]\nport = 80\npath = "/x {"\n[home_page]'),
                         ("[home_page]", '[web]\nport = 80\nsubdomain = ""\n[home_page]')):
            with self.subTest(new), self.assertRaises(PartError):
                app(GAME.replace(old, new))


if __name__ == "__main__":
    unittest.main()
