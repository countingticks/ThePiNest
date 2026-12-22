"""The program behind the notes, asked the way its page does."""

import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import server  # noqa: E402

PAGE = "http://notes.nest.example.com"


class NotesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server.DATA, server.ADDRESS = folder.name, PAGE
        server.prepare()
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        threading.Thread(target=lambda: self.web.serve_forever(0.01), daemon=True).start()

    def ask(self, method, path="", body=None, origin=PAGE):
        connection = http.client.HTTPConnection("127.0.0.1", self.web.server_port, timeout=5)
        try:
            connection.request(method, f"/api/notes{path}", body if isinstance(body, bytes) else json.dumps(body) if body is not None else None,
                               {"Origin": origin} if origin else {})
            answer = connection.getresponse()
            return answer.status, json.loads(answer.read())
        finally:
            connection.close()

    def test_a_note_from_start_to_end(self):
        status, note = self.ask("POST", body={"text": "Milk <b>&</b> brød\n"})
        self.assertEqual((status, note["version"]), (201, 1))
        self.assertEqual(self.ask("GET")[1]["notes"], [note])
        status, changed = self.ask("PUT", f"/{note['id']}", {"text": "Bread", "version": 1})
        self.assertEqual((status, changed["text"], changed["version"]), (200, "Bread", 2))
        self.assertEqual(self.ask("DELETE", f"/{note['id']}", {"version": 2})[0], 200)
        self.assertEqual(self.ask("GET")[1]["notes"], [])

    def test_nobody_overwrites_what_someone_else_wrote(self):
        number = self.ask("POST", body={"text": "First"})[1]["id"]
        self.ask("PUT", f"/{number}", {"text": "Second", "version": 1})
        self.assertEqual(self.ask("PUT", f"/{number}", {"text": "Third", "version": 1})[0], 409)
        self.assertEqual(self.ask("DELETE", f"/{number}", {"version": 1})[0], 409)
        self.assertEqual(self.ask("GET")[1]["notes"][0]["text"], "Second")
        self.assertEqual(self.ask("DELETE", "/99", {"version": 1})[0], 404)

    def test_what_is_refused(self):
        for status, body in ((400, {"text": " "}), (400, {"text": 5}), (400, {}), (400, []), (400, b"{"), (400, {"text": "a" * 20_001}),
                             (413, {"text": "a" * 200_000}), (400, None)):
            self.assertEqual(self.ask("POST", body=body)[0], status, str(body)[:40])
        for origin in ("http://elsewhere.nest.example.com", None):
            self.assertEqual(self.ask("POST", body={"text": "a"}, origin=origin)[0], 403)
        self.assertEqual(self.ask("PUT", "/1;drop", {"text": "a", "version": 1})[0], 404)
        self.assertEqual(self.ask("GET", "/../../etc/passwd")[0], 404)
        self.assertEqual(self.ask("GET")[1]["notes"], [])


if __name__ == "__main__":
    unittest.main()
