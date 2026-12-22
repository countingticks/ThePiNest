"""The colourful version, with made-up keys instead of a terminal. The same questions in plain text are in test_setup.py."""

import re
import unittest
from contextlib import nullcontext
from types import SimpleNamespace

from pinest import setup, terminal
from pinest.install import Installer, InstallError
from pinest.settings import parse
from tests import test_install

CODES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class Keys(terminal.Terminal):
    def __init__(self, *keys, columns=80):
        super().__init__()
        self.keys = [k for key in keys for k in ([key] if key in NAMED else key)]
        self.columns, self.written, self.frames = columns, "", []

    def quiet(self):
        return nullcontext()

    def key(self):
        return self.keys.pop(0) if self.keys else "enter"

    def size(self):
        return self.columns - 1, 24

    def write(self, text):
        self.written += text

    def draw(self, lines):
        super().draw(lines)
        self.frames.append([CODES.sub("", line) for line in lines])

    @property
    def text(self):
        return "\n".join(line for frame in self.frames for line in frame)


NAMED = ("up", "down", "left", "right", "enter", "backspace", "clear", "end", "other")


class QuestionsTest(unittest.TestCase):
    def ask(self, *keys, **options):
        self.terminal = Keys(*keys, **options)
        return terminal.ColourfulQuestions(self.terminal)

    def test_yes(self):
        for keys, answer in (([], True), (["right"], False), (["left", "right"], True), (["n"], False), (["Y"], True)):
            self.assertIs(self.ask(*keys).yes("Sure?", label="Sure"), answer, keys)

    def test_pick(self):
        for keys, answer in (([], 1), (["down"], 2), (["down", "down"], 0), (["up", "up"], 2), (["3"], 2), (["7"], 1)):
            self.assertEqual(self.ask(*keys).pick("Which?", ["a", "b", "c"], 1, label="It"), answer, keys)

    def test_text(self):
        ask = lambda *keys: self.ask(*keys).text("Name", "home.internal", "domain", label="Name")
        self.assertEqual(ask(), "home.internal")
        self.assertEqual(ask("nest.home"), "nest.home")
        self.assertEqual(ask("my pi", "enter", "clear", "nest.homes", "backspace"), "nest.home")
        self.assertIn("\u2718 It must be", self.terminal.text)

    def test_password(self):
        q = self.ask("short", "enter", "correct horse", "enter", "other one 1", "enter", "correct horse", "enter", "correct horse")
        self.assertEqual(q.new_password("the dashboard"), "correct horse")
        self.assertIn("Use at least 10", self.terminal.text)
        self.assertIn("don't match", self.terminal.text)
        self.assertNotIn("correct", self.terminal.text)

    def test_taking_things_away_needs_more_than_enter(self):
        groups = [("Removes", "Pi-hole"), ("Stays", "the rest")]
        for keys, answer in (([], False), (["up", "up"], True), (["up", "enter", "up"], True), (["up", "enter"], False)):
            self.assertIs(self.ask(*keys).agree("Sure?", groups, "Uninstall", ["Remove it"]), answer, keys)

    def test_secret(self):
        self.assertEqual(self.ask("app pass").secret("App password", label="App password"), "app pass")
        self.assertNotIn("app pass", self.terminal.text)
        self.assertEqual(self.ask().secret("App password"), "")

    def test_the_end_of_the_input_stops(self):
        with self.assertRaises(setup.Stopped):
            self.ask("end").yes("Sure?")

    def test_every_line_fits(self):
        q = self.ask("no", "enter", "clear", "nest.home", columns=66)
        q.start(1)
        q.step()
        q.text("Name", "home.internal", "domain", label="Name", help="A long explanation of what it is for. " * 4)
        q.pick("A long question with many words in it? " * 3, ["One", "Two"], label="Pick")
        setup.ask_blocklists(q, ("https://example.com/1", "https://example.com/2"), False, None)
        for line in self.terminal.text.split("\n"):
            self.assertLessEqual(len(line), 65, line)


class SetupTest(test_install.PiTest):
    def run_setup(self, *keys):
        self.dns.reachable = lambda address, port, timeout=3: True
        self.terminal = Keys(*keys)
        self.passwords = []
        return setup.run(self.pi, self.installer, lambda path: parse(self.pi.read(path)), terminal.ColourfulQuestions(self.terminal),
                         self.dns, lambda *chosen: self.passwords.append(chosen))

    # Address, name, lookups, blocklists, dashboard and Bluetooth, then the password twice.
    ENTERS = ("enter",) * 6 + ("correct horse", "enter", "correct horse", "enter")

    def test_a_whole_setup(self):
        installer = self.run_setup(*self.ENTERS)
        self.assertEqual(installer.plan(), [])
        self.assertEqual(self.passwords, [("correct horse", True)])
        self.assertIn("100%", self.terminal.text)
        self.assertIn("Everything answers", self.terminal.text)
        self.assertNotIn("correct horse", self.terminal.written)

    def test_undo(self):
        installer = self.run_setup(*self.ENTERS)
        terminal.run_steps(installer, installer.undo, "Undoing", Installer.UNDO_STEPS, self.terminal)
        last = [line for frame in self.terminal.frames[-3:] for line in frame]
        self.assertTrue(any("100%" in line for line in last))
        self.assertNotIn("pinest-home", self.pi.running)

    def test_details_and_stop(self):
        before = self.pi.snapshot()
        with self.assertRaisesRegex(setup.Stopped, "Nothing was changed"):
            self.run_setup(*self.ENTERS, "down", "enter", "down", "enter")
        self.assertIn("- Install Pi-hole", self.terminal.text)
        self.assertEqual(self.pi.snapshot(), before)


class ProgressTest(unittest.TestCase):
    def run_it(self, work):
        self.terminal = Keys()
        installer = SimpleNamespace(say=print)
        terminal.run_steps(installer, lambda: work(installer), "Installing", Installer.STEPS, self.terminal)
        self.assertIs(installer.say, print)

    def test_a_failure_shows_where(self):
        def work(installer):
            installer.say("== Programs")
            installer.say("== Pi-hole")
            raise InstallError("no")
        with self.assertRaises(InstallError):
            self.run_it(work)
        last = "\n".join(self.terminal.frames[-1])
        self.assertIn("\u2714 Programs", last)
        self.assertIn("\u2718 Pi-hole", last)
        self.assertNotIn("100%", last)

    def test_going_back(self):
        for says, mark in ((["Programs", "It works again"], "\u2714"), (["Programs"], "\u2718")):
            def work(installer):
                for text in ("== Programs", "== Pi-hole", "== Going back to 0.1.0", *says):
                    installer.say(text)
                raise InstallError("no")
            with self.subTest(mark), self.assertRaises(InstallError):
                self.run_it(work)
            last = "\n".join(self.terminal.frames[-1])
            for line in ("\u2714 Programs", "\u2718 Pi-hole", f"{mark} Going back to 0.1.0"):
                self.assertIn(line, last)

    def test_notes_stay(self):
        def work(installer):
            installer.say("== Last checks")
            installer.say("Everything answers. Note: something to know")
        self.run_it(work)
        self.assertIn("something to know", self.terminal.text)


class CapableTest(unittest.TestCase):
    def test_who_gets_it(self):
        def screen(tty=True, encoding="utf-8"):
            return SimpleNamespace(isatty=lambda: tty, encoding=encoding)
        good = {"TERM": "xterm-256color"}
        self.assertTrue(terminal.capable(good, screen(), screen()))
        for env, stdin, stdout in ((good, screen(False), screen()), (good, screen(), screen(False)), (good, screen(), screen(encoding="ascii")),
                                   ({"TERM": "dumb"}, screen(), screen()), ({}, screen(), screen()), ({**good, "NO_COLOR": "1"}, screen(), screen())):
            self.assertFalse(terminal.capable(env, stdin, stdout))

    def test_paint_keeps_the_words(self):
        text = "ok       Pi-hole answers\nPROBLEM  No router\n         See: pinest router\n\n1. Do it\n     IP address    10.0.0.2"
        painted = CODES.sub("", terminal.paint(text))
        for words in ("Pi-hole answers", "No router", "pinest router", "Do it", "10.0.0.2"):
            self.assertIn(words, painted)


if __name__ == "__main__":
    unittest.main()
