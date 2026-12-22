"""Notes that everyone at home shares. Also an example of an app: it only needs PORT, DATA and ADDRESS from ThePiNest.

  GET    /api/notes        all notes, the last changed one first
  POST   /api/notes        {"text"} makes one
  PUT    /api/notes/<id>   {"text", "version"} changes one. 409 when someone else changed it since that version
  DELETE /api/notes/<id>   {"version"} deletes one, in the same way
"""

import json
import os
import re
import sqlite3
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8080"))
DATA = os.environ.get("DATA", ".")
ADDRESS = os.environ.get("ADDRESS", f"http://127.0.0.1:{PORT}")
LONGEST = 20_000      # letters in a note
MOST = 1_000          # notes


def database():
    db = sqlite3.connect(os.path.join(DATA, "notes.db"), timeout=10)
    db.row_factory = sqlite3.Row
    return closing(db)


def prepare():
    with database() as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, version INTEGER NOT NULL, changed INTEGER NOT NULL)")


class Problem(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def all_notes():
    with database() as db:
        return [dict(row) for row in db.execute("SELECT id, text, version, changed FROM notes ORDER BY changed DESC, id DESC")]


def add(text):
    with database() as db, db:
        if db.execute("SELECT count(*) FROM notes").fetchone()[0] >= MOST:
            raise Problem(409, "There are too many notes. Delete some first.")
        number = db.execute("INSERT INTO notes (text, version, changed) VALUES (?, 1, ?)", (text, int(time.time()))).lastrowid
        return one(db, number)


def change(number, version, text):
    with database() as db, db:
        found = db.execute("UPDATE notes SET text = ?, version = version + 1, changed = ? WHERE id = ? AND version = ?",
                           (text, int(time.time()), number, version)).rowcount
        if not found:
            raise changed_meanwhile(db, number)
        return one(db, number)


def delete(number, version):
    with database() as db, db:
        if not db.execute("DELETE FROM notes WHERE id = ? AND version = ?", (number, version)).rowcount:
            raise changed_meanwhile(db, number)


def one(db, number):
    return dict(db.execute("SELECT id, text, version, changed FROM notes WHERE id = ?", (number,)).fetchone())


def changed_meanwhile(db, number):
    if db.execute("SELECT 1 FROM notes WHERE id = ?", (number,)).fetchone():
        return Problem(409, "Someone else changed this note in the meantime.")
    return Problem(404, "This note was deleted in the meantime.")


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def do_GET(self):
        self.answer(lambda: self.send_json(200, {"notes": all_notes()}) if self.path == "/api/notes" else self.nothing())

    def do_POST(self):
        self.answer(lambda: self.send_json(201, add(self.text(self.body()))) if self.path == "/api/notes" else self.nothing())

    def do_PUT(self):
        def work():
            number, body = self.number(), self.body()
            self.send_json(200, change(number, self.version(body), self.text(body)))
        self.answer(work)

    def do_DELETE(self):
        def work():
            delete(self.number(), self.version(self.body()))
            self.send_json(200, {})
        self.answer(work)

    def answer(self, work):
        try:
            work()
        except Problem as exc:
            self.close_connection = True      # there may be a body left that nobody read
            self.send_json(exc.status, {"error": str(exc)})

    def nothing(self):
        raise Problem(404, "There's nothing here.")

    def number(self):
        found = re.fullmatch(r"/api/notes/(\d{1,15})", self.path)
        return int(found[1]) if found else self.nothing()

    def body(self):
        if self.headers.get("Origin") != ADDRESS:      # only our own page may change something
            raise Problem(403, "This has to come from the page itself.")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > 8 * LONGEST:
            raise Problem(413, f"A note can have at most {LONGEST} characters.")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise Problem(400, "That isn't a note.")
        return body

    def text(self, body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > LONGEST:
            raise Problem(400, f"A note needs some text, and can have at most {LONGEST} characters.")
        return text.encode("utf-8", "replace").decode()      # without halves of characters

    def version(self, body):
        if type(body.get("version")) is not int or not 0 < body["version"] < 2**53:
            raise Problem(400, "The version is missing.")
        return body["version"]

    def send_json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    prepare()
    print(f"Notes are at {ADDRESS}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
