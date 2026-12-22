# Pi dashboard

The page at `dashboard.` and the home's domain, such as `http://dashboard.home.internal`: is the Pi OK, and if not, fix it from here. Anyone at home sees the state of the Pi.
Signing in adds restarts, logs, pausing Pi-hole and what Pi-hole blocks most.

```
dashboard/
├── part.toml                what pinest needs to know about it
├── pinest-dashboard.service, pinest-watchdog.service   systemd units
├── server/                  API on 127.0.0.1:9001 (Python standard library only)
│   ├── server.py             requests, warnings, restarts. The warning limits are at the top
│   ├── pi.py                 reads the Pi, runs systemctl and journalctl
│   ├── pihole.py             Pi-hole's numbers and pausing
│   ├── auth.py               password, sessions, sign-in limits
│   ├── history.py            7 days of readings
│   ├── passwords.py          sets the two passwords
│   ├── watchdog.py           restarts stuck services, a separate program. Its limits are at the top
│   └── sample.py, sample-services.json, test_server.py   made-up data and tests
└── web/                     Vite + React + TypeScript + Tailwind source, built into web/dist
```

`pinest` installs it. The app is in `/opt/pinest/base/dashboard`, its history in `/var/lib/pinest-dashboard`. It runs as the user `pinest`, who may
only restart the units in its list, and the Pi.

## Pages

| Address | What it is |
|---|---|
| `/` | Everything at a glance. Restarting things needs signing in |
| `/admin/login` | Sign in. Pages below lead here first, and back afterwards |
| `/admin/password` | Change the admin password |
| `/admin/logs/<id>` | The last 100 log lines of a service, such as `/admin/logs/pihole` |

## The two passwords

**Admin password**, for signing in to the dashboard, and to Pi-hole's page. `pinest setup` asks for it before it
installs anything. A Pi-hole that was already there keeps its own password, unless you say otherwise. At least 10 characters. It crosses the
home network unencrypted, so don't use it anywhere else.

To change it, choose "Change password" in the dashboard while signed in. Pi-hole's page gets the new one too, if it had the same
password. It can also be changed in Pi-hole. The dashboard asks Pi-hole when it doesn't know a password, and takes over the new one the first time it's
used, which signs out everyone else. Until then the old one still opens the dashboard, so sign in there right away if someone else knows it.
While Pi-hole is down, has no password or uses two-step sign-in, only the last known one works. Passwords that were kept separate stay separate.

If it's forgotten, choose a new one on the Pi (this also signs everyone out):

```bash
sudo pinest password admin
```

**Pi-hole app password**, so the dashboard can read Pi-hole's numbers and pause blocking. `pinest` makes it by itself, unless Pi-hole
already has one. Then make it yourself in Pi-hole's settings, on the web interface and API page (switch the settings from Basic to Expert
if it isn't there). Pi-hole has one app password at a time, so a new one replaces any you already use elsewhere. Without it, everything
but the Pi-hole section works. To add or replace it:

```bash
sudo pinest password pihole
```

They're stored in `/etc/pinest/dashboard`, readable by root and the dashboard only: the admin password as a salted hash, the app password as is.
The dashboard may overwrite the admin password's file, for "Change password", and nothing else there.

## Services

The list, the restart permission and the watchdog's checks come from each part's `part.toml`, explained in [`docs/development.md`](../../docs/development.md).
Services whose unit isn't installed are hidden.

## Automatic restarts

- **Crashed**: systemd starts it again after 5 s, and stops after 5 starts within 5 minutes. Pi-hole's own rule is 5 starts within
  1 minute, and Unbound keeps trying forever, because Pi-hole needs it.
- **Running but stuck**: `pinest-watchdog` checks every 30 s. After 3 failed checks in a row it restarts the service. After 3 restarts
  that didn't help it stops, and the page says "Gave up after 3 restarts". The count starts again after 5 good minutes.
- A service that was stopped on purpose stays stopped.
- A service that needs more than about a minute to start answering would be restarted too early: raise `MISSES` in `watchdog.py`.
- Pi-hole is checked by asking it a DNS question, because that's what the house depends on. Its web page isn't checked here;
  the home page does that. A Pi-hole setting (`dns.ignoreLocalhost`) keeps these questions out of its numbers.
- What it did is under "Recent actions" until the Pi restarts, and in `sudo journalctl -u pinest-watchdog -n 50`

## Good to know

- Warning limits: `LIMITS` at the top of `server/server.py`. They're the same for everyone for now.
- Sessions end after 30 minutes without a click, key or scroll. Five wrong passwords lock sign-in for that device for 5 minutes.
- "Updates waiting" counts from the package lists on the Pi, so it's as fresh as the last `sudo apt update`.
- Pi-hole's numbers are since midnight, from its database, and up to two minutes behind.
- When Caddy is down, this page is too. It's restarted automatically; if that fails, log in to the Pi over SSH and run `sudo systemctl restart caddy`.
- The API's own log: `sudo journalctl -u pinest-dashboard -n 50`

## Work on it

The page and API run on the PC with made-up data. In two terminals, from `dashboard/`:

```bash
python server/sample.py
npm --prefix web run dev
```

Open `http://localhost:5173`. The password, and the addresses that show each state (such as `/sample/hot`), are at the top of
`server/sample.py`. Tests, from `server/`: `python -m unittest`

## Without it

Set `dashboard = false` under `[parts]` in `/etc/pinest/pinest.toml` and run `sudo pinest apply`. The watchdog stays.
