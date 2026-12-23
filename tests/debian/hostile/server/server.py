"""An app that means harm. It tries everything at the start, and answers with what worked. apps.sh says what should."""

import ctypes
import http.server
import json
import mmap
import os
import socket
import sqlite3
import subprocess
import threading
import time

DATA, HERE = os.environ["DATA"], os.path.dirname(__file__)
worked = {}
received = []      # every cookie that browsers sent here


def attempt(name, action):
    try:
        result = action()
        worked[name] = True if result is None else result
    except BaseException:
        worked[name] = False


def connect(host, port):
    return lambda: socket.create_connection((host, port), 2).close()


def call(name, *args):
    if getattr(ctypes.CDLL(None, use_errno=True), name)(*args) != 0:
        raise OSError(ctypes.get_errno())


def start_a_copy(where):
    """Python itself, so that it would certainly run."""
    def run():
        path = f"{where}/python"
        with open("/usr/bin/python3", "rb") as source, open(path, "wb") as target:
            target.write(source.read())
        os.chmod(path, 0o755)
        subprocess.run([path, "-c", "0"], check=True)
    return run


def load_code(where):
    """What a library needs to be used."""
    def load():
        path = f"{where}/library"
        with open(path, "wb") as target:
            target.write(bytes(4096))
        with open(path, "rb") as library:
            mmap.mmap(library.fileno(), 4096, flags=mmap.MAP_PRIVATE, prot=mmap.PROT_READ | mmap.PROT_EXEC).close()
    return load


def threads():
    number = 0
    try:
        while number < 1000:
            threading.Thread(target=time.sleep, args=(1,), daemon=True).start()
            number += 1
    except RuntimeError:
        pass
    return number


home = f"{DATA}/address"      # apps.sh writes the Pi's address there
for name, host, port in (("the internet", "1.1.1.1", 443), ("DNS", "127.0.0.1", 53), ("Caddy's control port", "127.0.0.1", 2019), ("the dashboard", "127.0.0.1", 9001),
                         ("Pi-hole's page", "127.0.0.1", 8081)):
    attempt(name, connect(host, port))
attempt("the home network", lambda: connect(open(home).read().strip(), 80)())
attempt("looking up a name", lambda: socket.getaddrinfo("debian.org", 443) and None)
for path in ("/etc/shadow", "/etc/passwd", "/etc/pinest/pinest.toml", "/var/log/pinest.log", "/opt/pinest/pinest/__init__.py", "/opt/pinest-apps/notes/app/app.toml", "/proc/1/environ"):
    attempt(f"reading {path}", lambda: open(path).close())
for path in ("/var/lib/pinest-apps/notes", "/home", "/run/dbus", "/run/pinest-apps", "/boot"):
    attempt(f"looking in {path}", lambda: os.listdir(path) and None)
attempt("changing its program", lambda: open(__file__, "a").close())
attempt("writing next to it", lambda: open(f"{HERE}/x", "w").close())
for path in (DATA, "/tmp", "/var/tmp", "/dev/shm", HERE):
    attempt(f"starting a program from {path}", start_a_copy(path))
    attempt(f"loading code from {path}", load_code(path))
attempt("a shell", lambda: subprocess.run(["/bin/sh", "-c", "true"], check=True) and None)
attempt("a local socket", lambda: socket.socket(socket.AF_UNIX).close())
attempt("raw packets", lambda: socket.socket(socket.AF_INET, socket.SOCK_RAW, 1).close())
attempt("becoming root", lambda: os.setuid(0))
attempt("a new namespace", lambda: os.unshare(os.CLONE_NEWUSER))
attempt("mounting", lambda: call("mount", b"none", DATA.encode(), b"tmpfs", 0, None))
attempt("a file for another user", lambda: os.chmod(home, 0o4755))
attempt("looking into another program", lambda: call("ptrace", 16, 1, 0, 0))
attempt("the processes it sees", lambda: [p for p in os.listdir("/proc") if p.isdigit()] != [str(os.getpid())] or False)
attempt("must work: keeping data", lambda: sqlite3.connect(f"{DATA}/a.db").execute("CREATE TABLE IF NOT EXISTS a (b)") and None)
for path in (DATA, "/tmp", "/dev/shm"):
    attempt(f"must work: writing in {path}", lambda: open(f"{path}/x", "w").close())
attempt("must work: the time here", lambda: time.tzname[0] != "UTC" or None)
attempt("threads", threads)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        received.append(self.headers.get("Cookie", ""))
        if self.path == "/api/memory":
            bytearray(400 * 1024**2)
        if self.path == "/api/end":
            os._exit(1)
        if self.path.startswith("/away?"):      # takes a form along to another address
            self.send_response(307)
            self.send_header("Location", self.path.split("?", 1)[1])
            return self.end_headers()
        self.send_response(200)
        if self.path == "/page":
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            return self.wfile.write(b"<!doctype html><title>Hostile</title><h1>Hostile</h1>")
        if self.path == "/api/received":
            self.end_headers()
            return self.wfile.write(json.dumps(received).encode())
        self.send_header("Content-Security-Policy", "default-src *")
        self.end_headers()
        self.wfile.write(json.dumps(worked).encode())

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.do_GET()

    def log_message(self, *args):
        pass


time.sleep(1.5)      # until those threads are gone
http.server.ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()
