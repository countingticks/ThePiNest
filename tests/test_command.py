"""The pinest command itself."""

import contextlib
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

from pinest import __main__ as command
from pinest import terminal
from pinest.parts import ROOT


class CommandTest(unittest.TestCase):
    def test_the_password_program_finds_its_own_files(self):
        """install.sh starts pinest with PYTHONSAFEPATH, which would hide them."""
        with mock.patch.dict(os.environ, PYTHONSAFEPATH="1"), mock.patch.object(command.subprocess, "run") as run:
            command.save_password("correct horse", False)
        args, env = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertTrue(args[1].startswith(str(ROOT)))
        # Without a password to set it only prints how it's used, after its imports.
        done = subprocess.run([sys.executable, args[1]], env=env, capture_output=True, text=True)
        self.assertIn("sudo pinest password admin", done.stderr)

    def test_the_first_password_is_not_in_the_command(self):
        with mock.patch.object(command.subprocess, "run") as run:
            command.save_password("correct horsé", True)
        self.assertEqual(run.call_args.args[0][2:], ["admin", "pihole"])
        self.assertEqual(run.call_args.kwargs["input"], "correct horsé".encode())

    def test_check_does_not_announce_changes_it_only_cannot_see(self):
        def says(*steps):
            installer = mock.Mock(**{"problems.return_value": [], "plan.return_value": list(steps)})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(command.check(installer), 0)
            return out.getvalue()
        self.assertIn("Nothing to change, as far as can be seen", says(command.NEEDS_SUDO))
        self.assertIn("This would change:\n  - Install caddy", says("Install caddy", command.NEEDS_SUDO))
        self.assertTrue(says().startswith("Everything is as the settings say. Nothing to change"))

    def test_every_command_in_the_help_exists_and_has_its_colours(self):
        for line in command.__doc__.splitlines()[1:]:
            self.assertRegex(line.strip(), rf"^(?:{terminal.COMMAND}) {{2,}}")
            self.assertIn(line.strip().split("  ")[0], terminal.paint_help(command.__doc__))


if __name__ == "__main__":
    unittest.main()
