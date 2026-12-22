"""pinest uninstall, on the made-up Pi."""

import re
import unittest

from pinest.install import CADDYFILE, CMDLINE, IMPORT, PIHOLE_TOML, InstallError
from pinest.machine import ADDED
from pinest.uninstall import UNBOUND_CONF, Uninstaller
from tests import test_install
from tests.test_install import BOOT


class UninstallTest(test_install.PiTest):
    def uninstall(self, pihole=True):
        remover = Uninstaller(self.installer())
        self.chosen = remover.choose(pihole)
        remover.run()
        return remover

    def left(self):
        return sorted(p.replace("\\", "/") for p in self.pi.snapshot() if p.replace("\\", "/") != "run/reboot-required")

    def test_everything_goes_and_nothing_else(self):
        self.pi.packages = {"curl", "vim"}
        before = self.left()
        self.installer().apply()
        self.assertIn("jq", self.pi.packages)
        self.uninstall()
        self.assertEqual(self.pi.packages, {"curl", "vim"})
        self.assertEqual(self.left(), before)
        self.assertEqual(self.pi.read(CMDLINE).split(), BOOT.split())
        self.assertEqual(self.pi.users, set())
        self.assertFalse([unit for unit in self.pi.running if re.search("pinest|pihole|caddy|unbound", unit)])

    def test_keeping_pihole(self):
        self.installer().apply()
        self.uninstall(pihole=False)
        self.assertIn("pihole-FTL", self.pi.running)
        self.assertLessEqual({"pihole-meta", "jq"}, self.pi.packages)
        self.assertNotIn("caddy", self.pi.packages)
        self.assertTrue(self.dns.internet_works(), "it doesn't ask Unbound any more")

    def test_someones_own_pihole_always_stays(self):
        self.existing_pihole()
        before = self.pi.pihole()
        self.installer().apply()
        remover = self.uninstall()
        self.assertFalse(remover.pihole)
        self.assertEqual(self.pi.pihole(), before)

    def test_programs_that_were_there_stay(self):
        self.pi.packages = {"caddy", "unbound", "curl", "polkitd"}
        self.installer().apply()
        self.uninstall()
        self.assertEqual(self.pi.packages, {"caddy", "unbound", "curl", "polkitd"})

    def test_what_something_else_needs_stays(self):
        self.installer().apply()
        self.pi.packages.add("other-app")
        self.pi.needs = {"other-app": {"caddy"}}
        remover = self.uninstall()
        self.assertEqual(remover.kept, {"caddy": "something else needs it"})
        self.assertLessEqual({"other-app", "caddy", "libnss3-tools"}, self.pi.packages)

    def test_own_sites_and_settings_stay(self):
        self.installer().apply()
        self.pi.write(CADDYFILE, self.pi.read(CADDYFILE) + "http://mine.example.com {\n\trespond hi\n}\n")
        self.pi.write(f"{UNBOUND_CONF}/mine.conf", "server:\n")
        remover = self.uninstall()
        self.assertEqual(set(remover.kept), {"caddy", "unbound"})
        self.assertIn("mine.example.com", self.pi.read(CADDYFILE))
        self.assertNotIn(IMPORT, self.pi.read(CADDYFILE))
        self.assertIsNotNone(self.pi.read(f"{UNBOUND_CONF}/mine.conf"))

    def test_after_undo(self):
        self.installer().apply()
        self.installer().undo()
        self.assertIsNotNone(self.pi.read(ADDED))
        self.uninstall()
        self.assertIsNone(self.pi.read(PIHOLE_TOML))
        self.assertFalse(self.pi.packages & {"caddy", "unbound", "pihole-meta", "jq"})

    def test_an_installation_that_only_has_the_old_notes(self):
        self.installer().apply()
        self.pi.path(ADDED).unlink()
        self.uninstall()
        self.assertFalse(self.pi.packages & {"caddy", "pihole-meta", "jq"})

    def test_what_was_here_before_stays_even_if_only_ours_used_it(self):
        self.pi.packages = {"jq"}
        self.installer().apply()
        self.uninstall()
        self.assertEqual(self.pi.packages, {"jq"})

    def test_it_can_go_on_after_stopping_halfway(self):
        self.installer().apply()
        self.pi.fail = "^apt-get purge"
        with self.assertRaises(InstallError):
            self.uninstall()
        self.assertIn("jq", self.pi.packages)
        self.pi.fail = None
        self.uninstall()
        self.assertFalse(self.pi.packages & {"caddy", "jq", "dialog"})
        self.assertFalse([p for p in self.left() if "pinest" in p])


if __name__ == "__main__":
    unittest.main()
