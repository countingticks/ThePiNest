"""The colourful version of the questions and the progress, for terminals that can show it. Everything else gets the plain one
in setup.py. Only standard terminal codes, with the 256 colours nearly every terminal has."""

import codecs
import math
import os
import re
import shutil
import sys
import textwrap
import threading
import time
from contextlib import contextmanager

from .settings import check_value
from .setup import MIN_LENGTH, Questions, Stopped, password_problem
from .update import GOING_BACK, WORKS_AGAIN

DARK, LIGHT, MUTED = 234, 230, 245
ORANGE, TEAL, GREEN, YELLOW, PINK, RED = 173, 109, 108, 179, 175, 167
ACCENTS = (ORANGE, TEAL, GREEN, YELLOW, PINK)
WARM_TO_GREEN = (167, 173, 209, 215, 179, 186, 150, 108)
WIDTH = 84
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

# The house from the home page. Each letter is a colour, and two rows make one line.
COLOURS = {".": 223, "h": 180, "o": 173, "g": 101, "k": DARK, "w": LIGHT, "y": 222, "t": 152}
SCENE = (
    "............................................................",
    "............................kk..kkkk........ooo.............",
    "............................kk...ww........ooooo............",
    "...............g...........kwwk..ww........ooooo............",
    ".............ggggg........kwwwwk.ww........ooooo............",
    ".............ggggg.......kwwwwwwkww.........ooo.......g.....",
    ".....ggg....ggggggg.....kwwwwwwwwkw..................ggg....",
    "....ggggg...ggggggg....kwwwwwwwwwwk.................ggggg...",
    "....ggggg....ggggg....kwwwwwwwwwwwwk................ggggg...",
    "....ggggg....ggggg...kwwwwwwwwwwwwwwk....hhhhhhhhh..ggggg...",
    "....ggggghhhhhhkhhhhk.wwwwwwwwwwwwww.khhhhhhhhhhhhhhhggg....",
    "...hhgkghhhhhhhkhhhhhhwyyywoooowyyywhhhhhhhhhhhhhhhhhhkhhh..",
    "hhhhhhkhhhhhhhhkhhhhhhwyyywoooowyyywhhhhtttttttttthhhhkhhhhh",
    "hhhhhhkhhhhhhhhkhhhhhhwwwwwoooowwwwwhhhhttkkkttotthhhhkhhhhh",
    "hhhhhhkhhhhhhhhkhhhhhhwwwwwoooowwwwwhhhhtttttttttthhhhkhhhhh",
    "hhhhhhkhhhhhhhhkhhhhhhwwwwwoooowwwwwkkkkkkhhhhhhkhhhhhkhhhhh",
)


# ── Colours ───────────────────────────────────────────────────────────────

def style(text, color=None, on=None, bold=False):
    codes = (["1"] if bold else []) + ([f"38;5;{color}"] if color is not None else []) + ([f"48;5;{on}"] if on is not None else [])
    return f"\x1b[{';'.join(codes)}m{text}\x1b[0m" if codes else text


def badge(text, color):
    return style(f" {text} ", DARK, color, bold=True)


def scene():
    return [style_line(top, bottom) for top, bottom in zip(SCENE[::2], SCENE[1::2])]


def style_line(top, bottom):
    return "  " + "".join(f"\x1b[38;5;{COLOURS[a]};48;5;{COLOURS[b]}m▀" for a, b in zip(top, bottom)) + "\x1b[0m"


COMMAND = r"(?:sudo )?pinest (?:setup|router|doctor|apply --check|apply|update pihole|update|undo|uninstall|backup --history|backup|restore FILE|apps|install (?:APP|[a-z0-9./-]*[a-z0-9])|address APP NEW|remove (?:APP|[a-z0-9-]+)|(?:new|try|pack|check) FOLDER|password (?:admin|pihole)|generate SETTINGS FOLDER)|sudo reboot"
# How a line begins, and the colour that beginning gets.
BADGES = {"The Pi is ready": GREEN, "Everything works": GREEN, "Everything is as the settings say": GREEN, "Done": GREEN, "Undone": GREEN, "Restored": GREEN, "In it": TEAL, "Not in it": YELLOW,
          "Saved": GREEN, "Updated": GREEN, "You have the newest release": GREEN, "ThePiNest is gone": GREEN, "Your router": ORANGE, "This would change": ORANGE, "Not yet": RED, "Stopped": YELLOW}


def paint(text):
    """Colours the plain text that pinest prints at the end, and doctor's report."""
    width = min(shutil.get_terminal_size().columns, WIDTH) - 3
    lines = []
    for line in text.split("\n"):
        line = re.sub("^ {9}(?=\\S)", "   ", line)      # what doctor says below a problem
        indent = " " * (len(line) - len(line.lstrip()))
        fits = [line] if len(line) <= width else textwrap.wrap(line, width, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)
        lines += ["  " + _paint_line(part) if part else "" for part in fits]
    return "\n".join(lines)


def _paint_line(line):
    if start := re.match(rf"({'|'.join(BADGES)})[.:]( .*)?$", line):
        return badge(start[1], BADGES[start[1]]) + (" " + _paint_words(start[2]) if start[2] else "")
    if count := re.match(r"(\d+ problems? to solve)\.(.*)$", line):
        return badge(count[1], RED) + " " + count[2]
    if item := re.match(r"  - (.*)$", line):
        return f"{style('●', ORANGE)} {_paint_words(item[1])}"
    if done := re.match(r"(ok|note|PROBLEM) +(.*)$", line):
        mark = {"ok": style("✔", GREEN, bold=True), "note": style("!", YELLOW, bold=True), "PROBLEM": badge("Problem", RED)}
        return f"{mark[done[1]]}  {_paint_words(done[2])}"
    if step := re.match(r"(\d)\. (.*)$", line):
        return f"{badge(step[1], ORANGE)} {style(step[2], bold=True)}"
    if page := re.match(r"  (\S.*?)( {2,})(http://\S+)$", line):
        color = {"Home page": ORANGE, "Dashboard": GREEN}.get(page[1], PINK)
        return f"{style('●', color)} {style(page[1], bold=True)}{page[2]}{style(page[3], TEAL)}"
    if value := re.match(r"( {5}\S.*?  +)(\S+)$", line):
        return value[1] + style(value[2], YELLOW, bold=True)
    return _paint_words(line)


def _paint_words(line):
    line = re.sub(COMMAND, lambda m: style(m[0], ORANGE, bold=True), line)
    return re.sub(r"https?://[^\s,]*[^\s,.]", lambda m: style(m[0], TEAL), line)


def paint_help(usage):
    """The list of commands, from the text of __main__.py."""
    lines = ["", "  " + badge("ThePiNest", ORANGE) + "  What the pinest command can do", ""]
    width = min(shutil.get_terminal_size().columns, WIDTH) - 34
    for command, does in re.findall(r"^ *((?:sudo )?pinest \S.*?) {2,}(.*)$", usage, re.M):
        color = RED if "uninstall" in command else ORANGE if command.startswith("sudo") else TEAL
        first, *more = textwrap.wrap(does, width, break_on_hyphens=False)
        long = len(command) > 29
        lines += [f"  {style(command, color, bold=True)}"] if long else []
        lines += [f"  {style(f'{'' if long else command:<29}', color, bold=True)}  {first}", *(" " * 33 + line for line in more)]
    return "\n".join([*lines, ""])


def paint_error(text):
    first, *more = text.strip("\n").split("\n")
    return "\n" + style("  ✘ ", RED, bold=True) + paint("\n".join([first, *more])).removeprefix("  ") + "\n"


def capable(env=os.environ, stdin=None, stdout=None):
    """Can this terminal show it? Everyone else gets the plain text."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    if not (stdin.isatty() and stdout.isatty()) or env.get("NO_COLOR") or (stdout.encoding or "").lower().replace("-", "") != "utf8":
        return False
    if not re.search("color|xterm|screen|tmux|kitty|ghostty|alacritty", env.get("TERM", "")):
        return False
    size = shutil.get_terminal_size()
    return size.columns >= 66 and size.lines >= 20


# ── The terminal itself ───────────────────────────────────────────────────

class Terminal:
    """Reads single keys, and draws a few lines over and over in the same place."""

    def __init__(self):
        self.drawn = 0
        self.old = None

    @contextmanager
    def quiet(self):
        """Typing doesn't show, and the cursor is hidden. Always puts it back."""
        import termios
        import tty
        old = termios.tcgetattr(0)
        try:
            tty.setcbreak(0)
            self.write("\x1b[?25l")
            yield
        finally:
            termios.tcsetattr(0, termios.TCSAFLUSH, old)      # drops what was typed meanwhile
            self.write("\x1b[?25h")

    def key(self):
        """A character, or up, down, left, right, enter, backspace, clear or end."""
        import select
        first = os.read(0, 1)
        if first == b"\x1b":
            code = b""
            while select.select([0], [], [], 0.05)[0]:
                code += os.read(0, 1)
                if len(code) > 1 and 0x40 <= code[-1] <= 0x7e:
                    break
            return {b"[A": "up", b"[B": "down", b"[C": "right", b"[D": "left", b"OA": "up", b"OB": "down", b"OC": "right", b"OD": "left"
                    }.get(code, "other")
        named = {b"\r": "enter", b"\n": "enter", b"\x7f": "backspace", b"\x08": "backspace", b"\x15": "clear", b"\x04": "end", b"": "end"}
        if first in named:
            return named[first]
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        letter = decoder.decode(first)
        while not letter:
            letter = decoder.decode(os.read(0, 1))
        return letter if letter.isprintable() else "other"

    def write(self, text):
        sys.stdout.write(text)
        sys.stdout.flush()

    def size(self):
        size = shutil.get_terminal_size()
        return min(size.columns - 1, WIDTH), size.lines

    def draw(self, lines):
        """Replaces what the last draw put there."""
        up = f"\x1b[{self.drawn}A" if self.drawn else ""
        self.write(up + "\r\x1b[J" + "".join(line + "\n" for line in lines))
        self.drawn = len(lines)

    def keep(self, lines):
        """Replaces it one last time. What follows comes below."""
        self.draw(lines)
        self.drawn = 0


# ── Questions ─────────────────────────────────────────────────────────────

class ColourfulQuestions(Questions):
    def __init__(self, terminal=None):
        super().__init__()
        self.terminal = terminal or Terminal()
        self.number = self.total = 0

    @property
    def accent(self):
        return ACCENTS[(self.number - 1) % len(ACCENTS)]

    def say(self, text=""):
        self.terminal.keep([f"  {line}" for part in text.strip("\n").split("\n") for line in self._wrap(part)])

    def start(self, total):
        self.total = total
        self.terminal.keep(["", *scene(), "", "  " + badge("ThePiNest", ORANGE) + "  No ads, private lookups, and pages of your own.",
                            style("  Nothing changes until you've seen the list. Ctrl+C stops.", MUTED), ""])

    def step(self):
        self.number += 1

    def text(self, question, default, key, label="", help=""):
        if question == label:
            question, help = help, ""
        value, problem = None, ""      # None: the default, until something is typed
        with self.terminal.quiet():
            while True:
                shown = default if value is None else value
                self._show(label, question, help, [self._field(shown, value is not None or not default, room=min(self.terminal.size()[0] - 8, 34 if default else 70))], problem, "Enter to confirm, or type another one" if default else "Type or paste it, then press Enter")
                pressed = self._key()
                if pressed == "enter":
                    try:
                        answer = check_value(key, shown.strip())
                        break
                    except ValueError as exc:
                        problem = f"It {exc}."
                elif pressed == "backspace":
                    value, problem = shown[:-1], ""
                elif pressed == "clear":
                    value, problem = "", ""
                elif len(pressed) == 1:
                    value, problem = (value or "") + pressed, ""
            self._answered(label, answer)
        return answer

    def yes(self, question, default=True, label="", help="", answers=("Yes", "No")):
        """answers: what stays on the screen afterwards. None for nothing."""
        chosen = default
        with self.terminal.quiet():
            while True:
                self._show(label, question, help, ["    " + "   ".join(
                    style(f"  {word}  ", DARK, self.accent, bold=True) if on == chosen else style(f"  {word}  ", MUTED)
                    for word, on in (("Yes", True), ("No", False)))], "", "← → to choose, Enter to confirm")
                pressed = self._key()
                if pressed == "enter":
                    break
                if pressed in ("left", "right", "up", "down"):
                    chosen = not chosen
                elif pressed.lower() in ("y", "n"):
                    chosen = pressed.lower() == "y"
            self._answered(label, answers[0 if chosen else 1])
        return chosen

    def pick(self, question, options, default=0, label="", help=""):
        chosen = default
        with self.terminal.quiet():
            while True:
                self._show(label, question, help, [
                    "   " + (style(f" ● {o} ", DARK, self.accent, bold=True) if i == chosen else f" {style('○', self.accent)} {o} ")
                    for i, o in enumerate(options)], "", "↑ ↓ to choose, Enter to confirm")
                pressed = self._key()
                if pressed == "enter":
                    break
                if pressed in ("up", "left"):
                    chosen = (chosen - 1) % len(options)
                elif pressed in ("down", "right"):
                    chosen = (chosen + 1) % len(options)
                elif pressed.isdigit() and 1 <= int(pressed) <= len(options):
                    chosen = int(pressed) - 1
            self._answered(label, options[chosen].removesuffix(" (recommended)") if label else None)
        return chosen

    def new_password(self, pages):
        typed, at, problem = ["", ""], 0, ""
        with self.terminal.quiet():
            while True:
                missing = MIN_LENGTH - len(typed[0])
                hint = style(f"  {missing} more", MUTED) if missing > 0 else style("  ✔ long enough", GREEN)
                same = style("  ✔ the same", GREEN) if typed[1] and typed[1] == typed[0] else ""
                self._show("Password", f"Choose a password for {pages}",
                           "It crosses your home network unencrypted, so don't use it anywhere else.",
                           [style("  New password", bold=at == 0) + self._field("•" * len(typed[0]), True, at == 0) + hint,
                            style("  Again       ", bold=at == 1) + self._field("•" * len(typed[1]), True, at == 1) + same],
                           problem, "Enter to confirm. If you forget it, you can choose a new one")
                pressed = self._key()
                if pressed == "enter":
                    problem = password_problem(typed[0])
                    if problem:
                        typed, at = ["", ""], 0
                    elif at == 0:
                        at = 1
                    elif typed[0] == typed[1]:
                        break
                    else:
                        typed, at, problem = ["", ""], 0, "They don't match. Try again."
                elif pressed in ("up", "down"):
                    at = 1 - at if not password_problem(typed[0]) else 0
                elif pressed in ("backspace", "clear"):
                    typed[at] = typed[at][:-1] if pressed == "backspace" else ""
                elif len(pressed) == 1:
                    typed[at], problem = typed[at] + pressed, ""
            self._answered("Password", "•" * 8)
        return typed[0]

    def busy(self, text, work):
        with self.terminal.quiet(), Spinner(self.terminal, lambda frame, _: [f"  {style(frame, self.accent)} {text}"]):
            result = work()
        return result

    def done(self, label, text):
        self._answered(label, text)

    def confirm(self, steps):
        self.say()
        self.terminal.keep(["  " + badge("Ready", GREEN) + style("  This is what will happen", bold=True), "",
                            *self._overview(steps), "", style("  You can put it back later with: ", MUTED)
                            + style("sudo pinest undo", ORANGE, bold=True), ""])
        self.number = 1
        options = ["Start", "Show details", "Stop"]
        while True:
            answer = options[self.pick("", options)]
            if answer != "Show details":
                return answer == "Start"
            self.terminal.keep([line for step in steps for line in self._wrap(step, "  - ", "    ")] + [""])
            options.remove(answer)

    def agree(self, title, groups, word, details=()):
        colors = {"Stops": YELLOW, "Puts back": TEAL, "Removes": RED, "Deletes": RED, "Stays": GREEN}
        self.terminal.keep(["  " + badge(word, RED if word == "Uninstall" else ORANGE) + "  " + style(title, bold=True), "",
                            *self._groups([(verb, what, colors.get(verb, PINK)) for verb, what in groups]), ""])
        self.number = 1
        options = [word, *(["Show details"] if details else []), "Stop"]
        while True:
            answer = options[self.pick("", options, len(options) - 1)]
            if answer != "Show details":
                return answer == word
            self.terminal.keep([line for step in details for line in self._wrap(step, "  - ", "    ")] + [""])
            options.remove(answer)

    def secret(self, question, label="", help=""):
        typed = ""
        with self.terminal.quiet():
            while True:
                self._show(label, question, help, [self._field("•" * len(typed), True)], "", "Enter to confirm. Leave it empty to skip")
                pressed = self._key()
                if pressed == "enter":
                    break
                if pressed in ("backspace", "clear"):
                    typed = typed[:-1] if pressed == "backspace" else ""
                elif len(pressed) == 1:
                    typed += pressed
            self._answered(label, "•" * 8 if typed else "Skipped")
        return typed.strip()

    def _groups(self, groups):
        lines, size = [], max(len(title) for title, _, _ in groups)
        for title, text, color in groups:
            first, *more = self._wrap(text, indent=size + 5)
            lines += ["  " + badge(f"{title:<{size}}", color) + f"  {first}", *(" " * (size + 6) + line for line in more)]
        return lines

    def _overview(self, steps):
        """The plan in groups, each with its own colour."""
        names = {"pinest-home": "the home page", "pinest-dashboard": "the dashboard", "pinest-watchdog": "the automatic restarts"}
        groups = {"Install": [], "Start": [], "Set up": []}
        for step in steps:
            if step.startswith("Install Pi-hole"):
                lists = step.partition(", and add ")[2]
                groups["Install"].insert(0, f"Pi-hole with {lists}" if lists else "Pi-hole")
            elif step.startswith("Install "):
                groups["Install"].append(step.removeprefix("Install "))
            elif step.startswith("Start or restart "):
                name = step.removeprefix("Start or restart ")
                groups["Start"].append(names.get(name, name))
            else:
                text = ("unused services off" if step.startswith("Turn off ") else "Pi-hole's settings" if step.startswith("Pi-hole's ") else "the web server" if "pinest's sites" in step
                        else "your password" if step == "Set your password"
                        else step.removeprefix("Write ") if step.startswith("Write ") else step[0].lower() + step[1:])
                if text not in groups["Set up"]:
                    groups["Set up"].append(text)
        return self._groups([(title, ", ".join(items), color)
                             for (title, items), color in zip(groups.items(), (ORANGE, TEAL, PINK)) if items])

    def install(self, installer, work):
        run_steps(installer, work, "Installing", installer.STEPS, self.terminal)

    # ── Drawing ───────────────────────────────────────────────────────────

    def _show(self, label, question, help, body, problem, keys):
        lines = []
        if label:
            if self.number != 1:
                lines.append("")
            count = f"{self.number} of {self.total}" if self.total else ""
            lines.append("  " + badge(label, self.accent) + style(f"  {count}", MUTED))
        lines += [style(f"  {line}", bold=True) for line in self._wrap(question)] if question else []
        lines += [style(f"  {line}", MUTED) for line in self._wrap(help)] if help else []
        lines += ["", *body, ""] if question else [*body, ""]
        lines += [f"  {style(line, RED, bold=True)}" for line in self._wrap("✘ " + problem, rest="  ")] if problem else []
        self.terminal.draw([*lines, style(f"  {keys}", MUTED)])

    def _answered(self, label, text):
        self.terminal.keep([f"  {style('✔', GREEN, bold=True)} {style(f'{label:<13}', MUTED)}{style(text, bold=True)}"] if label and text else [])

    def _field(self, value, typed, active=True, room=34):
        value = value[-room:]
        cursor = style(" ", on=self.accent) if active else style(" ", on=237)
        return "  " + style(f" {value}", LIGHT if typed else 250, 237) + cursor + style(" " * (room - len(value)), on=237)

    def _wrap(self, text, first="", rest="", indent=0):
        width = self.terminal.size()[0] - 4 - indent
        return textwrap.wrap(text, width, initial_indent=first, subsequent_indent=rest, break_on_hyphens=False) or [""]

    def _key(self):
        pressed = self.terminal.key()
        if pressed == "end":
            self.terminal.keep([])
            raise Stopped("Stopped. Nothing was changed.")
        return pressed


# ── Progress ──────────────────────────────────────────────────────────────

class Spinner:
    """Draws again and again while something else works. lines(frame, seconds) gives what to show."""

    def __init__(self, terminal, lines):
        self.terminal, self.lines = terminal, lines
        self.stop, self.lock = threading.Event(), threading.Lock()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        frame = 0
        while not self.stop.wait(0.1):
            frame += 1
            self.draw(frame)

    def draw(self, frame=0):
        with self.lock:
            self.terminal.draw(self.lines(SPINNER[frame % len(SPINNER)], time.monotonic() - self.began))

    def __enter__(self):
        self.began = time.monotonic()
        self.draw()
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        self.finish()

    def finish(self):
        self.terminal.keep([])


class Progress(Spinner):
    """The steps of an installation, from what the installer says: "== Title" begins one, the rest belongs to it."""

    def __init__(self, terminal, title, steps):
        super().__init__(terminal, self._lines)
        self.title, self.steps = title, [[name, weight, "", None, None] for name, weight in steps]   # name, weight, detail, began, took
        self.now, self.notes, self.failed, self.broken = None, [], False, None

    def say(self, text):
        with self.lock:
            if text.startswith("== "):
                if text.startswith(f"== {GOING_BACK}"):
                    self.broken = self.now
                self._end_step()
                name = text[3:]
                self.now = next((s for s in self.steps if s[0] == name), None)
                if not self.now:
                    self.now = [name, 1, "", None, None]
                    self.steps.append(self.now)
                self.now[3] = time.monotonic()
            elif "Note: " in text or text.startswith("Everything answers"):
                self.notes.append(text)
            elif self.now:
                self.now[2] = text.removesuffix(" (this can take a few minutes)")

    def _end_step(self):
        if self.now and self.now[4] is None:
            self.now[4] = time.monotonic() - self.now[3]

    def _lines(self, frame, seconds):
        width = self.terminal.size()[0]
        lines = [f"  {badge(self.title, ORANGE)}  {style(duration(seconds), MUTED)}", "", "  " + self._bar(min(width - 12, 52)), ""]
        for index, step in enumerate(self.steps):
            name, _, detail, began, took = step
            color = ACCENTS[index % len(ACCENTS)]
            if step is self.broken:
                lines.append(f"  {style('✘', RED, bold=True)} {style(name, RED, bold=True)}")
            elif took is not None:
                lines.append(f"  {style('✔', GREEN, bold=True)} {name:<24}" + style(duration(took) if took >= 1 else "", MUTED))
            elif step is self.now and self.failed:
                lines.append(f"  {style('✘', RED, bold=True)} {style(name, RED, bold=True)}")
            elif step is self.now:
                room = width - 30
                detail = detail if len(detail) <= room else detail[:room - 1] + "…"
                lines.append(f"  {style(frame, color, bold=True)} {style(f'{name:<24}', color, bold=True)}{style(detail, MUTED)}")
            else:
                lines.append(style(f"  · {name}", MUTED))
        return lines

    def _bar(self, width):
        done = 0
        for _, weight, _, began, took in self.steps:
            # Nobody knows how long a step takes, so within one it only gets slower.
            done += weight if took is not None else 0 if began is None else weight * 0.9 * (1 - math.exp((began - time.monotonic()) / (weight * 6)))
        share = done / sum(s[1] for s in self.steps)
        full = round(share * width)
        cells = "".join(style("━", WARM_TO_GREEN[i * len(WARM_TO_GREEN) // width], bold=True) for i in range(full))
        return cells + style("━" * (width - full), 238) + style(f"  {share:4.0%}", bold=True)

    def __exit__(self, kind, *_):
        with self.lock:
            self.failed = kind is not None and not (self.broken and self.now[2] == WORKS_AGAIN)
            if not self.failed:
                self._end_step()
        super().__exit__()

    def finish(self):
        self.terminal.keep([*self._lines(" ", time.monotonic() - self.began), ""])
        for note in self.notes:
            good = note.startswith("Everything answers, and")
            mark = style("✔", GREEN, bold=True) if good else style("!", YELLOW, bold=True)
            first, *more = textwrap.wrap(note, self.terminal.size()[0] - 6)
            self.terminal.keep([f"  {mark} {first}", *(f"    {line}" for line in more)])


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"


def run_steps(installer, work, title, steps, terminal=None):
    """Runs installer.apply or installer.undo with progress on the screen."""
    terminal = terminal or Terminal()
    before = installer.say
    with terminal.quiet(), Progress(terminal, title, steps) as progress:
        installer.say = progress.say
        try:
            work()
        finally:
            installer.say = before
