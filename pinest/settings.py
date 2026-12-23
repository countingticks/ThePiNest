"""Reads pinest.toml and checks it. Every problem is reported at once, in words that say how to fix it."""

import ipaddress
import json
import re
import tomllib
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from urllib.parse import urlsplit

PROVIDERS = ("cloudflare", "quad9")
BLOCKLISTS = ("https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",)      # what a new Pi-hole gets
STRONGER = "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/pro.txt"               # the other one setup offers
HOME_NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
APP_ID = r"[a-z][a-z0-9-]{0,18}[a-z0-9]"
RESERVED = ("pihole", "dashboard", "apps", "home", "www", "admin", "pinest")      # addresses no app can have


class SettingsError(Exception):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


@dataclass(frozen=True)
class Link:
    name: str
    url: str
    description: str = ""


@dataclass(frozen=True)
class AppSettings:
    id: str
    address: str      # what comes before the domain


@dataclass(frozen=True)
class Settings:
    ip: str
    interface: str
    router: str
    domain: str = "home.internal"
    providers: tuple = PROVIDERS
    encrypted: bool = True
    blocklists: tuple = BLOCKLISTS
    dashboard: bool = True
    security_updates: bool = True
    wifi_power_saving: bool = False
    disable_unused: bool = True
    desktop_login: str = "ask"
    links: tuple = ()
    apps: tuple = ()


# ── Checks: each returns the value to use, or raises ValueError with what's wrong ─────────────

def _address(value):
    try:
        address = ipaddress.IPv4Address(value) if isinstance(value, str) else None
    except ValueError:
        address = None
    if address is None:
        raise ValueError('must be an address such as "192.168.1.50"')
    if not any(address in network for network in HOME_NETWORKS):
        raise ValueError(f"{value} isn't a home network address. Those start with 192.168, 10, or 172.16 to 172.31")
    return str(address)


def _interface(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,14}", value):
        raise ValueError('must be a network card such as "eth0" or "wlan0"')
    return value


def _domain(value):
    if not isinstance(value, str) or len(value) > 200 or not re.fullmatch(rf"{LABEL}(\.{LABEL})+", value):
        raise ValueError('must be a name with a dot, in lowercase, such as "home.internal"')
    if value.endswith(".local"):
        raise ValueError('can\'t end in ".local": devices look those names up without asking Pi-hole. Try "home.internal"')
    if value.rsplit(".", 1)[1].isdigit():
        raise ValueError('must be a name, not an address, such as "home.internal"')
    return value


def _providers(value):
    names = " and ".join(f'"{p}"' for p in PROVIDERS)
    if not isinstance(value, list) or not value or any(v not in PROVIDERS for v in value):
        raise ValueError(f"must be a list with one or more of {names}")
    return tuple(p for p in PROVIDERS if p in value)


def _blocklist(value):
    if not _web_address(value):
        raise ValueError("must be a web address that starts with http:// or https://")
    if re.match(r"https?://github\.com/[^/]+/[^/]+/blob/", value):
        raise ValueError("leads to GitHub's page about the list. Open it, press Raw, and use that address")
    return value


def _blocklists(value):
    if not isinstance(value, list):
        raise ValueError('must be a list of web addresses, such as ["https://example.com/list.txt"], or [] for none')
    for address in value:
        try:
            _blocklist(address)
        except ValueError as exc:
            raise ValueError(f"{json.dumps(address, ensure_ascii=False)} {exc}") from None
    return tuple(dict.fromkeys(value))


def _yes_no(value):
    if not isinstance(value, bool):
        raise ValueError("must be true or false, without quotes")
    return value


def _desktop_login(value):
    if value not in ("ask", "keep"):
        raise ValueError('must be "ask" or "keep"')
    return value


SECTIONS = {
    "network": {"ip": _address, "interface": _interface, "router": _address, "domain": _domain},
    "dns": {"providers": _providers, "encrypted": _yes_no, "blocklists": _blocklists},
    "parts": {"dashboard": _yes_no},
    "system": {"security_updates": _yes_no, "wifi_power_saving": _yes_no, "disable_unused": _yes_no,
               "desktop_login": _desktop_login},
}
REQUIRED = ("ip", "interface", "router")


def _unknown(key, known, where):
    close = get_close_matches(key, known, n=1)
    return f"{where}: there's no such setting." + (f" Did you mean {close[0]}?" if close else f" Known: {', '.join(known)}")


def _links(value, problems):
    if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
        problems.append("links: write each one as its own [[links]] block")
        return ()
    links = []
    for number, entry in enumerate(value, 1):
        where = f"links, number {number}"
        found = len(problems)
        for key in entry:
            if key not in ("name", "url", "description"):
                problems.append(_unknown(key, ("name", "url", "description"), f"{where}, {key}"))
        for key in ("name", "description"):
            text = entry.get(key, "" if key == "description" else None)
            if not isinstance(text, str) or (key == "name" and not text.strip()):
                problems.append(f"{where}: needs a {key} in quotes")
        if not _web_address(entry.get("url")):
            problems.append(f'{where}: url must start with http:// or https://, such as "http://192.168.1.20"')
        if len(problems) == found:
            links.append(Link(entry["name"].strip(), entry["url"], entry.get("description", "").strip()))
    return tuple(links)


def _app_address(value):
    if not isinstance(value, str) or not re.fullmatch(LABEL, value):
        raise ValueError('must be a name with only lowercase letters, numbers and dashes, such as "notes"')
    if value in RESERVED:
        raise ValueError(f'can\'t be "{value}", because ThePiNest uses that itself')
    return value


def _apps(value, problems):
    if not isinstance(value, dict) or any(not isinstance(v, dict) for v in value.values()):
        problems.append("apps: write each one as its own section, such as [apps.notes]")
        return ()
    apps = []
    for name, entry in value.items():
        where = f"apps.{name}"
        problems += [_unknown(key, ("address",), f"{where}.{key}") for key in entry if key != "address"]
        if not re.fullmatch(APP_ID, name):
            problems.append(f"{where}: isn't the name of an app")
            continue
        try:
            address = _app_address(entry.get("address", name))
        except ValueError as exc:
            problems.append(f"{where}.address: {exc}")
            continue
        if address in (a.address for a in apps):
            problems.append(f"{where}.address: another app already has {address}")
        apps.append(AppSettings(name, address))
    return tuple(apps)


def _web_address(url):
    if not isinstance(url, str) or re.search(r"\s", url):
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname) and parts.port != 0 and parts.username is None
    except ValueError:   # a port that isn't a number
        return False


def check_value(key, value):
    """One answer, checked like the settings file. ValueError says what's wrong with it."""
    if key in ("blocklist", "app_address"):
        return {"blocklist": _blocklist, "app_address": _app_address}[key](value)
    return next(keys[key] for keys in SECTIONS.values() if key in keys)(value)


# ── Writing ────────────────────────────────────────────────────────────────

def render(settings):
    """The settings file for these settings, with the explanations from the example."""
    values = {"ip": settings.ip, "interface": settings.interface, "router": settings.router, "domain": settings.domain,
              "providers": list(settings.providers), "encrypted": settings.encrypted,
              "blocklists": list(settings.blocklists), "dashboard": settings.dashboard,
              "security_updates": settings.security_updates, "wifi_power_saving": settings.wifi_power_saving,
              "disable_unused": settings.disable_unused, "desktop_login": settings.desktop_login}
    lines = []
    for line in (Path(__file__).with_name("pinest.example.toml")).read_text(encoding="utf-8").splitlines():
        found = re.match(r"(\w+) = (.*?)(\s+#.*)?$", line)
        if found:
            comment = found[3] or ""
            line = f"{found[1]} = {_toml(values.pop(found[1]))}"
            if comment:
                line = line.ljust(found.start(3) + len(comment) - len(comment.lstrip()) - 2) + "  " + comment.lstrip()
        lines.append(line.rstrip())
    assert not values, f"not in the example: {values}"
    for link in settings.links:
        lines += ["", "[[links]]", f"name = {_toml(link.name)}"]
        lines += [f"description = {_toml(link.description)}"] if link.description else []
        lines += [f"url = {_toml(link.url)}"]
    for app in settings.apps:
        lines += ["", *app_section(app)]
    return "\n".join(lines) + "\n"


def app_section(app):
    return [f"[apps.{app.id}]", f"address = {_toml(app.address)}"]


def _around(text, name):
    """The lines before and after this app's section, or None when it isn't there."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(rf"\s*\[\s*apps\s*\.\s*{re.escape(name)}\s*\]", line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if not lines[i].strip() or re.match(r"\s*[\[#]", lines[i])), len(lines))
    return lines[:start], lines[end:]


def with_app(text, app):
    """The settings file with this app in it, or with its new address. Everything else stays as someone wrote it, and each app keeps its place:
    their order is the one they were installed in."""
    before, after = _around(text, app.id) or ([*text.rstrip("\n").split("\n"), ""], [])
    return "\n".join([*before, *app_section(app), *after]).rstrip("\n") + "\n"


def without_app(text, name):
    before, after = _around(text, name) or (text.splitlines(), [])
    while after and before and not before[-1].strip():
        before.pop()
    return "\n".join([*before, *after]).rstrip("\n") + "\n"


def _toml(value):
    if isinstance(value, list) and len(value) > 1 and value[0] not in PROVIDERS:      # long ones, one on each line
        return "[\n" + "".join(f"  {_toml(v)},\n" for v in value) + "]"
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


# ── Reading ────────────────────────────────────────────────────────────────

def parse(text):
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError([f"The file can't be read: {exc}. Text needs quotes, and true or false doesn't."]) from None

    problems, values = [], {}
    for name, content in data.items():
        if name == "links":
            values["links"] = _links(content, problems)
        elif name == "apps":
            values["apps"] = _apps(content, problems)
        elif name not in SECTIONS:
            problems.append(_unknown(name, (*SECTIONS, "links", "apps"), f"[{name}]"))
        elif not isinstance(content, dict):
            problems.append(f"{name}: must be a section, written as [{name}] on its own line")
        else:
            for key, value in content.items():
                where = f"{name}.{key}"
                if key not in SECTIONS[name]:
                    problems.append(_unknown(key, tuple(SECTIONS[name]), where))
                    continue
                try:
                    values[key] = SECTIONS[name][key](value)
                except ValueError as exc:
                    problems.append(f"{where}: {exc}")

    given = data.get("network") if isinstance(data.get("network"), dict) else {}
    problems += [f"network.{key}: is missing" for key in REQUIRED if key not in given]
    if "ip" in values and values["ip"] == values.get("router"):
        problems.append("network.ip and network.router are the same. ip is the Pi, router is the router")
    if problems:
        raise SettingsError(problems)
    return Settings(**values)


def load(path):
    try:
        return parse(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SettingsError([f"There's no settings file at {path}. To make one, run: sudo pinest setup"]) from None
    except UnicodeDecodeError:
        raise SettingsError([f"{path} isn't a normal text file (UTF-8)."]) from None
