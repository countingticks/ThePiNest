#!/usr/bin/env python3
"""Packs every app in apps/ and writes the list of them, into out/apps. Also the check that all apps in the repository pass.

    python tools/package_apps.py           makes out/apps
    python tools/package_apps.py --check   only looks
    python tools/package_apps.py --changed main      only looks whether every app that's different from there has a higher version
    python tools/package_apps.py --publish LIST      makes out/publish from out/apps, with what isn't in LIST yet, the apps.json from before

Apps with a page to build have to be built first, see build_apps.py.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pinest import store  # noqa: E402
from pinest.apps import AppError, check_files, read_folder  # noqa: E402
from pinest.update import is_newer  # noqa: E402

DEMOS = {"notes"}      # only to copy from and for the tests, so nobody can install them from the list


def repository_app(folder):
    """An app has to say more about itself to be in the repository."""
    files = read_folder(folder)
    app = check_files(files)
    if app.id != folder.name:
        raise AppError(f"The folder has to be called {app.id}, as its id.")
    missing = [what for what, there in (("author", app.author), ("license", app.license), ("the file LICENSE", "LICENSE" in files)) if not there]
    if missing:
        raise AppError(f"An app in the repository also needs: {', '.join(missing)}")
    return app, files


def collect(folder):
    """[(app, files)]. SystemExit with every problem."""
    apps, problems = [], []
    for path in sorted(p for p in folder.iterdir() if p.is_dir()):
        try:
            apps.append(repository_app(path))
        except AppError as exc:
            problems.append(f"{path.name}: {exc}")
    for number, (app, _) in enumerate(apps):
        problems += [f"{app.id}: {other.id} already suggests the address {app.address}" for other, _ in apps[:number] if other.address == app.address]
    if problems:
        raise SystemExit("\n".join(problems))
    return apps


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8")


def changed(base):
    """Without a higher version, nobody would get the change."""
    names = git("diff", "--name-only", "--no-renames", f"{base}...HEAD", "--", "apps")
    if names.returncode:
        raise SystemExit(f"Git can't compare with {base}: {names.stderr.strip()}")
    parts = [name.split("/") for name in names.stdout.splitlines()]
    problems = []
    for name in sorted({part[1] for part in parts if len(part) > 2 and part[2] != "tests"}):
        now, before = version_of(git("show", f"HEAD:apps/{name}/app.toml").stdout), version_of(git("show", f"{base}:apps/{name}/app.toml").stdout)
        if now and before and not is_newer(now, before):
            problems.append(f"{name}: it changed, so its version has to be higher than {before}")
    if problems:
        raise SystemExit("\n".join(problems))
    print("Every app that changed has a new version.")


def version_of(text):
    found = re.search(r'^version\s*=\s*"(\d+\.\d+\.\d+)"', text, re.M)
    return found and found[1]


def publish(before, made, out):
    """A version that's out never changes, also when a later build of it comes out a bit different. Gives the new list."""
    old = {app["id"]: app for app in before["apps"]}
    listed = []
    out.mkdir(parents=True)
    for app in made["apps"]:
        if app["id"] in DEMOS:
            continue
        known = old.get(app["id"])
        if known and not is_newer(app["version"], known["version"]):
            listed.append(known)
            continue
        listed.append(app)
        (out / app["file"]).write_bytes((ROOT / "out/apps" / app["file"]).read_bytes())
    return {"format": store.FORMAT, "apps": listed}


def write_list(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def main(args):
    if args[:1] == ["--changed"]:
        return changed(args[1])
    if args[:1] == ["--publish"]:
        out = ROOT / "out/publish"
        shutil.rmtree(out, ignore_errors=True)
        data = publish(json.loads(Path(args[1]).read_text(encoding="utf-8")), json.loads((ROOT / "out/apps/apps.json").read_text(encoding="utf-8")), out)
        write_list(out / "apps.json", data)
        print(f"New: {', '.join(p.name for p in out.glob('*.tar.gz')) or 'nothing'}. In the list: {', '.join(a['id'] for a in data['apps']) or 'nothing'}")
        return None
    apps = collect(ROOT / "apps")
    if args != ["--check"]:
        out, listed = ROOT / "out/apps", []
        out.mkdir(parents=True, exist_ok=True)
        for old in [*out.glob("*.tar.gz"), out / "apps.json"]:
            old.unlink(missing_ok=True)
        for _, files in apps:
            about, data = store.entry(files)
            (out / about["file"]).write_bytes(data)
            listed.append(about)
        write_list(out / "apps.json", {"format": store.FORMAT, "apps": listed})
    print(f"{len(apps)} app{'' if len(apps) == 1 else 's'}: {', '.join(f'{app.id} {app.version}' for app, _ in apps)}")


if __name__ == "__main__":
    main(sys.argv[1:])
