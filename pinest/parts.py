"""Reads part.toml: what a part of the base, or an app, needs around it. The format is explained in docs/development.md."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ("pihole", "unbound", "home", "caddy", "dashboard", "apps")   # folders in base/, in the order the dashboard lists them

ALLOWED = {
    "": {"id", "name", "the", "unit", "port", "check", "restart", "web", "home_page"},
    "web": {"subdomain", "path", "port", "start", "bar"},
    "home_page": {"name", "description", "check", "apps_page"},
}


class PartError(Exception):
    pass


def load_part(folder):
    path = Path(folder) / "part.toml"
    try:
        part = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PartError(f"{path}: {exc}") from None

    def need(ok, what):
        if not ok:
            raise PartError(f"{path}: {what}")

    for section, keys in ALLOWED.items():
        content = part.get(section, {}) if section else part
        need(isinstance(content, dict), f"{section} must be a section")
        need(set(content) <= keys, f"unknown setting: {', '.join(sorted(set(content) - keys))}")
    for key in ("id", "name", "the", "unit", "check", "restart"):
        need(isinstance(part.get(key), str) and part[key], f"{key} is missing")
    need(re.fullmatch(r"[a-z][a-z0-9-]*", part["id"]), "id must be lowercase letters, numbers and dashes")
    # The dashboard may restart this unit, so its name has to be exact.
    need(re.fullmatch(r"[A-Za-z0-9_-]+\.service", part["unit"]), "unit must be a plain name ending in .service")
    need(re.match(r"(http|tcp|dns)://", part["check"]), "check must start with http://, tcp:// or dns://")
    web = part.get("web")
    if web is not None:
        if "path" in web:
            need("subdomain" not in web and re.fullmatch(r"/[a-z]*", web["path"]), "web.path must be a path such as /apps, without a subdomain")
        else:
            need(re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", web.get("subdomain", "?")), "web.subdomain is missing or not a name")
        need(type(web.get("port")) is int and 0 < web["port"] < 65536, "web.port is missing or not a port")
        need(re.fullmatch(r"/[A-Za-z0-9/_-]*", web.get("start", "/")), "web.start must be a path")
        need("bar" not in web or ("subdomain" in web and re.fullmatch(r"(/[A-Za-z0-9_-]+)+\.js", web["bar"])), "web.bar must be the path of a script, with a subdomain")
    if "port" in part:
        need(type(part["port"]) is int and 0 < part["port"] < 65536, "port isn't a port")
    if "home_page" in part:
        need(type(part["home_page"].get("apps_page", False)) is bool, "home_page.apps_page must be true or false")
        need(part["home_page"].get("description"), "home_page.description is missing")
        need(web is not None or "port" in part, "home_page needs a [web] section or a port to show")
    part["folder"] = Path(folder)
    return part


def base_parts(settings, root=ROOT):
    """The parts of the base that these settings ask for."""
    skip = set()
    if not settings.dashboard:
        skip |= {"dashboard", "apps"}      # the apps page needs it for the password
    if not settings.encrypted:
        skip.add("unbound")   # Pi-hole then asks the providers itself
    return [load_part(Path(root) / "base" / name) for name in BASE if name not in skip]
