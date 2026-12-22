#!/usr/bin/env python3
"""Packs every app in apps/ and writes the list of them, into out/apps. Also the check that all apps in the repository pass.

    python tools/package_apps.py           makes out/apps
    python tools/package_apps.py --check   only looks
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pinest import store  # noqa: E402
from pinest.apps import AppError, check_files, read_folder  # noqa: E402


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


def main(args):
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
        (out / "apps.json").write_text(json.dumps({"format": store.FORMAT, "apps": listed}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(apps)} app{'' if len(apps) == 1 else 's'}: {', '.join(f'{app.id} {app.version}' for app, _ in apps)}")


if __name__ == "__main__":
    main(sys.argv[1:])
