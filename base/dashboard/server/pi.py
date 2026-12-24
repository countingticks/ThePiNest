"""Reads the Pi's health and unit states, and runs the few commands the dashboard is allowed to run."""

import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import updates

UPDATE_UNIT = "pinest-update.service"
CHECK_TIMEOUT = 3.0  # seconds before a service counts as not answering
NAMES_TIMEOUT = 8.0  # longer, because a lookup goes all the way to the internet


def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _run(args, timeout):
    """Run a fixed command without a shell. Returns (ok, stdout, stderr)."""
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, env=env)
        return done.returncode == 0, done.stdout, done.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)


# ── Parsing, kept apart from reading so it can be tested anywhere ─────────

def parse_throttled(text):
    """vcgencmd get_throttled: bits 0-3 are happening now, bits 16-19 happened since boot."""
    match = re.search(r"throttled=0x([0-9a-fA-F]+)", text or "")
    if not match:
        return None
    bits = int(match.group(1), 16)
    return {
        "lowVoltageNow": bool(bits & 0x1),
        "slowedNow": bool(bits & 0xE),
        "lowVoltageSinceBoot": bool(bits & 0x10000),
        "slowedSinceBoot": bool(bits & 0xE0000),
    }


def parse_units(text):
    """systemctl show prints one block of KEY=value lines per unit, separated by an empty line."""
    units = {}
    for block in text.strip().split("\n\n"):
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if "Id" in props:
            units[props["Id"]] = props
    return units


def unit_state(props):
    """Return (state, since). State is running, starting, stopped, failed or missing."""
    if not props or props.get("LoadState") != "loaded":
        return "missing", None
    since = props.get("StateChangeTimestamp", "").lstrip("@")
    since = int(since) if since.isdigit() else None
    active, sub = props.get("ActiveState"), props.get("SubState")
    if active in ("active", "reloading", "refreshing"):
        return "running", since
    # auto-restart: it crashed and systemd is waiting to try again
    if active == "failed" or sub == "auto-restart":
        return "failed", since
    if active == "activating":
        return "starting", since
    return "stopped", since


def parse_journal(text):
    lines = []
    today = time.localtime()[:3]
    for raw in text.splitlines():
        try:
            entry = json.loads(raw)
            when = time.localtime(int(entry["__REALTIME_TIMESTAMP"]) / 1e6)
        except (ValueError, KeyError, TypeError):
            continue
        message = entry.get("MESSAGE")
        if isinstance(message, list):  # journald sends non-text messages as a list of bytes
            message = bytes(message).decode("utf-8", "replace")
        stamp = time.strftime("%H:%M:%S" if when[:3] == today else "%d %b %H:%M:%S", when)
        lines.append(f"{stamp} {message or ''}")
    return lines


def newer_kernel(running, installed):
    """True if a kernel of the same flavour, but newer than the running one, is installed."""
    def split(name):
        match = re.match(r"^([\d.]+)(.*)$", name)
        return (tuple(int(n) for n in match.group(1).split(".") if n), match.group(2)) if match else ((), name)
    version, flavour = split(running)
    return any(v > version and f == flavour for v, f in map(split, installed))


def ask_dns(name, host, port, timeout):
    """Ask for a name's address. Returns the code of the reply (0 is fine, 3 is no such name), or None when it isn't one to this question."""
    query_id = os.urandom(2)
    labels = b"".join(bytes([len(label)]) + label.encode("ascii") for label in name.split("."))
    question = query_id + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + labels + b"\x00\x00\x01\x00\x01"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.connect((host, port))
        s.send(question)
        reply = s.recv(512)
        return reply[3] & 15 if len(reply) >= 12 and reply[:2] == query_id else None


def accepts(address, port, timeout):
    try:
        socket.create_connection((address, port), timeout=timeout).close()
        return True
    except OSError:
        return False


# ── The real Pi ───────────────────────────────────────────────────────────

def ask_door(path, timeout):
    """The status of an app, through the only way into its network. None when it doesn't answer."""
    door = http.client.HTTPConnection("app", timeout=timeout)
    try:
        door.sock = socket.socket(socket.AF_UNIX)
        door.sock.settimeout(timeout)
        door.sock.connect(path)
        door.request("GET", "/", headers={"User-Agent": "pinest"})
        return door.getresponse().status
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        door.close()


class Pi:
    def __init__(self):
        self._version = updates.installed_version()
        self._cpu = self._cpu_times()
        self._pwm = self._find_fan("pwm1")
        self._fan = self._find_fan("fan1_input")

    @staticmethod
    def _find_fan(name):
        for hwmon in Path("/sys/class/hwmon").glob("*"):
            if _read(hwmon / "name") == "pwmfan" and (hwmon / name).exists():
                return hwmon / name
        return None

    @staticmethod
    def _cpu_times():
        values = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        return values[3] + values[4], sum(values)

    def boot_id(self):
        return _read("/proc/sys/kernel/random/boot_id")

    def uptime(self):
        return int(float(_read("/proc/uptime").split()[0]))

    def readings(self):
        """Temperature in °C, CPU in %, memory and disk in bytes."""
        temp = _read("/sys/class/thermal/thermal_zone0/temp")
        idle, total = self._cpu_times()
        d_idle, d_total = idle - self._cpu[0], total - self._cpu[1]
        self._cpu = (idle, total)
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            info[key] = int(value.split()[0]) * 1024
        disk = shutil.disk_usage("/")
        return {
            "temp": round(int(temp) / 1000, 1) if temp else None,
            "cpu": round(min(100, max(0, 100 * (1 - d_idle / d_total))), 1) if d_total > 0 else 0.0,
            "memory": info["MemTotal"] - info["MemAvailable"],
            "memoryTotal": info["MemTotal"],
            "disk": disk.used,
            "diskTotal": disk.total,
        }

    def power(self):
        ok, out, _ = _run(["vcgencmd", "get_throttled"], 5)
        return parse_throttled(out) if ok else None

    def fan_stopped(self):
        """The Pi asks the fan to turn, but it doesn't. A fan that's off because the Pi is cool is fine."""
        if not self._pwm or not self._fan:
            return False
        return (_read(self._pwm) or "0") != "0" and _read(self._fan) == "0"

    def wifi_signal(self):
        """Signal in dBm, or None when not on Wi-Fi."""
        for line in (_read("/proc/net/wireless") or "").splitlines()[2:]:
            fields = line.split()
            if len(fields) > 3:
                level = float(fields[3])
                return level if level < 0 else None
        return None

    def updates_waiting(self):
        """Counts from the package lists already on the Pi, so it's as fresh as the last apt update."""
        ok, out, _ = _run(["apt-get", "-s", "-o", "Debug::NoLocking=true", "dist-upgrade"], 120)
        return sum(line.startswith("Inst ") for line in out.splitlines()) if ok else None

    def restart_needed(self):
        if Path("/run/reboot-required").exists():
            return True
        try:
            return newer_kernel(os.uname().release, os.listdir("/lib/modules"))
        except OSError:
            return False

    def units(self, names):
        ok, out, _ = _run(["systemctl", "show", "--timestamp=unix", "-p",
                           "Id,LoadState,ActiveState,SubState,StateChangeTimestamp", "--", *names], 10)
        found = parse_units(out) if ok else {}
        return {name: unit_state(found.get(name)) for name in names} if found else None

    def answers(self, url, timeout=CHECK_TIMEOUT):
        """Is the process there and talking? For http://, any answer below 500 counts. tcp:// only has to accept
        a connection. unix: is the door of an app. dns:// is asked for localhost, which a resolver answers by itself, so it also works offline."""
        try:
            target = urlsplit(url)
            if target.scheme == "tcp":
                socket.create_connection((target.hostname, target.port), timeout=timeout).close()
                return True
            if target.scheme == "unix":
                return (ask_door(target.path, timeout) or 500) < 500
            if target.scheme == "dns":
                return ask_dns("localhost", target.hostname, target.port, timeout) is not None
            urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dashboard"}),
                                   timeout=timeout).close()
            return True
        except urllib.error.HTTPError as exc:
            exc.close()
            return exc.code < 500
        except (OSError, ValueError, http.client.HTTPException):
            return False

    def finds_names(self, host="127.0.0.1", port=53, timeout=NAMES_TIMEOUT):
        """Does Pi-hole get answers from the internet? Nobody has asked for a random name before, so no answer comes from a memory.
        Lookups from the Pi itself aren't in Pi-hole's numbers."""
        try:
            return ask_dns(f"t{os.urandom(6).hex()}.example.com", host, port, timeout) in (0, 3)
        except OSError:
            return False

    def why_no_names(self, providers, encrypted):
        """The id of the warning. providers are the addresses that the lookups go to."""
        def any_accepts(port):
            return any(accepts(address, port, CHECK_TIMEOUT) for address in providers)
        if not providers:
            return "lookups"
        if encrypted and any_accepts(853):
            return "lookups"
        if not any_accepts(443):
            return "internet"
        return "encryptedDns" if encrypted else "lookups"

    def logs(self, unit):
        """The last 100 lines, or None if the journal can't be read."""
        ok, out, _ = _run(["journalctl", "-u", unit, "-n", "100", "--no-pager", "-o", "json",
                           "--output-fields=MESSAGE"], 15)
        return parse_journal(out) if ok else None

    def restart_unit(self, unit, wait=True):
        args = ["systemctl", "--no-ask-password", "restart", unit]
        if not wait:
            args.insert(2, "--no-block")
        ok, _, err = _run(args, 90)
        if not ok:
            print(f"restart {unit} failed: {err.strip()}", flush=True)
        return ok

    # Updates of ThePiNest, see updates.py

    def version(self):
        return self._version

    def newest_release(self):
        return updates.newest_release()

    def update_record(self):
        return updates.read_record()

    def pinest_at_work(self):
        return updates.at_work()

    def update_starting(self):
        return (self.units([UPDATE_UNIT]) or {}).get(UPDATE_UNIT, ("missing", None))[0] in ("starting", "running")

    def start_update(self):
        """Always this unit and never a word more. The polkit rule allows nothing else."""
        ok, _, err = _run(["systemctl", "--no-ask-password", "--no-block", "start", UPDATE_UNIT], 30)
        if not ok:
            print(f"start {UPDATE_UNIT} failed: {err.strip()}", flush=True)
        return ok

    def reboot(self):
        ok, _, err = _run(["systemctl", "--no-ask-password", "reboot"], 30)
        if not ok:
            print(f"reboot failed: {err.strip()}", flush=True)
        return ok
