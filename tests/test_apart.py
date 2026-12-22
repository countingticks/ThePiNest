"""The process of its own that does the work. Only where there's fork: on the Pi, not on Windows."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from pinest import apart
from pinest.install import InstallError
from pinest.machine import CommandError, Machine


class SecretTest(unittest.TestCase):
    def test_the_log_has_commands_but_no_passwords(self):
        machine, log = Machine(), []
        machine.log = log.append
        machine.run(sys.executable, "-c", "print('hello')")
        with self.assertRaises(CommandError) as caught:
            machine.do(sys.executable, "-c", "import sys; sys.exit('no ' + sys.argv[2])", "setpassword", "Brot")
        self.assertIn("    hello", log)
        self.assertNotIn("Brot", "\n".join(log) + str(caught.exception))
        self.assertIn("(didn't work)", log[-1])


@unittest.skipUnless(hasattr(os, "fork"), "needs fork")
class ApartTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name in ("LOG", "LOCK"):
            patch = mock.patch.object(apart, name, str(self.folder / name))
            patch.start()
            self.addCleanup(patch.stop)
        self.said = []
        self.installer = mock.Mock(restart_needed=False, say=self.said.append)

    def log(self):
        return (self.folder / "LOG").read_text(encoding="utf-8")

    def test_it_says_what_happens_and_logs_it(self):
        def work():
            self.installer.say("Hëllo")
            self.installer.m.log("$ a command")
            subprocess.run(["echo", "from a program"])
            self.installer.restart_needed = True
        apart.start(self.installer, work)()
        self.assertEqual(self.said, ["Hëllo"])
        self.assertTrue(self.installer.restart_needed)
        for text in ("Hëllo", "$ a command", "from a program", "Done."):
            self.assertIn(text, self.log())
        self.assertEqual(os.stat(self.folder / "LOG").st_mode & 0o777, 0o600)
        apart.start(self.installer, lambda: None)()
        self.assertIn("Hëllo", (self.folder / "LOG.1").read_text(encoding="utf-8"))

    def test_problems_come_through(self):
        for problem, said in ((InstallError("no luck"), "no luck\nEverything it did"), (ValueError("a bug"), "unexpectedly|ValueError: a bug"),
                              (InstallError("Nothing was changed, because"), "because$")):
            with self.subTest(problem), self.assertRaisesRegex(InstallError, said):
                apart.start(self.installer, mock.Mock(side_effect=problem))()
        with self.assertRaisesRegex(InstallError, "ended unexpectedly"):
            apart.start(self.installer, lambda: os.kill(os.getpid(), signal.SIGKILL))()

    def test_only_one_at_a_time(self):
        follow = apart.start(self.installer, lambda: time.sleep(0.5))
        with self.assertRaisesRegex(InstallError, "still at work"):
            apart.check_free()
        with self.assertRaisesRegex(InstallError, "still at work"):
            apart.start(self.installer, lambda: None)
        follow()
        apart.check_free()

    def test_someone_who_only_looks_is_not_in_the_way(self):
        import fcntl
        import threading
        (self.folder / "LOCK").touch()
        with open(self.folder / "LOCK", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            threading.Timer(0.3, lambda: fcntl.flock(lock, fcntl.LOCK_UN)).start()
            apart.start(self.installer, lambda: None)()
        self.assertIn("Done.", self.log())

    def test_ctrl_c_still_stops_it_and_lets_it_finish_neatly(self):
        done = self.folder / "neat"

        def work():
            try:
                time.sleep(30)
            finally:
                done.touch()
        follow = apart.start(self.installer, work)
        signal.signal(signal.SIGALRM, lambda *_: signal.raise_signal(signal.SIGINT))
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        with self.assertRaises(KeyboardInterrupt):
            follow()
        self.assertTrue(done.exists())


if __name__ == "__main__":
    unittest.main()
