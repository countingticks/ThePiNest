"""The program of the app. It keeps a list that everyone at home shares, as an example. Change whatever you like.

  GET    /api/items        {"items": [{"id", "text"}]}
  POST   /api/items        {"text"} adds one
  DELETE /api/items/<id>   deletes one
"""

import json
import os
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ThePiNest gives every app these three.
PORT = int(os.environ["PORT"])         # answer here
DATA = os.environ["DATA"]              # keep everything here
ADDRESS = os.environ["ADDRESS"]        # what people type in the browser


def database():
    db = sqlite3.connect(os.path.join(DATA, "app.db"), timeout=10)
    db.row_factory = sqlite3.Row
    return closing(db)


def prepare():
    """Runs at every start. A later version of the app gets the data of the one before, so only add to it."""
    with database() as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, text TEXT NOT NULL)")


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def do_GET(self):
        if self.path != "/api/items":
            return self.answer(404, {"error": "There's nothing here."})
        with database() as db:
            items = [dict(row) for row in db.execute("SELECT id, text FROM items ORDER BY id")]
        self.answer(200, {"items": items})

    def do_POST(self):
        text = (self.body() or {}).get("text")
        if self.path != "/api/items" or not isinstance(text, str) or not 0 < len(text.strip()) <= 200:
            return self.answer(400, {"error": "Write something first, with at most 200 characters."})
        with database() as db, db:      # the second "db" saves it, or nothing of it after a mistake
            number = db.execute("INSERT INTO items (text) VALUES (?)", (text.strip(),)).lastrowid
        self.answer(201, {"id": number, "text": text.strip()})

    def do_DELETE(self):
        found = re.fullmatch(r"/api/items/(\d{1,15})", self.path)
        if self.body() is None or not found:
            return self.answer(400, {"error": "That can't be deleted."})
        with database() as db, db:
            db.execute("DELETE FROM items WHERE id = ?", (int(found[1]),))
        self.answer(200, {})

    def body(self):
        """The JSON that came along, or None. Only our own page may change something, so other websites can't do it in someone's browser."""
        length = self.headers.get("Content-Length") or "0"
        self.close_connection = True
        if self.headers.get("Origin") != ADDRESS or not length.isdigit() or int(length) > 10_000:
            return None
        try:
            body = json.loads(self.rfile.read(int(length)) or b"{}")
        except ValueError:
            return None
        return body if isinstance(body, dict) else None

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass      # or every request ends up in the log


if __name__ == "__main__":
    prepare()
    print(f"Ready at {ADDRESS}")      # what you print is the log on the dashboard
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
