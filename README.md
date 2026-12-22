# ThePiNest

A home server that runs on Raspberry Pi: ad blocking for every device at home, encrypted DNS, a home page for your services and a
dashboard that shows how the Pi is doing.

> **Status: early development.** There is no release yet. The setup has been tested on a plain Debian and on one Raspberry Pi 5. Don't run it on a Pi
> you depend on.

- **Runs at home only.** No ports opened on the router, no account, no paid domain, nothing to install on phones or laptops.
- **The internet keeps working if the Pi doesn't.** The router stays as the second DNS server.
- **Apps later.** The base comes first. After it, apps such as a Minecraft server, installed one at a time.

## What's in it

| Folder | What it does |
|---|---|
| [`base/home`](base/home/README.md) | The home page: every service, whether it's up, and a button to open it |
| [`base/dashboard`](base/dashboard/README.md) | Temperature, memory, services and Pi-hole's numbers. Restarts services that are stuck |
| `base/pihole`, `base/unbound` | [Pi-hole](https://pi-hole.net), and encrypted DNS lookups for it |
| [`base/system`](base/system/README.md) | Security updates, and switching off what isn't used |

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

To work on it yourself, see [Working on ThePiNest](docs/development.md).

## License

[MIT](LICENSE). Pi-hole, Unbound, Caddy and the bundled fonts keep their own licenses.

Raspberry Pi is a trademark of Raspberry Pi Ltd. This project isn't affiliated with Raspberry Pi Ltd or Pi-hole.
