"""Usage:
  sudo pinest setup              asks a few questions and sets everything up. Run it again to change something
  pinest router                  shows what to change in your router
  pinest doctor                  tests everything, and says how to solve what's wrong
  pinest apply --check           shows what would change, changes nothing
  sudo pinest apply              applies /etc/pinest/pinest.toml. Safe to run again
  sudo pinest update             installs the newest release of ThePiNest. It never does that by itself
  sudo pinest update pihole      installs the newest Pi-hole. If it doesn't work here, the one before comes back
  sudo pinest backup             makes one file with your settings, your password and Pi-hole's settings, in the folder you're in
  sudo pinest backup --history    the same, with every lookup Pi-hole remembers, of about three months
  sudo pinest restore FILE       puts a backup back, on this Pi or a new one. It shows what's in it first
  sudo pinest undo               puts back what pinest changed. Pi-hole and other programs stay installed
  sudo pinest uninstall          removes ThePiNest and everything it installed
  pinest apps                    shows the apps you have, and the ones you can install
  sudo pinest install APP        installs an app, or its newer version. APP is its name, or your own folder or file
  sudo pinest address APP NEW    gives an app another web address
  sudo pinest remove APP         removes an app. It asks whether what you saved in it goes too
  pinest new FOLDER              on your computer: starts an app of your own. With --react for a page with React
  pinest try FOLDER              on your computer: runs an app, so you can use it in your browser
  pinest pack FOLDER             on your computer: makes one file of an app, to install on the Pi
  pinest check FOLDER            says whether the app in a folder is right
  sudo pinest password admin     sets one password for the dashboard and Pi-hole's page
  sudo pinest password pihole    gives the dashboard Pi-hole's app password
  pinest generate SETTINGS FOLDER    writes the generated files into a folder, to look at
"""

import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from . import VERSION, apart, apps, asked, backup, dns, network, pihole, setup, store, terminal, writing
from .doctor import PROBLEM, Doctor, report
from .generate import PASSWORDS, USER, generate
from .install import NEEDS_SUDO, PIHOLE_PASSWORD, Installer, InstallError
from .machine import Machine
from .parts import ROOT, PartError, base_parts
from .settings import APP_ID, Settings, SettingsError, check_value, load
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
            case ["update", "pihole"]:
                return need_root() or update_pihole(changer(installer()).i)
            case ["update", "pihole", "--back"] if os.geteuid() == 0:      # only for systemd, see UNIT in pihole.py
                back = installer()
                if pihole.leftovers(back.m):
                    apart.start(back, lambda: pihole.put_back_unfinished(back))()
                return 0
            case ["backup"] | ["backup", "--history"]:
                return need_root() or make_backup(installer(), "--history" in args)
            case ["restore", file] | ["restore", file, "--yes"]:
                return need_root() or restore_backup(any_machine, file, "--yes" in args)
            case ["--version"]:
                print(f"pinest {VERSION}")
                return 0
            case ["undo"] | ["undo", "--yes"]:
                return need_root() or undo(installer(), "--yes" in args)
            case ["uninstall"] | ["uninstall", "--yes"]:
                return need_root() or uninstall(any_machine, "--yes" in args)
            case ["apps", "--asked"] if os.geteuid() == 0:      # only for the apps page
                return do_asked(installer())
            case ["apps"]:
                return list_apps(installer())
            case ["install", what, *more] if options(more) is not None:
                return need_root() or install_app(installer(), what, **options(more))
            case ["address", name, address]:
                return need_root() or change_address(installer(), name, address)
            case ["remove", name] | ["remove", name, "--yes"]:
                return need_root() or remove_app(installer(), name, "--yes" in args)
            case ["new", folder] | ["new", folder, "--react"] | ["new", "--react", folder]:
                return new_app(folder, "--react" in args)
            case ["try", folder]:
                writing.try_out(folder, show)
                return 0
            case ["pack", folder]:
                return pack_app(folder)
            case ["check", folder]:
                return check_app(folder)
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
        lines += [f"  Dashboard   http://{settings.domain}/dashboard", f"  Apps        http://{settings.domain}/apps"]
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


def update_pihole(installer):
    _, new = pihole.versions(installer.m.read(pihole.VERSIONS))
    if not new and not pihole.unfinished(installer.m):
        show("Pi-hole knows of no newer version. It looks for one every day.")
        return 0
    if new:
        show(f"New: {pihole.in_words(new)}. Ad blocking and DNS can stop for a moment. Your devices may use the backup DNS meanwhile.\n")
    work(installer, apps.in_words(pihole.Update(installer).run), "Updating Pi-hole", pihole.STEPS)
    show(f"\nUpdated. Pi-hole is {pihole.in_words(pihole.versions(installer.m.read(pihole.VERSIONS))[0])} now.")
    return 0


def owner():
    """(user, group) of the person behind sudo, who gets the backup."""
    ids = [os.environ.get(name, "") for name in ("SUDO_UID", "SUDO_GID")]
    return tuple(int(n) for n in ids) if all(n.isdigit() for n in ids) else None


def make_backup(installer, history):
    if not backup.in_use(installer):
        raise InstallError("There's nothing to back up yet. First run: sudo pinest setup")
    if pihole.unfinished(installer.m) or backup.unfinished(installer.m):
        raise InstallError("Something was interrupted here and has to be finished first. To see what: pinest doctor")
    target = backup.free_name(".")

    def run():
        installer.say("== Copying")
        backup.make(installer, target, owner(), history)
    work(installer, run, "Making a backup", backup.STEPS)
    user = os.environ.get("SUDO_USER") or "root"
    lines = [f"\nDone. Your backup is {target}", "",
             "Copy it to another device, because this card can break. On your computer, run:", f"  scp {user}@{installer.settings.ip}:{target} .", "",
             "In it: your settings, your links and blocklists, your password as a hash, and Pi-hole's own settings, names, groups and devices."
             + (" Also its history: every website that was looked up at home, and by which device." if history else ""),
             "Not in it: apps and what you saved in them, " + ("" if history else "Pi-hole's history, ") + "your own sites in Caddy's file, Wi-Fi, and programs you installed yourself.",
             "It isn't encrypted, so keep it where only you can read it."]
    show("\n".join(lines))
    return 0


def restore_backup(any_machine, file, sure):
    machine, source, q = Machine(), Path(file).absolute(), asker()
    saved = backup.read(source)
    now = load(SETTINGS) if machine.read(SETTINGS) is not None else None

    def installer_for(settings):
        return Installer(machine, settings, any_machine=any_machine)
    settings = backup.settings_here(saved, machine, now)
    going_on = backup.unfinished(machine)
    if settings.encrypted:
        settings = replace(settings, encrypted=setup.encrypted(q, dns, settings))
    installer = installer_for(settings)
    used, safety = backup.in_use(installer) and not going_on, backup.free_name(".")
    gone = [app.id for app in saved.settings.apps if app.id not in {a.id for a in settings.apps}]
    groups = [("From", f"{saved.made}, made by ThePiNest {saved.about['version']}"),
              ("Puts back", "the settings, links and blocklists, " + ("the password, " if saved.password else "") + "and Pi-hole's own settings, names, groups and devices" + (", with its history" if saved.history else "")),
              *([("Replaces", "what this Pi has of those now. What you changed after the backup is gone"),
                 ("First", f"makes a backup of how it is now: {safety}")] if used else []),
              ("Stays", f"the address {settings.ip} on {settings.interface}" + (", and your apps" if used and saved.history else ", your apps, and Pi-hole's history" if used else ""))]
    if not sure and not q.agree("Goes on with a restore that was interrupted" if going_on else "Puts this backup back", groups, "Restore"):
        raise setup.Stopped("Stopped. Nothing was changed.")
    restore = backup.Restore(installer, saved, source, safety, owner(), installer_for)
    work(installer, restore.run, "Restoring", restore.steps())
    show(pages(settings, "\nRestored. Your pages are at:"))
    if used:
        show(f"\nHow it was before is in {safety}")
    if gone:
        show(f"\nNote: apps aren't in backups yet. You had these, and can install them again: {', '.join(gone)}")
    if settings.ip != saved.settings.ip or not used:
        show("\nNow the router.\n")
        router(machine, settings)
    show("")
    found = wait("Testing everything...", Doctor(installer).run)
    show(report(found))
    if installer.restart_needed:
        offer_restart() if not sure else show("To finish, restart the Pi: sudo reboot")
    return 1 if any(level == PROBLEM for level, _, _ in found) else 0


def options(args):
    """--address NAME and --yes, or None when it's something else."""
    match args:
        case []:
            return {}
        case ["--yes", *more] if (found := options(more)) is not None:
            return found | {"sure": True}
        case ["--address", address, *more] if (found := options(more)) is not None:
            return found | {"address": address}


def list_apps(installer):
    try:
        listed, problem = wait("Asking GitHub for the list of apps...", store.listed), ""
    except apps.AppError as exc:
        listed, problem = [], str(exc)
    newest = {app["id"]: app["version"] for app in listed}
    have, lines = {app.id for app, _ in installer.apps}, []
    if installer.apps:
        lines += ["Installed:"]
        for app, address in installer.apps:
            own = apps.origin(installer.m, app.id) == apps.OWN
            lines.append(f"  - {app.name} {app.version}{', your own' if own else ''}: http://{address}.{installer.settings.domain}")
            if not own and app.id in newest and is_newer(newest[app.id], app.version):
                lines.append(f"    There's a newer one, {newest[app.id]}: sudo pinest install {app.id}")
        lines.append("")
    lines += [f"Note: {note}" for note in installer.app_notes]
    others = [app for app in listed if app["id"] not in have]
    if others:
        lines += ["You can install:"]
        for app in others:
            lines += [f"  - {app['name']} {app['version']}, by {app['author']}. {app['description']}", f"    sudo pinest install {app['id']}"]
    elif not problem:
        lines.append("There are no other apps yet.")
    show("\n".join([*lines, *([problem] if problem else [])]).strip("\n"))
    return 0


def changer(installer):
    if not installer.m.state:
        raise InstallError("Apps need the rest of ThePiNest first. Run: sudo pinest setup")
    return apps.Changer(installer, SETTINGS, load, lambda machine, settings: Installer(machine, settings, any_machine=installer.any_machine))


def do_asked(installer):
    asked.run(installer, changer(installer))
    return 0


def install_app(installer, what, address=None, sure=False):
    change, settings, machine = changer(installer), installer.settings, installer.m
    own = "/" in what or what.startswith(".") or what.endswith(".tar.gz")
    if own:
        files, came_from, listed = store.unpack_file(what) if what.endswith(".tar.gz") else apps.read_folder(what), apps.OWN, []
        try:
            listed = store.listed(timeout=5)
        except apps.AppError:
            pass      # it only helps to choose a free address
    else:
        listed, came_from = wait("Asking GitHub for the list of apps...", store.listed), apps.REPOSITORY
        entry = next((app for app in listed if app["id"] == what), None)
        if entry is None:
            raise InstallError(f"There's no app called {what}. To see them: pinest apps\nFor your own, name its folder: sudo pinest install ./{what}")
        files = wait(f"Downloading {entry['name']}...", lambda: store.download(entry))
    app = apps.check_files(files)
    before = apps.origin(machine, app.id)
    if before and before != came_from:
        raise InstallError(f"You already have {app.name} from {'your own folder' if before == apps.OWN else 'the repository'}. To change to this one, "
                           f"first run: sudo pinest remove {app.id}. What you saved in it stays.")
    if not apps.memory_limits(machine):
        raise InstallError("Apps need memory limits, and those start working after a restart of the Pi. Run: sudo reboot")
    now = next((a.address for a in settings.apps if a.id == app.id), None)
    address = choose_address(app, address or now or (app.address if sure else None), settings, listed)
    installed = next((a for a, _ in installer.apps if a.id == app.id), None)
    groups = [("Puts" if not installed else "Changes", f"{app.name} {app.version}" + (f", from {installed.version}" if installed else "")),
              ("Address", f"http://{address}.{settings.domain}"),
              ("From", "your own folder. Nobody checked it for you" if own else f"{app.author}, checked by ThePiNest"),
              ("May", f"keep its own data, and use {app.memory} MB of memory"),
              ("May not", "use the internet, reach other devices or programs, or see other files")]
    show(f"\n{facts(groups)}\n")
    if not sure and not asker().yes("Install it?", True, label="Install", answers=("Install", "Stop")):
        raise setup.Stopped("Stopped. Nothing was changed.")
    work(installer, apps.in_words(lambda: change.install(files, address, came_from)), "Installing", installer.STEPS)
    show(f"\nDone. {app.name} is at http://{address}.{settings.domain} and on your apps page.")
    return 0


def facts(groups):
    size = max(len(name) for name, _ in groups)
    return "\n".join(f"  {name:<{size}}  {text}" for name, text in groups)


def choose_address(app, address, settings, listed):
    """address: the one that's wanted. Without it, it asks."""
    while True:
        chosen = address or asker().text(f"Its address, before .{settings.domain}", app.address, "app_address", label="Address")
        try:
            why = apps.free_address(check_value("app_address", chosen), app.id, settings, listed)
        except ValueError as exc:
            why = str(exc)
        if not why:
            return chosen
        if address:
            raise InstallError(f"Nothing was changed. The address {address} {why}.")
        show(f"  {chosen} {why}.")


def known_app(installer, name):
    machine = installer.m
    if not re.fullmatch(APP_ID, name) or not (any(a.id == name for a in installer.settings.apps)
                                              or name in apps.folders(machine, apps.CODE) + apps.folders(machine, apps.DATA)):
        raise InstallError(f"There's no app called {name} here. To see them: pinest apps")


def change_address(installer, name, address):
    change = changer(installer)
    known_app(installer, name)
    app = next((app for app, _ in installer.apps if app.id == name), None)
    if app is None:
        raise InstallError(f"{name} isn't installed. To install it: sudo pinest install {name}")
    try:
        listed = store.listed(timeout=5)
    except apps.AppError:
        listed = []
    address = choose_address(app, address, installer.settings, listed)
    work(installer, apps.in_words(lambda: change.change_address(name, address)), "Changing", installer.STEPS)
    show(f"\nDone. {app.name} is at http://{address}.{installer.settings.domain} now.")
    return 0


def remove_app(installer, name, sure):
    change = changer(installer)
    known_app(installer, name)
    called = next((app.name for app, _ in installer.apps if app.id == name), name)
    saved = name in apps.folders(installer.m, apps.DATA)
    data = saved and not sure and asker().yes(f"Delete what you saved in {called} too? That can't be undone", False, label="Data",
                                              answers=("Delete it", "Keep it"))
    groups = [("Removes", called), *([("Deletes" if data else "Stays", "what you saved in it")] if saved else [])]
    if not sure and not asker().agree(f"Removes {called} from the Pi", groups, "Remove"):
        raise setup.Stopped("Stopped. Nothing was changed.")
    work(installer, apps.in_words(lambda: change.remove(name, data)), "Removing", installer.STEPS)
    show(f"\nDone. {called} is gone." + (f" What you saved in it is still there, for when you install it again: {apps.DATA}/{name}" if saved and not data else ""))
    return 0


def new_app(folder, react):
    writing.new(folder, react)
    show(f"Done. Your app is in {folder}, and it already works. To try it: python -m pinest try {folder}\nHow everything works is in docs/apps.md.")
    return 0


def pack_app(folder):
    app, path = writing.pack(folder)
    show(f"Done. {app.name} {app.version} is in {path}. Copy that file to the Pi, and there run: sudo pinest install ./{path.name}")
    return 0


def check_app(folder):
    app = apps.check_files(apps.read_folder(folder))
    show(f"Done. {app.name} {app.version} is right. To try it on the Pi: sudo pinest install {folder if '/' in folder else './' + folder}")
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
    has_apps = apps.folders(machine, apps.CODE) or apps.folders(machine, apps.DATA)
    groups = [("Removes", ", ".join(["the home page", "the dashboard", *programs])),
              ("Deletes", "the settings, the password and the dashboard's history" + (", and your apps with everything saved in them" if has_apps else "") + (", and Pi-hole's lists and history" if pihole else "")),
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
