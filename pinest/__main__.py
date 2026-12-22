"""Usage:
  sudo pinest setup              asks a few questions and sets everything up. Run it again to change something
  pinest router                  shows what to change in your router
  pinest doctor                  tests everything, and says how to solve what's wrong
  pinest apply --check           shows what would change, changes nothing
  sudo pinest apply              applies /etc/pinest/pinest.toml. Safe to run again
  sudo pinest undo               puts back what pinest changed. Pi-hole and other programs stay installed
  sudo pinest password admin     sets one password for the dashboard and Pi-hole's page
  sudo pinest password pihole    gives the dashboard Pi-hole's app password
  pinest generate SETTINGS FOLDER    writes the generated files into a folder, to look at
"""

import os
import subprocess
import sys
from pathlib import Path

from . import dns, network, setup, terminal
from .doctor import PROBLEM, Doctor, report
from .generate import PASSWORDS, USER, generate
from .install import NEEDS_SUDO, PIHOLE_PASSWORD, Installer, InstallError
from .machine import Machine
from .parts import ROOT, PartError, base_parts
from .settings import SettingsError, load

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
                return doctor(installer())
            case ["apply", "--check"]:
                return check(installer())
            case ["apply"]:
                return need_root() or apply(installer())
            case ["undo"] | ["undo", "--yes"]:
                return need_root() or undo(installer(), "--yes" in args)
            case ["password", ("admin" | "pihole") as which]:
                return need_root() or password(which)
        print(__doc__)
        return 0 if args in ([], ["help"], ["--help"], ["-h"]) else 2
    except SettingsError as exc:
        print("These settings can't be used yet:")
        for problem in exc.problems:
            print(f"  - {problem}")
    except (InstallError, PartError) as exc:
        print(f"\n{exc}")
    except setup.Stopped as exc:
        print(exc)
    except KeyboardInterrupt:
        print("\nStopped halfway. Run the same command again to finish it.")
    return 1


def need_root():
    if os.geteuid() == 0:
        return 0
    print("Run it with sudo.")
    return 1


def run_setup(any_machine):
    machine = Machine()
    notes = []
    questions = terminal.ColourfulQuestions() if terminal.capable() else setup.Questions()

    def set_password(chosen, pihole_too):
        if first_password(chosen, pihole_too):
            notes.append("Your password couldn't be saved everywhere. To set it again: sudo pinest password admin")
        elif not pihole_too:
            notes.append("Pi-hole's page keeps its own password.")
    try:
        installer = setup.run(machine, lambda s: Installer(machine, s, any_machine=any_machine), load, questions, dns,
                              set_password)
    except KeyboardInterrupt:
        print("\nStopped. If it had already started changing things, go on with: sudo pinest setup")
        return 1
    except InstallError as exc:
        show(f"\n{exc}\n\nWhen that's solved, go on with: sudo pinest setup")
        return 1
    settings = installer.settings
    show("\nThe Pi is ready. Now the router.\n")
    router(machine, settings)
    show("\n".join([pages(settings, "After that, your pages are at:"), *notes]))
    if installer.restart_needed:
        show("Restart the Pi once, for the settings that need it: sudo reboot")
    return 0


def show(text):
    print(terminal.paint(text) if terminal.capable() else text)


def work(installer, run, title, steps):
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
    mac = next((c.mac for c in network.cards(machine) if c.name == settings.interface), "")
    show(network.router_steps(settings, mac, network.second_dns(settings, dns)))
    return 0


def doctor(installer):
    found = Doctor(installer).run()
    show(report(found))
    return 1 if any(level == PROBLEM for level, _, _ in found) else 0


def check(installer):
    found, steps = installer.problems(), installer.plan()
    if found:
        print("It can't be applied yet:")
        print("".join(f"  - {p}\n" for p in found))
    if steps == [NEEDS_SUDO]:
        print(f"Nothing to change, as far as can be seen. {NEEDS_SUDO}")
    elif steps:
        print("This would change:")
        print("".join(f"  - {s}\n" for s in steps) + "\nNothing was changed.")
    else:
        print("Nothing to change: everything is as the settings say.")
    return 1 if found else 0


def apply(installer):
    work(installer, installer.apply, "Applying", installer.STEPS)
    show(pages(installer.settings, "\nDone. Once your devices use the Pi for DNS, your pages are at:"))
    if installer.restart_needed:
        print("To finish, restart the Pi: sudo reboot")
    return 0


def undo(installer, sure):
    print("This stops the home page and the dashboard, and puts back the settings pinest changed.")
    print("Pi-hole and the other programs stay installed. Your settings, passwords and the dashboard's history stay too.")
    if not sure and input("Go on? Type yes: ").strip().lower() != "yes":
        print("Nothing was changed.")
        return 1
    work(installer, installer.undo, "Undoing", installer.UNDO_STEPS)
    if installer.pihole_moved():
        print(f"\nPi-hole still works. Its page is at http://{installer.settings.ip}:8081/admin")
    print("\nUndone. To remove what's left: sudo rm -r /opt/pinest /etc/pinest /var/lib/pinest-dashboard /usr/local/bin/pinest")
    if installer.restart_needed:
        print("To finish, restart the Pi: sudo reboot")
    return 0


def password(which):
    return run_passwords([which])


def first_password(chosen, pihole_too):
    """Through its input, because everyone on the Pi can see the words of a command."""
    return run_passwords(["first", *(["pihole"] if pihole_too else [])], input=chosen.encode())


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
