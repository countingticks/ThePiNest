"""Usage:
  sudo pinest setup              asks a few questions and sets everything up. Run it again to change something
  pinest router                  shows what to change in your router
  pinest doctor                  tests everything, and says how to solve what's wrong
  pinest apply --check           shows what would change, changes nothing
  sudo pinest apply              applies /etc/pinest/pinest.toml. Safe to run again
  sudo pinest update             installs the newest release of ThePiNest. It never does that by itself
  sudo pinest undo               puts back what pinest changed. Pi-hole and other programs stay installed
  sudo pinest uninstall          removes ThePiNest and everything it installed
  sudo pinest password admin     sets one password for the dashboard and Pi-hole's page
  sudo pinest password pihole    gives the dashboard Pi-hole's app password
  pinest generate SETTINGS FOLDER    writes the generated files into a folder, to look at
"""

import os
import subprocess
import sys
from pathlib import Path

from . import VERSION, apart, dns, network, setup, terminal
from .doctor import PROBLEM, Doctor, report
from .generate import PASSWORDS, USER, generate
from .install import NEEDS_SUDO, PIHOLE_PASSWORD, Installer, InstallError
from .machine import Machine
from .parts import ROOT, PartError, base_parts
from .settings import Settings, SettingsError, load
from .uninstall import Uninstaller
from .update import REPO, Updater, finish, is_newer, newest

SETTINGS = setup.SETTINGS


def main(args):
    any_machine = "--any-machine" in args      # for testing on something that isn't a Pi
    args = [a for a in args if a != "--any-machine"]

    def installer():
        return Installer(Machine(), load(SETTINGS), any_machine=any_machine)

    try:
        match args:
            case ["generate", source, folder]:
                return write_files(load(source), Path(folder))
            case ["setup"]:
                return need_root() or run_setup(any_machine)
            case ["router"]:
                return router(Machine(), load(SETTINGS))
            case ["doctor"]:
                apart.check_free()
                return doctor(installer())
            case ["apply", "--check"]:
                apart.check_free()
                return check(installer())
            case ["apply"]:
                return need_root() or apply(installer())
            case ["update"]:
                return need_root() or update(any_machine)
            case ["update", "--finish"] if os.geteuid() == 0:      # only for the version before this one
                return finish(installer)
            case ["--version"]:
                print(f"pinest {VERSION}")
                return 0
            case ["undo"] | ["undo", "--yes"]:
                return need_root() or undo(installer(), "--yes" in args)
            case ["uninstall"] | ["uninstall", "--yes"]:
                return need_root() or uninstall(any_machine, "--yes" in args)
            case ["password", ("admin" | "pihole") as which]:
                return need_root() or password(which)
        print(terminal.paint_help(__doc__) if terminal.capable() else __doc__)
        return 0 if args in ([], ["help"], ["--help"], ["-h"]) else 2
    except SettingsError as exc:
        fail("\n".join(["These settings can't be used yet:", *(f"  - {problem}" for problem in exc.problems)]))
    except (InstallError, PartError) as exc:
        fail(f"\n{exc}")
    except setup.Stopped as exc:
        show(str(exc))
    except KeyboardInterrupt:
        show("\nStopped. If it had already started changing things, run the same command again to finish it.")
    return 1


def need_root():
    if os.geteuid() == 0:
        apart.check_free()
        return 0
    fail(f"Run it with sudo: sudo pinest {' '.join(sys.argv[1:])}")
    return 1


def run_setup(any_machine):
    machine = Machine()

    def set_password(chosen, pihole_too):
        if save_password(chosen, pihole_too):
            return "Your password couldn't be saved everywhere. To set it again: sudo pinest password admin"
        return "" if pihole_too else "Pi-hole's page keeps its own password."
    try:
        installer = setup.run(machine, lambda s: Installer(machine, s, any_machine=any_machine), load, asker(), dns,
                              set_password, apart.start)
    except KeyboardInterrupt:
        show("\nStopped. If it had already started changing things, go on with: sudo pinest setup")
        return 1
    except InstallError as exc:
        fail(f"\n{exc}\n\nWhen that's solved, go on with: sudo pinest setup")
        return 1
    settings = installer.settings
    show("\nThe Pi is ready. Now the router.\n")
    router(machine, settings)
    show(pages(settings, "After that, your pages are at:"))
    if installer.restart_needed:
        offer_restart()
    return 0


def offer_restart():
    print()
    try:
        now = asker().yes("Some settings start working after a restart. Restart the Pi now? It takes about a minute", False,
                          label="Restart", answers=("Now", "Later"))
    except setup.Stopped:
        now = False
    if now:
        show("Restarting. After that, run: pinest doctor")
        subprocess.run(["systemctl", "reboot"])
    else:
        show("Restart it when it suits you: sudo reboot")


def asker():
    return terminal.ColourfulQuestions() if terminal.capable() else setup.Questions()


def show(text):
    print(terminal.paint(text) if terminal.capable() else text)


def fail(text):
    print(terminal.paint_error(text) if terminal.capable() else text)


def wait(text, work):
    """For what takes a few seconds. Only the colourful version says so."""
    if not terminal.capable():
        return work()
    print()
    return asker().busy(text, work)


def work(installer, run, title, steps):
    run = apart.start(installer, run)
    if terminal.capable():
        terminal.run_steps(installer, run, title, steps)
    else:
        run()


def pages(settings, title):
    """Where everything is, and how to sign in."""
    lines = [title, f"  Home page   http://{settings.domain}"]
    if settings.dashboard:
        lines.append(f"  Dashboard   http://dashboard.{settings.domain}")
    lines.append(f"  Pi-hole     http://pihole.{settings.domain}")
    if Path(PIHOLE_PASSWORD).exists():
        lines.append(f"Pi-hole has a random password: sudo cat {PIHOLE_PASSWORD}")
    if Path(PASSWORDS, "password").exists():
        lines.append("Sign in with the password you chose. Forgot it? sudo pinest password admin")
    elif settings.dashboard or Path(PIHOLE_PASSWORD).exists():
        lines.append("To choose your own password: sudo pinest password admin")
    return "\n".join(lines)


def router(machine, settings):
    second = wait("Looking at your network...", lambda: network.second_dns(settings, dns))
    mac = next((c.mac for c in network.cards(machine) if c.name == settings.interface), "")
    show(network.router_steps(settings, mac, second))
    return 0


def doctor(installer):
    found = wait("Testing everything...", Doctor(installer).run)
    show(report(found))
    return 1 if any(level == PROBLEM for level, _, _ in found) else 0


def check(installer):
    found, steps = wait("Comparing...", lambda: (installer.problems(), installer.plan()))
    if found:
        show("Not yet: this has to be solved first\n" + "".join(f"  - {p}\n" for p in found))
    if steps == [NEEDS_SUDO]:
        show(f"Nothing to change, as far as can be seen. {NEEDS_SUDO}")
    elif steps:
        show("This would change:\n" + "".join(f"  - {s}\n" for s in steps) + "\nNothing was changed.")
    else:
        show("Everything is as the settings say. Nothing to change.")
    return 1 if found else 0


def apply(installer):
    work(installer, installer.apply, "Applying", installer.STEPS)
    show(pages(installer.settings, "\nDone. Once your devices use the Pi for DNS, your pages are at:"))
    if installer.restart_needed:
        show("To finish, restart the Pi: sudo reboot")
    return 0


def update(any_machine):
    machine = Machine()
    known = machine.state or machine.read(SETTINGS) is not None
    settings = load(SETTINGS) if known else Settings("192.168.1.2", "eth0", "192.168.1.1")
    installer = Installer(machine, settings, any_machine=any_machine)
    version = wait("Looking for a new release...", newest)
    updater = Updater(installer, version or VERSION, ["--any-machine"] if any_machine else [])
    new = is_newer(updater.version)
    if not new and not updater.unfinished():
        if version is None:
            why = "Nothing was changed, because GitHub didn't say which release is the newest.\nTry again later: sudo pinest update"
            updater.record.write(state="failed", to=None, error=why)
            raise InstallError(why)
        show(f"You have the newest release. It's {VERSION}.")
        return 0
    if updater.goes_back():
        show("The last update didn't work, and going back was interrupted. This finishes it.\n")
    elif new:
        show(f"From {VERSION} to {version}. What's new: https://github.com/{REPO}/releases/tag/v{version}\n")
    work(installer, updater.run, "Updating", updater.steps())
    show(f"\nUpdated. This is {updater.version if new else VERSION} now." + ("" if updater.applies else " To set it up: sudo pinest setup"))
    if installer.restart_needed:
        show("To finish, restart the Pi: sudo reboot")
    return 0


def undo(installer, sure):
    if terminal.capable():
        print()
    if not sure and not asker().agree("Puts the Pi back how it was before", [
            ("Stops", "the home page and the dashboard"), ("Puts back", "the settings pinest changed"),
            ("Stays", "Pi-hole and the other programs, your settings, your password and the dashboard's history")], "Undo"):
        raise setup.Stopped("Stopped. Nothing was changed.")
    work(installer, installer.undo, "Undoing", installer.UNDO_STEPS)
    if installer.pihole_moved():
        show(f"\nPi-hole still works. Its page is at http://{installer.settings.ip}:8081/admin")
    show("\nUndone. To set it up again: sudo pinest setup\nTo remove the programs too: sudo pinest uninstall")
    if installer.restart_needed:
        show("To finish, restart the Pi: sudo reboot")
    return 0


def uninstall(any_machine, sure):
    machine, q = Machine(), asker()
    try:
        settings = load(SETTINGS)
    except SettingsError:      # gone or broken, and that shouldn't keep anyone from removing it
        settings = None
    installer = Installer(machine, settings or Settings("192.168.1.2", "eth0", "192.168.1.1"), any_machine=any_machine)
    remover = Uninstaller(installer)
    ours = remover.has_our_pihole()
    pihole = ours and (sure or q.yes("Remove Pi-hole too? Its blocklists, settings and history go with it", label="Pi-hole",
                                     answers=("Remove it", "Keep it")))
    if pihole and settings and not sure:
        given = network.handed_out_dns(machine, settings.interface)
        if given and set(given[0]) == {settings.ip} and not q.yes(
                "Your router gives your devices only this Pi for DNS, so they'd lose the internet. Have you changed that in the router?",
                False, label="Router", answers=("Changed", None)):
            raise setup.Stopped("Stopped. Nothing was changed. First take the Pi out of the DNS settings in your router.")
    named, along = wait("Looking at what can go...", lambda: remover.choose(pihole))
    stays = [*(["Pi-hole"] if installer.pihole_installed() and not pihole else []),
             *(f"{name}, because {why}" for name, why in remover.kept.items()), "everything that was here before"]
    programs = ["Pi-hole" if p == "pihole-meta" else p for p in reversed(named)]
    if along:
        programs.append(f"{len(along)} packages that came with them")
    groups = [("Removes", ", ".join(["the home page", "the dashboard", *programs])),
              ("Deletes", "the settings, the password and the dashboard's history" + (", and Pi-hole's lists and history" if pihole else "")),
              ("Puts back", "the settings of the Pi that pinest changed"), ("Stays", ", ".join(stays))]
    if not sure and not q.agree("This can't be undone", groups, "Uninstall", [f"Remove {p}" for p in [*named, *along]]):
        raise setup.Stopped("Stopped. Nothing was changed.")
    work(installer, remover.run, "Uninstalling", remover.STEPS)

    lines = ["", "ThePiNest is gone.", ""]
    if pihole and settings:
        lines += [f"Your router. Open http://{settings.router} and take the Pi out again:",
                  f"  - Remove {settings.ip} from the DNS servers. Empty or automatic is fine",
                  "  - The reserved address can stay, or go if you don't need it",
                  "Then turn Wi-Fi off and on again on your devices.", ""]
    elif settings and installer.pihole_moved():
        lines += [f"Pi-hole still works. Its page is at http://{settings.ip}:8081/admin",
                  "To choose a new password for it: sudo pihole setpassword", ""]
    if "caddy" in remover.kept:
        lines.append("Caddy is off now. To use it for your own sites: sudo systemctl enable --now caddy")
    if installer.restart_needed:
        lines.append("To finish, restart the Pi: sudo reboot")
    show("\n".join(lines).rstrip("\n"))
    return 0


def password(which):
    if not Path(PASSWORDS).is_dir():
        raise InstallError("There's nothing to set a password for yet. First run: sudo pinest setup")
    q = asker()
    return admin_password(q) if which == "admin" else app_password(q)


def admin_password(q):
    chosen = q.new_password("the dashboard and Pi-hole")
    # Nobody knows a random one, so then there's nothing to ask.
    too = Path(PIHOLE_PASSWORD).exists() or q.yes("Use it for Pi-hole's page too?", label="Pi-hole", answers=("The same password", "Keeps its own"))
    failed = wait("Saving...", lambda: save_password(chosen, too))
    if failed and too:
        fail("Pi-hole's page keeps its old password, because Pi-hole didn't take this one. The dashboard has the new one, so they're "
             "separate now. To try again: sudo pinest password admin")
        return 1
    if failed:
        raise InstallError("The password couldn't be saved.")
    show(f"\nSaved. {'The dashboard and Pi-hole have' if too else 'The dashboard has'} the new password. Anyone signed in to the dashboard is signed out.")
    return 0


def app_password(q):
    help = "Made in Pi-hole under Settings, Web interface / API. The dashboard uses it for Pi-hole's numbers."
    while True:
        chosen = q.secret("Pi-hole app password", label="App password", help=help)
        if not chosen:
            show("\nStopped. Nothing was changed.")
            return 1
        result = wait("Trying it...", lambda: run_passwords(["app"], input=chosen.encode()))
        if result != 2:
            break
        help = "Pi-hole refused it. Try again, or leave it empty to stop."
    if result not in (0, 3):
        raise InstallError("The password couldn't be saved.")
    show("\nSaved. " + ("Pi-hole accepts it." if result == 0 else "Pi-hole didn't answer, so it isn't tested."))
    return 0


def save_password(chosen, pihole_too):
    """Through its input, because everyone on the Pi can see the words of a command."""
    return run_passwords(["admin", *(["pihole"] if pihole_too else [])], input=chosen.encode())


def run_passwords(args, **more):
    env = {**os.environ, "DASHBOARD_CONFIG": PASSWORDS, "DASHBOARD_GROUP": USER}
    env.pop("PYTHONSAFEPATH", None)      # the program needs the files next to it
    return subprocess.run([sys.executable, str(ROOT / "base/dashboard/server/passwords.py"), *args], env=env, **more).returncode


def write_files(settings, folder):
    for path, content in sorted(generate(settings, base_parts(settings)).items()):
        target = folder / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
