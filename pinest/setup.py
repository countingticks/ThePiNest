"""pinest setup: finds what it can, asks the rest, shows what will change, and only then starts."""

from dataclasses import replace
from getpass import getpass

from . import network
from .generate import PASSWORDS, PROVIDERS
from .install import PIHOLE_PASSWORD
from .settings import BLOCKLISTS, STRONGER, Settings, SettingsError, check_value, render

SETTINGS = "/etc/pinest/pinest.toml"
MIN_LENGTH, MAX_LENGTH = 10, 200      # of a password, as in base/dashboard/server/auth.py
CHOICES = (("cloudflare", "quad9"), ("cloudflare",), ("quad9",))


class Stopped(Exception):
    """The person said no, or there's nobody to ask."""


def password_problem(password):
    """Why it can't be used, or "" if it can."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return "That's too long."
    if any("\ud800" <= letter <= "\udfff" for letter in password):      # half a character, from a terminal in another encoding
        return "One of these characters can't be used here. Try another one."
    return ""


class Questions:
    """The plain version, which works everywhere. terminal.py has the colourful one, with the same methods. label is a short name
    for a question, for there."""

    def __init__(self, ask=input, say=print, ask_hidden=getpass):
        self._ask, self.say, self._ask_hidden = ask, say, ask_hidden

    def start(self, total):
        self.say("ThePiNest sets up ad blocking, encrypted DNS, a home page and a dashboard on this Pi.")
        self.say("Nothing changes until you've seen the whole list. Press Enter to accept what's between brackets.")

    def step(self):
        """The next question of the total."""
        self.say("")

    def text(self, question, default, key, label="", help=""):
        if help:
            self.say(help)
        while True:
            answer = self._read(f"{question} [{default}]: " if default else f"{question}: ") or default
            try:
                return check_value(key, answer)
            except ValueError as exc:
                self.say(f"  It {exc}.")

    def yes(self, question, default=True, label="", help="", answers=()):
        if help:
            self.say(help)
        while True:
            answer = self._read(f"{question} [{'Y/n' if default else 'y/N'}]: ").lower()
            if answer in ("", "y", "yes", "n", "no"):
                return default if not answer else answer[0] == "y"
            self.say("  Type y or n.")

    def pick(self, question, options, default=0, label="", help=""):
        self.say(question)
        for number, option in enumerate(options, 1):
            self.say(f"  {number}. {option}")
        while True:
            answer = self._read(f"Number [{default + 1}]: ") or str(default + 1)
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return int(answer) - 1
            self.say(f"  Type a number from 1 to {len(options)}.")

    def new_password(self, pages):
        self.say(f"Choose a password for {pages}. Nothing shows while you type.")
        self.say("It crosses your home network unencrypted, so don't use it anywhere else.")
        while True:
            password = self._read("New password: ", self._ask_hidden)
            problem = password_problem(password)
            if problem:
                self.say(f"  {problem}")
            elif self._read("Again: ", self._ask_hidden) != password:
                self.say("  They don't match. Try again.")
            else:
                return password

    def busy(self, text, work):
        self.say(text)
        return work()

    def done(self, label, text):
        self.say(text)

    def confirm(self, steps):
        self.say("\nThis is what will change on the Pi:")
        for step in steps:
            self.say(f"  - {step}")
        self.say("You can put it back later with: sudo pinest undo")
        return self.yes("\nGo on?")

    def agree(self, title, groups, word, details=()):
        """Before something that takes things away. groups: [(a verb, what)]. word: the button. Enter alone means no."""
        self.say(title)
        for verb, what in groups:
            self.say(f"  {verb}: {what}")
        for line in details:
            self.say(f"  - {line}")
        return self.yes("Go on?", False)

    def secret(self, question, label="", help=""):
        """One hidden answer, which may be empty."""
        if help:
            self.say(help)
        return self._read(f"{question}: ", self._ask_hidden).strip()

    def install(self, installer, work):
        work()

    def _read(self, prompt, ask=None):
        try:
            return ask(prompt) if ask else self._ask(prompt).strip()
        except EOFError:
            raise Stopped("There's nobody to answer the questions. Nothing was changed.") from None


def ask_settings(q, machine, dns, before, logs_in_by_itself, own_pihole=False, http=None):
    """The new Settings. before is what the settings file says now, or None the first time. own_pihole: it was here before pinest."""
    found = network.cards(machine)
    card = found[0] if found else None
    q.start(6 + (len(found) > 1) + logs_in_by_itself + (machine.read(f"{PASSWORDS}/password") is None))
    q.step()
    if len(found) > 1:
        names = [f"{c.name} ({c.kind}): {c.ip}" for c in found]
        now = next((i for i, c in enumerate(found) if before and c.name == before.interface), 0)
        card = found[q.pick("This Pi has more than one connection. Which one should it use?", names, now, label="Connection")]
        q.step()
    if card and q.yes(f"This Pi is {card.ip} on {card.name} ({card.kind}), and the router is {card.router}. Is that right?",
                      label="Address", answers=(f"{card.ip} on {card.kind}", None)):
        ip, interface, router = card.ip, card.name, card.router
    else:
        interface = q.text("Network card", card.name if card else "eth0", "interface", label="Network card")
        ip = q.text("Address of the Pi", card.ip if card else "", "ip", label="Address")
        router = q.text("Address of the router", card.router if card else "", "router", label="Router")
        while router == ip:
            q.say("  That's the address of the Pi.")
            router = q.text("Address of the router", "", "router", label="Router")
    settings = replace(before, ip=ip, interface=interface, router=router) if before else Settings(ip, interface, router)

    q.step()
    settings = replace(settings, domain=q.text(
        "Name", settings.domain, "domain", label="Name",
        help="Your pages get a name that only works at home, such as http://home.internal"))

    q.step()
    names = ("Cloudflare and Quad9 together (recommended)", "Only Cloudflare", "Only Quad9")
    settings = replace(settings, providers=CHOICES[q.pick(
        "Who should answer the lookups that aren't blocked?", names, CHOICES.index(settings.providers), label="Lookups")])
    settings = replace(settings, encrypted=encrypted(q, dns, settings))

    q.step()
    settings = replace(settings, blocklists=ask_blocklists(q, settings.blocklists, own_pihole, http))

    q.step()
    settings = replace(settings, dashboard=q.yes(
        "Install the dashboard? It shows how the Pi is doing, and restarts things with a password", settings.dashboard,
        label="Dashboard", answers=("Install it", "Leave it out")))
    q.step()
    bluetooth = q.yes("Do you use Bluetooth on this Pi, for a keyboard for example?", not settings.disable_unused,
                      label="Bluetooth", answers=("Keep it on", "Turn it off"))
    settings = replace(settings, disable_unused=not bluetooth)
    if logs_in_by_itself:
        q.step()
        login = q.yes("The Pi logs in by itself when it starts. Ask for a password instead?", settings.desktop_login == "ask",
                      label="Login", answers=("Ask for a password", "By itself, as now"))
        settings = replace(settings, desktop_login="ask" if login else "keep")
    return settings


def ask_blocklists(q, now, own_pihole, http):
    stronger = (*BLOCKLISTS, STRONGER)
    # The default leaves someone's own Pi-hole as it is.
    options = {"The ones Pi-hole has now" if own_pihole else "Standard (recommended)": BLOCKLISTS,
               "Stronger: blocks more, but may break a page": stronger}
    if now not in options.values():
        options = {f"The {len(now)} in your settings file" if len(now) != 1 else "The one in your settings file": now, **options}
    lists = list(options.values())
    chosen = q.pick("What should be blocked?", [*options, "Add lists of my own"], lists.index(now), label="Blocklists")
    if chosen < len(lists):
        return lists[chosen]
    # On top of what's there, or of the standard one.
    lists, more = list(now), True
    while more:
        address = q.text("Address of the list", "", "blocklist", label="My list")
        works = q.busy("Trying it...", lambda: http(address) == 200)
        if works or q.yes("There's no list at that address right now. Use it anyway?", False, label="My list", answers=("Use it anyway", None)):
            lists += [address] if address not in lists else []
        more = q.yes("Add another one?", False, label="My list", answers=(None, None))
    return tuple(lists)


def encrypted(q, dns, settings):
    """Whether to encrypt, after trying whether the internet provider lets it through."""
    if q.busy("Trying encrypted DNS...", lambda: any(
            dns.reachable(a, 853) for name in settings.providers for a in PROVIDERS[name][0])):
        q.done("Encryption", "It works")
        return True
    q.say("It doesn't get through. Some internet providers block it.")
    if q.yes("Go on without encryption? Blocking ads works the same, but your internet provider can see the names you look up",
             label="Encryption", answers=("Go on without it", None)):
        return False
    raise Stopped("Stopped. Nothing was changed.")


def ask_password(q, machine, settings, installer):
    """(password, whether Pi-hole's page gets it too), or (None, False) when there's nothing to choose. It's asked before
    the installation, so nobody ends up with a Pi-hole whose password they've never seen."""
    if machine.read(f"{PASSWORDS}/password") is not None:
        return None, False
    # A Pi-hole that was here before pinest has a password its owner knows.
    own = (installer.pihole_installed() and machine.read(PIHOLE_PASSWORD) is None
           and not machine.state.get("pihole", {}).get("installed"))
    if own and not settings.dashboard:
        return None, False
    pages = "the dashboard" if own else "the dashboard and Pi-hole" if settings.dashboard else "Pi-hole"
    q.step()
    password = q.new_password(pages)
    return password, not own or q.yes("Pi-hole was already here with its own password. Replace that with this one?", False,
                                      label="Pi-hole", answers=("Use the new password", "Keep its own password"))


def summary(steps):
    """The plan in a few lines: the many small files as one."""
    files = [s for s in steps if s.startswith(("Create /", "Change /"))]
    lines = [s for s in steps if s not in files]
    if files:
        lines.insert(1 if lines else 0, f"Write {len(files)} settings files")
    return lines


def run(machine, installer_for, load, q, dns, set_password, start=lambda installer, work: work):
    """Asks, shows, and applies. Returns the installer that did it. set_password(password, pihole_too) saves the new one, and
    gives a note if there's something to tell. start: see apart.py."""
    try:
        before = load(SETTINGS) if machine.read(SETTINGS) is not None else None
    except SettingsError as exc:
        raise Stopped(f"The settings file {SETTINGS} has a mistake. Correct it, or move it away, and run this again:\n"
                      + "\n".join(f"  - {p}" for p in exc.problems)) from None
    # Any settings do for this question: it only looks at the Pi.
    pi = installer_for(before or Settings("192.168.1.2", "eth0", "192.168.1.1"))
    own_pihole = pi.pihole_installed() and not machine.added()["pihole"]
    settings = ask_settings(q, machine, dns, before, pi.logs_in_by_itself(), own_pihole, pi.http)
    installer = installer_for(settings)

    problems = installer.problems()
    if problems:
        raise Stopped("\nThis has to be solved first:\n" + "\n".join(f"  - {p}" for p in problems) + "\nNothing was changed.")
    password, pihole_too = ask_password(q, machine, settings, installer)
    steps = summary(installer.plan())
    if password:
        steps.append("Set your password")
    if steps and not q.confirm(steps):
        raise Stopped("Stopped. Nothing was changed.")
    save(machine, settings, before)

    def work():      # the password too, so it's also there when the connection is lost
        installer.apply()
        note = password and set_password(password, pihole_too)
        if note:
            installer.say(f"Note: {note}")
    q.install(installer, start(installer, work))
    return installer


def save(machine, settings, before):
    if settings == before:
        return      # keeps the comments someone may have added
    old = machine.read(SETTINGS)
    if old is not None:
        machine.write(f"{SETTINGS}.before-setup", old, 0o644)
    machine.write(SETTINGS, render(settings), 0o644)
