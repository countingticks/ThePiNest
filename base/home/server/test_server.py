"""Run: python -m unittest -v   (works on any computer)"""

import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import server


def answering(test, reply):
    """A service that sends this to whoever connects. Returns its address."""
    s = socket.create_server(("127.0.0.1", 0))
    test.addCleanup(s.close)

    def serve():
        while True:
            try:
                conn = s.accept()[0]
            except OSError:
                return
            with conn:
                conn.recv(1024)
                conn.sendall(reply)
    threading.Thread(target=serve, daemon=True).start()
    return "127.0.0.1:%d" % s.getsockname()[1]


class ServicesTest(unittest.TestCase):
    def statuses(self, *checks):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name) / "home.json"
        services = [{"id": str(n), "name": "打印", "description": "", "check": c} for n, c in enumerate(checks)]
        file.write_text(json.dumps(services, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(server, "SERVICES_FILE", file):
            found = server.Services().get()["services"]
        self.assertEqual(found[0]["name"], "打印")
        return [s["status"] for s in found]

    def test_any_http_answer_counts(self):
        fine = answering(self, b"HTTP/1.0 200 OK\r\n\r\n")
        error = answering(self, b"HTTP/1.0 500 Broken\r\nContent-Length: 0\r\n\r\n")
        self.assertEqual(self.statuses(f"http://{fine}/", f"http://{error}/", f"tcp://{fine}"), ["up"] * 3)

    def test_one_odd_service_does_not_break_the_list(self):
        fine = answering(self, b"HTTP/1.0 200 OK\r\n\r\n")
        odd = answering(self, b"this is not a web page\r\n\r\n")
        with socket.create_server(("127.0.0.1", 0)) as s:
            closed = "127.0.0.1:%d" % s.getsockname()[1]
        self.assertEqual(self.statuses(f"http://{odd}/", f"http://{closed}/", f"http://{fine}/"), ["down", "down", "up"])


if __name__ == "__main__":
    unittest.main()
