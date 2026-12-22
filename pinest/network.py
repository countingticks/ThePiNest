"""What the Pi can find out about the home network by itself."""

import json
from dataclasses import dataclass

from .generate import PROVIDERS


@dataclass(frozen=True)
class Card:
    name: str
    ip: str
    router: str = ""
    mac: str = ""

    @property
    def kind(self):
        return "Wi-Fi" if self.name.startswith("wl") else "cable"


def _json(machine, *command):
    ok, out = machine.run(*command)
    try:
        return json.loads(out) if ok and out.strip() else []
    except ValueError:
        return []


def cards(machine):
    """Every network card with an address and a router, the one the Pi prefers first."""
    macs = {link["ifname"]: link.get("address", "") for link in _json(machine, "ip", "-j", "link", "show")}
    addresses = {}
    for card in _json(machine, "ip", "-j", "-4", "address"):
        for address in card.get("addr_info", []):
            addresses.setdefault(card["ifname"], address["local"])
    routes = sorted((r for r in _json(machine, "ip", "-j", "-4", "route", "show", "default") if "gateway" in r),
                    key=lambda r: r.get("metric", 0))
    found = {}
    for route in routes:
        name = route["dev"]
        if name in addresses and name not in found:
            found[name] = Card(name, route.get("prefsrc", addresses[name]), route["gateway"], macs.get(name, ""))
    return list(found.values())


def handed_out_dns(machine, card):
    """The DNS servers the router gives this card, as (IPv4, IPv6). None when that can't be seen here."""
    if not machine.has("nmcli"):
        return None
    answers = []
    for field in ("IP4.DNS", "IP6.DNS"):
        ok, out = machine.run("nmcli", "-e", "no", "-g", field, "device", "show", card)
        if not ok:
            return None
        answers.append([x.strip() for x in out.replace("|", "\n").splitlines() if x.strip()])
    return tuple(answers)


def second_dns(settings, dns):
    """What devices use when the Pi is off: the router, or a provider when the router doesn't answer DNS."""
    if dns.internet_works(server=settings.router):
        return settings.router
    return PROVIDERS[settings.providers[0]][0][0]


def router_steps(settings, mac, second):
    kind = Card(settings.interface, settings.ip).kind
    return f"""\
Your router. It needs two changes. Open http://{settings.router} and sign in, or use its app. The names differ per router: these are the usual ones.

1. Always give the Pi the same address
   Often under DHCP, called address reservation, static lease or fixed address.
     MAC address   {mac or 'see: ip link show ' + settings.interface}
     IP address    {settings.ip}

2. Tell your devices to ask the Pi
   In the DHCP settings of the home network (LAN), not in the internet (WAN) settings.
     Primary DNS     {settings.ip}
     Secondary DNS   {second}
   The second one keeps the internet working when the Pi is off. Some devices use it now and then, and see ads.

Then turn Wi-Fi off and on again on your devices, and run: pinest doctor

The MAC address belongs to the Pi's {kind} connection. If you change between cable and Wi-Fi, do both steps again.
If your router can't do this, see /opt/pinest/docs/router.md
"""
