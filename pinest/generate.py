"""Turns the settings into every config file. It only makes text: nothing here touches the system."""

import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from .parts import ROOT

RELEASE = PurePosixPath("/opt/pinest")             # the release, with the same folders as the repository
GENERATED = PurePosixPath("/etc/pinest/generated")
PASSWORDS = "/etc/pinest/dashboard"                # the dashboard's two passwords
USER = "pinest"                                    # runs the dashboard and the watchdog, never as root
STORE_USER = "pinest-store"                        # runs the apps page
STORE_UNIT = "pinest-store-work.service"           # what the apps page starts
UPDATE_UNIT = "pinest-update.service"              # what the dashboard's Update button starts
NOTE = "Written by pinest from /etc/pinest/pinest.toml. Changes here are overwritten."

# address, name in its certificate. Quad9's unfiltered one, so both providers give the same answers.
PROVIDERS = {
    "cloudflare": (("1.1.1.1", "1.0.0.1"), "cloudflare-dns.com"),
    "quad9": (("9.9.9.10", "149.112.112.10"), "dns10.quad9.net"),
}


def generate(settings, parts):
    """{path on the Pi: content} for these settings. parts come from base_parts(), plus the installed apps."""
    _no_clashes(settings, parts)
    files = {f"/etc/caddy/pinest/{p['id']}.caddy": caddy_site(settings, p) for p in parts if "web" in p}
    files[f"{GENERATED}/pihole.json"] = _json(pihole_settings(settings))
    files[f"{GENERATED}/home.json"] = _json(home_page_list(settings, parts))
    files[f"{GENERATED}/home.env"] = _env(HOME_PAGE_SERVICES=f"{GENERATED}/home.json")
    if settings.encrypted:
        files["/etc/unbound/unbound.conf.d/pinest.conf"] = unbound(settings)
    # Without the dashboard these are still needed: the watchdog restarts services that are stuck.
    files[f"{GENERATED}/dashboard.json"] = _json(dashboard_list(settings, parts))
    files[f"{GENERATED}/dashboard.env"] = _env(
        DASHBOARD_SERVICES=f"{GENERATED}/dashboard.json",
        DASHBOARD_ORIGINS=f"http://{settings.domain}",
        DASHBOARD_CONFIG=PASSWORDS,
        # To say why, when names on the internet can't be found.
        DASHBOARD_PROVIDERS=" ".join(address for name in settings.providers for address in PROVIDERS[name][0]),
        DASHBOARD_ENCRYPTED="yes" if settings.encrypted else "no",
        WATCHDOG_STATE="/run/pinest-watchdog/state.json")
    if any({"door", "bar"} & set(p.get("web", {})) for p in parts):
        files[f"{GENERATED}/bar.js"] = bar(settings.domain, settings.dashboard)
    files["/etc/polkit-1/rules.d/50-pinest.rules"] = restart_rules(parts, settings.dashboard)
    if settings.dashboard:
        files[f"{GENERATED}/apps.json"] = _json({"domain": settings.domain, "apps": [{"id": a.id, "address": a.address} for a in settings.apps]})
        files[f"{GENERATED}/apps.env"] = _env(STORE_ORIGIN=f"http://{settings.domain}")
        files["/etc/polkit-1/rules.d/50-pinest-store.rules"] = STORE_RULES
    if settings.security_updates:
        files["/etc/apt/apt.conf.d/20auto-upgrades"] = (
            'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n')
    if not settings.wifi_power_saving:
        files["/etc/NetworkManager/conf.d/pinest-wifi.conf"] = (
            f"# {NOTE}\n# 2 means off: quicker answers, a little more power.\n[connection]\nwifi.powersave=2\n")
    return files


def _json(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _env(**values):
    return f"# {NOTE}\n" + "".join(f"{key}={value}\n" for key, value in values.items())


def _no_clashes(settings, parts):
    for what, values in (
        ("id", [p["id"] for p in parts]),
        ("web address", [web_address(settings, p) for p in parts if "web" in p]),
        ("port", [place["port"] for p in parts for place in (p.get("web", {}), p) if "port" in place]),
    ):
        double = {v for v in values if values.count(v) > 1}
        if double:
            raise ValueError(f"Two parts use the same {what}: {', '.join(map(str, sorted(double)))}")


# ── Web addresses ──────────────────────────────────────────────────────────

def host(settings, part):
    """The name in its web address. The pages of ThePiNest itself share the home's own, so signing in on one counts on all of them."""
    return f"{part['web']['subdomain']}.{settings.domain}" if "subdomain" in part["web"] else settings.domain


def web_address(settings, part):
    return f"http://{host(settings, part)}{part['web'].get('path', '').rstrip('/')}"


STRICT = """\
	header {
		Content-Security-Policy "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
		X-Content-Type-Options nosniff
	}
"""


# For apps, in every answer. The page can only load from its own address and send to it, so it can't pass on what people type or
# bother other pages at home. defer makes it count even when the app sends headers of its own.
APP = """\
	header {
		Content-Security-Policy "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
		X-Content-Type-Options nosniff
		Referrer-Policy no-referrer
		X-DNS-Prefetch-Control off
		defer
	}
"""


# Over the pages of every app: the way back to ThePiNest. No file of an app can have an address that begins with a dot. An app's own index.html has
# the bar in it only in this copy, see with_bar in apps.py. Until that's there, the app's page is shown without it.
BAR = f"""\
	handle /.pinest/bar.js {{
		root * {GENERATED}
		rewrite * /bar.js
		header Cache-Control no-cache
		file_server
	}}
	handle /.pinest/font.woff2 {{
		root * {RELEASE}/base/web/dist/assets
		rewrite * /geist-latin-wght-normal.woff2
		header Cache-Control "max-age=31536000, immutable"
		file_server
	}}
	handle /.pinest/* {{
		respond 404
	}}
"""


# The same over a part that makes its pages itself, such as Pi-hole. This Caddy can't change a page on its way, but it can answer for a script that every
# page loads, see bar-part.js. The page and its rules stay as they are. When a new version has no such script any more, only the bar is gone.
BAR_PART = """\
	@bar {{
		path {script}
		not query pinest=1
		file {{
			root {root}
			try_files /bar-part.js
		}}
	}}
	handle @bar {{
		root * {root}
		rewrite * /bar-part.js
		header Cache-Control no-cache
		file_server
	}}
"""


def bar(domain, dashboard):
    pages = [("Home", ""), *([("Apps", "/apps")] if dashboard else [])]
    links = json.dumps([[name, f"http://{domain}{path or '/'}"] for name, path in pages])
    return f"// {NOTE}\n" + (ROOT / "base/web/bar.js").read_text(encoding="utf-8").replace("const pages = [];", f"const pages = {links};")


def bar_copy(name):
    """The folder with the copy of an app's index.html that has the bar."""
    return f"{GENERATED}/apps/{name}"


def caddy_site(settings, part):
    web = part["web"]
    if web.get("path") == "/":
        return pages_site(settings)
    if "path" in web:
        return old_address(settings, part)
    # An app has a door instead of a port, see apps.py.
    program = f"unix/{web['door']}" if "door" in web else f"localhost:{web['port']}"
    body = APP + BAR if "door" in web else ""
    if "bar" in web:
        body = BAR + BAR_PART.format(script=web["bar"], root=f"{RELEASE}/base/web")
    if "files" in web:
        body += f"""\
	handle /api/* {{
		reverse_proxy {program}
	}}
	handle {{
		root * {web['root']}/{web['files']}
		header Cache-Control no-cache
		try_files {{path}} /index.html
		@bar {{
			path / /index.html
			file {{
				root {bar_copy(part['id'])}
				try_files /index.html
			}}
		}}
		file_server @bar {{
			root {bar_copy(part['id'])}
		}}
		file_server
	}}
"""
    elif "door" in web:
        body += f"\thandle {{\n\t\treverse_proxy {program}\n\t}}\n"
    else:
        if web.get("start", "/") != "/":
            body += f"\tredir / {web['start']}\n"
        body += f"\treverse_proxy {program}\n"
    return f"# {NOTE}\nhttp://{host(settings, part)} {{\n{body}}}\n"


# The home page, the dashboard and the apps page: one address, one sign-in, three programs. The browser sends the cookie of signing in only to
# this exact address, never to an app's. The home page's program doesn't need it, so it doesn't get it.
PAGES = """\
	handle /api/services {
		reverse_proxy localhost:9000 {
			header_up -Cookie
		}
	}
"""
# Apps can set cookies for every address at home. Only the ones that could be the sign-in go on to the two programs, because with many
# large ones they would refuse every request until someone deletes the cookies in that browser.
ONLY_OURS = """\
 {
			header_up Cookie `(?:^|;)\\s*(?:(pinest_session=[\\w-]+)|[^;]*)` "$1;"
		}"""
ADMIN_PAGES = f"""\
	handle /api/dashboard/* {{
		uri replace /api/dashboard/ /api/ 1
		reverse_proxy localhost:9001{ONLY_OURS}
	}}
	handle /api/apps {{
		reverse_proxy localhost:9002{ONLY_OURS}
	}}
	handle /api/apps/* {{
		reverse_proxy localhost:9002{ONLY_OURS}
	}}
"""


# Without no-cache, browsers keep a page for as long as they like, and show the old one after an update. With it they ask each time whether it's still
# the same. What's in assets has another name when it changes, so it's never asked for again. Otherwise the fonts come late after every refresh, and
# the menu jumps. A page that was kept anyway asks for a program that's gone. It must never get index.html for that: then it stays white.
FILES = f"""\
	handle /assets/* {{
		root * {RELEASE}/base/web/dist
		@here file
		header @here Cache-Control "max-age=31536000, immutable"
		@gone {{
			path *.js
			not file
		}}
		header @gone Cache-Control no-cache
		rewrite @gone /gone.js
		file_server
	}}
	handle {{
		root * {RELEASE}/base/web/dist
		header Cache-Control no-cache
		try_files {{path}} /index.html
		file_server
	}}
"""


def pages_site(settings):
    body = STRICT + PAGES
    if settings.dashboard:
        body += ADMIN_PAGES
    else:
        body += "\t@pages path /dashboard* /apps* /sign-in /password /update /work\n\tredir @pages /\n"
    return f"""\
# {NOTE}
http://{settings.domain} {{
{body}\
	handle /api/* {{
		respond 404
	}}
{FILES}}}
"""


def old_address(settings, part):
    """dashboard. and apps. had pages of their own until 0.2.0, and they're still quick to type. Never a permanent redirect: browsers keep
    those, and after going back to an older version its pages couldn't be opened."""
    home, moved = f"http://{settings.domain}", ""
    if part["id"] == "dashboard":
        # A page of 0.2.0 that's still open asks this until it sees that the new version runs, and then loads itself again.
        moved = f"""\
	handle /api/status {{
		reverse_proxy localhost:{part['web']['port']}
	}}
	redir /admin/login {home}/sign-in
	redir /admin/password {home}/password
	redir /admin/update {home}/update
	@logs path_regexp logs ^/admin/logs/([a-z0-9-]+)$
	redir @logs {home}/dashboard/logs/{{re.logs.1}}
"""
    return f"""\
# {NOTE}
http://{part['id']}.{settings.domain} {{
{moved}\
	handle {{
		redir {web_address(settings, part)}
	}}
}}
"""


# ── DNS ────────────────────────────────────────────────────────────────────

def pihole_settings(settings):
    """Only what the setup needs. Everything else in Pi-hole stays as its owner has it."""
    if settings.encrypted:
        upstreams = ["127.0.0.1#5335"]
    else:
        upstreams = [address for name in settings.providers for address in PROVIDERS[name][0]]
    return {
        "dns.upstreams": upstreams,
        # Every name under the domain goes to the Pi. Without local=, IPv6 lookups for them would leave the house.
        "misc.dnsmasq_lines": [f"address=/{settings.domain}/{settings.ip}", f"local=/{settings.domain}/"],
        # Keeps the Pi's own checks out of the numbers. Lookups through 127.0.0.1 then also skip blocking.
        "dns.ignoreLocalhost": True,
        "webserver.port": "8081o,[::]:8081o",   # Caddy has port 80
    }


def unbound(settings):
    forwards = "".join(f"    forward-addr: {address}@853#{name}\n"
                       for provider in settings.providers
                       for addresses, name in [PROVIDERS[provider]]
                       for address in addresses)
    return f"""\
# {NOTE}
# Pi-hole -> Unbound (127.0.0.1:5335) -> the DNS providers, encrypted
server:
    interface: 127.0.0.1
    port: 5335
    access-control: 127.0.0.0/8 allow
    do-ip6: no
    edns-buffer-size: 1232
    prefetch: yes
    # Keep answering from old cache entries if no provider can be reached
    serve-expired: yes
    serve-expired-ttl: 86400
    tls-cert-bundle: "/etc/ssl/certs/ca-certificates.crt"

# Unbound uses whichever servers respond well and skips ones that stop answering.
forward-zone:
    name: "."
    forward-tls-upstream: yes
{forwards}"""


# ── The two lists of services ──────────────────────────────────────────────

def dashboard_list(settings, parts):
    return [{"id": p["id"], "name": p["name"], "the": p["the"], "unit": p["unit"], "check": p["check"],
             "restart": p["restart"].replace("{domain}", settings.domain)} for p in parts]


def home_page_list(settings, parts):
    entries = []
    for p in parts:
        page = p.get("home_page")
        if page is None or (page.get("apps_page") and settings.dashboard):      # without the dashboard there's no apps page
            continue
        entry = {"id": p["id"], "name": page.get("name", p["name"]), "description": page["description"]}
        if "web" in p:
            entry["url"] = web_address(settings, p)
        else:
            entry["address"] = f"{p['id']}.{settings.domain}:{p['port']}"
        entries.append(entry | {"check": page.get("check", p["check"])})
    used = {e["id"] for e in entries}
    for number, link in enumerate(settings.links, 1):
        base = "link-" + (re.sub(r"[^a-z0-9]+", "-", link.name.lower()).strip("-") or str(number))
        name, n = base, 2
        while name in used:
            name, n = f"{base}-{n}", n + 1
        used.add(name)
        # Only whether it accepts a connection: a page with its own certificate would otherwise count as down.
        url = urlsplit(link.url)
        address = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
        entries.append({"id": name, "name": link.name, "description": link.description, "url": link.url,
                        "check": f"tcp://{address}:{url.port or (443 if url.scheme == 'https' else 80)}"})
    return entries


# No word from the page reaches it: this unit always installs the newest release.
START_UPDATE = """\
    if (action.id === "org.freedesktop.systemd1.manage-units" &&
        action.lookup("verb") === "start" &&
        action.lookup("unit") === "%s") {
        return polkit.Result.YES;
    }
""" % UPDATE_UNIT


# What was asked for is in a file that this unit checks, see asked.py.
STORE_RULES = """\
// %s
// The apps page may start this one unit, which looks at what was asked for. It can't do anything else.
polkit.addRule(function (action, subject) {
    if (subject.user === "%s" &&
        action.id === "org.freedesktop.systemd1.manage-units" &&
        action.lookup("verb") === "start" &&
        action.lookup("unit") === "%s") {
        return polkit.Result.YES;
    }
    return polkit.Result.NOT_HANDLED;
});
""" % (NOTE, STORE_USER, STORE_UNIT)


def restart_rules(parts, update):
    """update: whether the dashboard may start an update."""
    return """\
// %s
// The dashboard and the watchdog may restart these units and the Pi%s. They can't stop, disable or edit anything.
polkit.addRule(function (action, subject) {
    if (subject.user !== "%s") {
        return polkit.Result.NOT_HANDLED;
    }
    var units = %s;
    if (action.id === "org.freedesktop.systemd1.manage-units" &&
        action.lookup("verb") === "restart" &&
        units.indexOf(action.lookup("unit")) >= 0) {
        return polkit.Result.YES;
    }
%s    // The second one is for when someone is logged in to the Pi.
    if (action.id === "org.freedesktop.login1.reboot" ||
        action.id === "org.freedesktop.login1.reboot-multiple-sessions") {
        return polkit.Result.YES;
    }
    return polkit.Result.NOT_HANDLED;
});
""" % (NOTE, ", and start an update of ThePiNest" if update else "", USER, json.dumps([p["unit"] for p in parts]),
       START_UPDATE if update else "")
