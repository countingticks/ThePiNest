"""The pinest command itself."""

import os
import subprocess
import sys
import unittest
from unittest import mock

from pinest import __main__ as command
from pinest.parts import ROOT


class CommandTest(unittest.TestCase):
    def test_the_password_program_finds_its_own_files(self):
        """install.sh starts pinest with PYTHONSAFEPATH, which would hide them."""
        with mock.patch.dict(os.environ, PYTHONSAFEPATH="1"), mock.patch.object(command.subprocess, "run") as run:
            command.password("admin")
        args, env = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertTrue(args[1].startswith(str(ROOT)))
        # Without a password to set it only prints how it's used, after its imports.
        done = subprocess.run([sys.executable, args[1]], env=env, capture_output=True, text=True)
        self.assertIn("sudo pinest password admin", done.stderr)


if __name__ == "__main__":
    unittest.main()
