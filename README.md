# ThePiNest

A home server that runs on Raspberry Pi: ad blocking for every device at home, encrypted DNS, a home page for your services and a
dashboard that shows how the Pi is doing.

![The home page: the dashboard, the apps and a printer, each leading to its page](docs/images/home.png)

- **Runs at home only.** No ports opened on the router, no account, no paid domain, nothing to install on phones or laptops.
- **The internet keeps working if the Pi doesn't.** The router stays as the second DNS server.
- **Room for apps.** Install them from a page in your browser. Each one is kept away from the Pi and your network. The list is still empty, but you can write your own.

## Install it

You need a **Raspberry Pi 5** with **Raspberry Pi OS (64-bit), based on Debian 13**, and a router whose settings you can open. Starting with an empty SD
card? [The guide](docs/install.md) begins there.

On the Pi:

```bash
curl -fLO https://github.com/countingticks/ThePiNest/releases/latest/download/thepinest.tar.gz
curl -fLO https://github.com/countingticks/ThePiNest/releases/latest/download/thepinest.tar.gz.sha256
sha256sum -c thepinest.tar.gz.sha256
tar -xzf thepinest.tar.gz
sudo ./thepinest/install.sh
```

It asks a few questions, shows what will change, and only then starts. At the end it prints two changes to make in your router. After that, `pinest doctor`
checks everything, and your pages are at `http://home.internal`.

![pinest setup asking which blocklists to use](docs/images/setup.png)

> **This is an early version.** It has been tested on one Raspberry Pi 5 over Wi-Fi, and on plain Debian 13. `sudo pinest undo` puts your settings back.

## What's in it

| Folder | What it does |
|---|---|
| [`base/home`](base/home/README.md) | The home page: every service, whether it answers, and a link to it |
| [`base/dashboard`](base/dashboard/README.md) | Temperature, memory, services and Pi-hole's numbers. Restarts services that are stuck, and updates ThePiNest |
| `base/apps` | The apps page: installs, updates and removes apps |
| `base/pihole`, `base/unbound` | [Pi-hole](https://pi-hole.net), and encrypted DNS lookups for it |
| [`base/system`](base/system/README.md) | Security updates, and switching off what isn't used |

![The dashboard: every service is running, with the temperature, processor, memory and disk below](docs/images/dashboard.png)

The servers use only Python's standard library. The pages use React, TypeScript and Tailwind CSS, and are served by
[Caddy](https://caddyserver.com).

## How it works

One settings file, [`pinest.toml`](pinest/pinest.example.toml), decides everything. The `pinest` command does the rest:

| Command | What it does |
|---|---|
| `sudo pinest setup` | Asks a few questions, shows what will change, and sets everything up |
| `pinest router` | Prints what to change in your router. [More about routers](docs/router.md) |
| `pinest doctor` | Tests everything, and says how to solve what's wrong |
| `pinest apply --check` | Shows what would change, changes nothing |
| `sudo pinest apply` | Applies the settings file after you've edited it. Safe to run again |
| `sudo pinest update` | Installs the newest release, and goes back if that doesn't work. The dashboard says when there is one, and has a button for it |
| `pinest apps` | Lists the apps you have, and the ones you can install |
| `sudo pinest backup` | Makes one file with your settings, your password and Pi-hole's settings. With `--history`, also Pi-hole's history |
| `sudo pinest restore FILE` | Puts a backup back, on this Pi or a new one |
| `sudo pinest undo` | Puts back what it changed. Pi-hole and other programs stay installed |
| `sudo pinest uninstall` | Removes ThePiNest and what it installed. What was there before stays |
| `sudo pinest password admin` | Sets a new password for the dashboard and Pi-hole |

**If something goes wrong:** the installation goes on by itself when your connection drops, and running the same command again finishes what was
interrupted. Everything it did is in `/var/log/pinest.log`, which only root can read. It has addresses of your home network in it, but no passwords.

**Blocklists:** `sudo pinest setup` offers a standard and a stronger choice, and takes the addresses of your own lists. They're saved in
`/etc/pinest/pinest.toml`, under `[dns]`. After changing them there, run `sudo pinest apply`:

```toml
blocklists = [
  "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
  "https://example.com/another-list.txt",
]
```

Lists you add on Pi-hole's own page work too, and stay when you change these. But only the ones in this file come back after a new installation.

To write an app for it, see [Writing an app](docs/apps.md). To work on it yourself, see [Working on ThePiNest](docs/development.md).

## Built on the work of others

ThePiNest installs and connects these projects. They do the real work, and it wouldn't exist without them:

- **[Pi-hole](https://pi-hole.net)** blocks the ads. It's installed with its own official installer and isn't modified. Updates use its own updater too. If you like
  it, [support its developers](https://pi-hole.net/donate/).
- **[Unbound](https://nlnetlabs.nl/projects/unbound/)**, by NLnet Labs, encrypts the lookups.
- **[Caddy](https://caddyserver.com)** serves the pages.
- **[StevenBlack's hosts](https://github.com/StevenBlack/hosts)** is the standard blocklist, and the stronger choice adds
  **[HaGeZi's Multi PRO](https://github.com/hagezi/dns-blocklists)**.

## License

[MIT](LICENSE). Pi-hole, Unbound and Caddy are installed from their own sources and keep their own licenses. The built pages contain fonts (Geist and
Source Serif 4, under the SIL Open Font License) and other packages. Their licenses are in the download, in `licenses.md` next to each page, and on
your Pi at `http://home.internal/licenses.md`.

Pi-hole® is a registered trademark of Pi-hole, LLC. Raspberry Pi is a trademark of Raspberry Pi Ltd. ThePiNest is an independent project: it isn't made,
sponsored or approved by them, or by any other project named here.
