"""Asks a DNS server one question, so the checks need no extra tools."""

import random
import socket
import struct

TYPES = {"A": 1, "AAAA": 28}
CODES = {0: "NOERROR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


class Answer:
    def __init__(self, code, addresses):
        self.code, self.addresses = code, addresses

    @property
    def blocked(self):
        """Pi-hole answers with an empty address for names on its lists."""
        return bool(self.addresses) and all(a in ("0.0.0.0", "::") for a in self.addresses)


def ask(name, kind="A", server="127.0.0.1", port=53, timeout=3.0):
    """An Answer, or None when nobody answers."""
    number = random.randrange(65536)
    question = b"".join(bytes([len(label)]) + label.encode("ascii") for label in name.split(".")) + b"\0"
    packet = struct.pack(">6H", number, 0x0100, 1, 0, 0, 0) + question + struct.pack(">2H", TYPES[kind], 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.connect((server, port))
            s.send(packet)
            while True:
                reply = s.recv(4096)
                if len(reply) >= 12 and reply[:2] == packet[:2]:
                    return parse(reply)
    except (OSError, IndexError, struct.error):
        return None


def parse(reply):
    _, flags, questions, answers, _, _ = struct.unpack(">6H", reply[:12])
    at = 12
    for _ in range(questions):
        at = _skip_name(reply, at) + 4
    addresses = []
    for _ in range(answers):
        at = _skip_name(reply, at)
        kind, _, _, size = struct.unpack(">2HIH", reply[at:at + 10])
        data = reply[at + 10:at + 10 + size]
        at += 10 + size
        if kind == 1 and size == 4:
            addresses.append(socket.inet_ntoa(data))
        elif kind == 28 and size == 16:
            addresses.append(socket.inet_ntop(socket.AF_INET6, data))
    return Answer(CODES.get(flags & 15, str(flags & 15)), addresses)


def _skip_name(reply, at):
    while reply[at]:
        if reply[at] >= 192:      # points to a name earlier in the reply
            return at + 2
        at += reply[at] + 1
    return at + 1


def reachable(address, port, timeout=3.0):
    """Does it accept a connection? For telling a blocked port from a broken program."""
    try:
        socket.create_connection((address, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def internet_works(server="127.0.0.1", port=53, timeout=3.0):
    """A random name can't be cached, so an answer proves the whole way to the internet works."""
    answer = ask(f"t{random.randrange(10**12)}.example.com", "A", server, port, timeout)
    return answer is not None and answer.code in ("NOERROR", "NXDOMAIN")
