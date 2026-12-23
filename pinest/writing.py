"""For people who write an app, on their own computer: a folder to start with, trying it, and packing it. Nothing here is used on the Pi.

"try" runs the app without the box that it has on the Pi, so it's only for code that you trust.
"""

import http.client
import http.server
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from . import apps, store
from .apps import AppError
from .generate import APP, bar
from .parts import ROOT
from .settings import APP_ID

TEMPLATES = ROOT / "templates"
PORT = 8400                      # also in templates/react/web/vite.config.ts
KEPT = ".data"                   # what a tried app saves, in its own folder. Never packed, because of the dot
HEADERS = re.findall(r'^\t\t([A-Z][\w-]+) (?:"([^"]*)"|(\S+))$', APP, re.M)      # the ones that Caddy adds on the Pi
SKIP = {"node_modules", "dist"}


def new(folder, react=False):
    """Copies a small app that works. The folder's name becomes its id."""
    folder, source = Path(folder), TEMPLATES / ("react" if react else "app")
    name = folder.resolve().name
    if not source.is_dir():
        raise AppError("That's for your computer, not for the Pi. It needs a copy of the repository, see docs/apps.md there.")
    if not re.fullmatch(APP_ID, name) or name in apps.TAKEN or name.startswith("link-"):
        raise AppError(f"An app can't be called {name}. Use 2 to 20 lowercase letters, numbers and dashes, and begin with a letter.")
    if folder.exists():
        raise AppError(f"{folder} is already there.")
    shutil.copytree(source, folder, ignore=lambda _, names: SKIP & set(names))
    title = name.replace("-", " ").capitalize()
    for path in (p for p in folder.rglob("*") if p.is_file()):
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("my-app", name).replace("My app", title), encoding="utf-8", newline="\n")


def project(folder, app):
    """The folder with the package.json that makes the page, or None when the page isn't built from something else."""
    place = Path(folder) / app.files if app.files else None
    while place and place != Path(folder):
        if (place / "package.json").is_file():
            return place
        place = place.parent
    return None


def describe(folder):
    try:
        return apps.describe((Path(folder) / "app.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        raise AppError(f"There's no app.toml in {folder} that can be read.") from None


def build(folder, say=print):
    """Builds the page when it has to be, and checks the whole app. GitHub does the same in tools/build_apps.py, but closed off."""
    page = project(folder, describe(folder))
    if page:
        npm = shutil.which("npm")
        if not npm:
            raise AppError("Its page has to be built, and that needs Node.js: https://nodejs.org")
        steps = [["run", "build"]]
        if not (page / "node_modules").is_dir():
            steps.insert(0, ["ci" if (page / "package-lock.json").is_file() else "install", "--ignore-scripts", "--no-audit", "--no-fund"])
        for step in steps:
            say(f"npm {' '.join(step[:2])}")
            done = subprocess.run([npm, *step], cwd=page, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            if done.returncode:
                raise AppError(f"npm {step[0]} didn't work in {page}:\n\n{done.stdout.strip()[-3000:]}")
    files = apps.read_folder(folder)
    return apps.check_files(files), files


def pack(folder, where="."):
    """One file for the Pi, without node_modules and everything else that it doesn't need."""
    app, files = build(folder)
    path = Path(where) / f"{app.id}-{app.version}.tar.gz"
    path.write_bytes(store.pack(files))
    return app, path


# ── Trying it ──────────────────────────────────────────────────────────────

class Program:
    """The app's own program. Starts again when one of its files changes."""

    def __init__(self, folder, app, address):
        self.folder, self.app, self.address = Path(folder).resolve(), app, address
        self.running, self.seen, self.port, self.told = None, None, None, False

    def changed(self):
        now = {path: path.stat().st_mtime_ns for path in (self.folder / "server").rglob("*") if path.is_file() and "__pycache__" not in path.parts}
        before, self.seen = self.seen, now
        return before != now

    def start(self):
        self.stop()
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        data = self.folder / KEPT
        data.mkdir(exist_ok=True)
        self.told = False
        self.running = subprocess.Popen([sys.executable, str(self.folder / self.app.start)], cwd=self.folder, env=os.environ | {
            "PORT": str(self.port), "DATA": str(data), "ADDRESS": self.address, "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"})

    def stop(self):
        if self.running and self.running.poll() is None:
            self.running.terminate()
            try:
                self.running.wait(5)
            except subprocess.TimeoutExpired:
                self.running.kill()
                self.running.wait()

    def wait(self):
        """It may just be starting. Not for one that ended."""
        for _ in range(20):
            if self.running.poll() is not None:
                raise ConnectionError
            try:
                return socket.create_connection(("127.0.0.1", self.port), 0.3).close()
            except OSError:
                time.sleep(0.1)

    def look(self):
        """Once in a while. Says what happened, if something did."""
        if self.changed():
            self.start()
            return "The program changed, so it started again."
        if self.running.poll() is not None and not self.told:
            self.told = True
            return f"The program ended by itself (code {self.running.returncode}). It starts again when you change it."
        return None


def handler(folder, app, program):
    """What Caddy does on the Pi: the page's files, everything under /api for the program, and the rules for the browser."""
    page = (Path(folder) / app.files).resolve() if app.files else None

    class Handler(http.server.BaseHTTPRequestHandler):
        began = False

        def handle_any(self):
            if self.path.startswith("/.pinest/"):
                return self.send_bar()
            if page and not self.path.startswith("/api/"):
                return self.send_file()
            length = self.headers.get("Content-Length") or "0"
            body = self.rfile.read(int(length)) if length.isdigit() else b""
            there = http.client.HTTPConnection("127.0.0.1", program.port, timeout=60)
            try:
                program.wait()
                there.request(self.command, self.path, body or None, {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "transfer-encoding")})
                answer = there.getresponse()
                self.start(answer.status, [(k, v) for k, v in answer.getheaders() if k.lower() not in ("connection", "transfer-encoding", "keep-alive")])
                while piece := answer.read1(65536):
                    self.wfile.write(piece)
                    self.wfile.flush()
            except (OSError, http.client.HTTPException):
                self.close_connection = True
                if not self.began:
                    self.start(502, [("Content-Type", "text/plain")])
                    self.wfile.write(b"The app's program doesn't answer. What it said is in the terminal.")
            finally:
                there.close()

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any

        def send_file(self):
            path = (page / urllib.parse.unquote(self.path.split("?")[0]).lstrip("/")).resolve()
            if not path.is_relative_to(page) or not path.is_file():
                path = page / "index.html"
            data = path.read_bytes()
            if path == page / "index.html":
                data = apps.with_bar(data.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
            kind = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8"}.get(
                path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send(kind, data)

        def send_bar(self):
            """The way back to ThePiNest, as over every app on the Pi. Its font only when ThePiNest's own pages were built here."""
            font = ROOT / "base/web/dist/assets/geist-latin-wght-normal.woff2"
            if self.path == "/.pinest/bar.js":
                self.send("text/javascript", bar("home.internal", True).encode())
            elif self.path == "/.pinest/font.woff2" and font.is_file():
                self.send("font/woff2", font.read_bytes())
            else:
                self.start(404, [("Content-Length", "0")])

        def send(self, kind, data):
            self.start(200, [("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store")])
            if self.command != "HEAD":
                self.wfile.write(data)

        def start(self, status, headers):
            self.began = True
            ours = {name.lower() for name, *_ in HEADERS}
            self.send_response_only(status)
            for name, value in [*((k, v) for k, v in headers if k.lower() not in ours), *((name, quoted or plain) for name, quoted, plain in HEADERS)]:
                self.send_header(name, value)
            self.end_headers()

        def log_message(self, *args):
            pass

    return Handler


def try_out(folder, say=print, port=PORT, until=lambda: False):
    """Runs the app until Ctrl+C."""
    say("This runs the app without its box, so only do it with code that you trust.")
    app, _ = build(folder, say)
    address = f"http://localhost:{port}"
    program = Program(folder, app, address)
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler(folder, app, program))
    except OSError:
        raise AppError(f"Something else already uses port {port}. Is another app still being tried?") from None
    server.daemon_threads = True
    try:
        program.changed()
        program.start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        say(f"\n{app.name} is at {address}\nWhat it saves is in {Path(folder) / KEPT}. Press Ctrl+C to stop.")
        page = project(folder, app)
        if page:
            say(f"To see changes to the page while you type, also run this and open the address it shows: npm --prefix {page.as_posix()} run dev")
        while not until():
            time.sleep(0.5)
            if what := program.look():
                say(what)
    except KeyboardInterrupt:
        say("\nStopped.")
    finally:
        program.stop()
        server.shutdown()
        server.server_close()
