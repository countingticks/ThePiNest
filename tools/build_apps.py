#!/usr/bin/env python3
"""Builds the pages of apps that need it, such as the ones with React. For GitHub, where nobody has read the app yet.

    python tools/build_apps.py              every app in apps/ with a package.json
    python tools/build_apps.py FOLDER...    only these

Packages run code of their own while a page is built. So that happens in a container that only sees a copy of this one page's source, and
has no network. Downloading the packages needs the network, but runs none of their code. It needs Docker or Podman.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pinest import apps, writing  # noqa: E402
from pinest.apps import AppError  # noqa: E402

IMAGE = "docker.io/library/node:24-slim"
REGISTRY = "https://registry.npmjs.org/"
MINUTES = 5


def check_packages(page):
    """The exact packages have to be written down, and all come from npm itself."""
    try:
        packages = json.loads((page / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    except (OSError, ValueError, KeyError):
        raise AppError("web needs its package-lock.json, which \"npm install\" makes") from None
    wrong = [name for name, about in packages.items() if name and not about.get("inBundle")
             and not (str(about.get("resolved", "")).startswith(REGISTRY) and str(about.get("integrity", "")).startswith("sha512-"))]
    if wrong:
        raise AppError(f"these packages don't come from npm, or have no checksum: {', '.join(wrong[:5])}")


def build(folder):
    """True when there was something to build."""
    folder = Path(folder)
    if any(path.is_symlink() for path in [folder, *folder.rglob("*")]):
        raise AppError("there's a link in it. An app can only have normal files")
    app = writing.describe(folder)
    page = writing.project(folder, app)
    if page is None:
        return False
    check_packages(page)
    result = (folder / app.files).relative_to(page)
    if result == Path("."):
        raise AppError("[web] files has to be the folder that the build makes, such as \"web/dist\"")
    tool = shutil.which("docker") or shutil.which("podman")
    if not tool:
        raise AppError("building it needs Docker or Podman")
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / "page"
        shutil.copytree(page, copy, ignore=shutil.ignore_patterns("node_modules", result.parts[0]))
        name = f"pinest-build-{os.getpid()}-{app.id}"

        def run(network, *command):
            ours = [tool, "run", "--rm", "--name", name, "--network", network, "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "3g",
                    "--pids-limit", "512", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp", "-e", "CI=true", "-v", f"{copy}:/page", "-w", "/page", IMAGE]
            try:
                done = subprocess.run([*ours, *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=MINUTES * 60)
            except subprocess.TimeoutExpired:
                subprocess.run([tool, "rm", "-f", name], capture_output=True)
                raise AppError(f"{command[0]} {command[1]} took longer than {MINUTES} minutes") from None
            if done.returncode:
                raise AppError(f"{' '.join(command[:3])} didn't work:\n{done.stdout.strip()[-3000:]}")

        run("bridge", "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", f"--registry={REGISTRY}")
        run("none", "npm", "run", "build")
        built = copy / result
        if not built.is_dir() or any(path.is_symlink() for path in [copy, *built.rglob("*"), *(p for p in built.parents if p.is_relative_to(copy))]):
            raise AppError(f"the build didn't make a normal folder called {app.files}")
        shutil.rmtree(folder / app.files, ignore_errors=True)
        shutil.copytree(built, folder / app.files)
    apps.check_files(apps.read_folder(folder))
    return True


def main(args):
    problems = []
    for folder in args or sorted(p for p in (ROOT / "apps").iterdir() if p.is_dir()):
        try:
            print(f"{Path(folder).name}: {'built' if build(folder) else 'nothing to build'}", flush=True)
        except AppError as exc:
            problems.append(f"{Path(folder).name}: {exc}")
    if problems:
        raise SystemExit("\n".join(problems))


if __name__ == "__main__":
    main(sys.argv[1:])
