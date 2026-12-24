# Dashboard

The page at `/dashboard` on the home's domain, such as `http://home.internal/dashboard`: is the Pi OK, and if not, fix it from here. Anyone at home sees the state of the Pi.
Signing in adds restarts, logs, pausing Pi-hole and what Pi-hole blocks most.

```
dashboard/
├── part.toml                what pinest needs to know about it
├── pinest-dashboard.service, pinest-watchdog.service, pinest-update.service   systemd units
└── server/                  API on 127.0.0.1:9001 (Python standard library only)
    ├── server.py             requests, warnings, restarts. The warning limits are at the top
    ├── pi.py                 reads the Pi, runs systemctl and journalctl
    ├── pihole.py             Pi-hole's numbers and pausing
    ├── auth.py               password, sessions, sign-in limits
    ├── history.py            7 days of readings
    ├── updates.py            whether there's a new release, and how far an update is
    ├── passwords.py          saves the two passwords, for `pinest password`
    ├── watchdog.py           restarts stuck services, a separate program. Its limits are at the top
    └── sample.py, sample-services.json, test_server.py   made-up data and tests
```

`pinest` installs it. The app is in `/opt/pinest/base/dashboard`, its history in `/var/lib/pinest-dashboard`. It runs as the user `pinest`, who may
only restart the units in its list and the Pi, and start an update.

## Pages

| Address | What it is |
|---|---|
| `/dashboard` | Everything at a glance. Restarting things needs signing in |
| `/sign-in` | Sign in, for the home page and the apps page too. Pages below lead here first, and back afterwards |
| `/password` | Change the admin password |
| `/update` | Update ThePiNest: what will happen, how far it is, and how it ended |
| `/dashboard/logs/<id>` | The last 100 log lines of a service, such as `/dashboard/logs/pihole` |

## The two passwords

**Admin password**, for signing in to the dashboard, and to Pi-hole's page. `pinest setup` asks for it before it
installs anything. A Pi-hole that was already there keeps its own password, unless you say otherwise. At least 10 characters. It crosses the
home network unencrypted, so don't use it anywhere else.

Change it in the dashboard ("Change password") or in Pi-hole: it's always the same one, and Pi-hole decides what it is. The dashboard asks
Pi-hole at every sign-in, and changes the password in both places or not at all. It has a copy for when Pi-hole is down, so you can still
sign in and restart it. With two-step sign-in in Pi-hole, change the password there. Passwords that were kept separate in the setup stay separate.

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

## Updates of ThePiNest

About once a day the Pi asks GitHub for the number of the newest release. Your browser never does. When there's a newer one, everyone sees a line at the top
with a link to what's new, and the admin can install it.

The dashboard doesn't install anything itself. It may only start `pinest-update.service`, which runs `pinest update` as root and always takes the newest
release: nothing from the page reaches it. An update that was started in a terminal shows up here too, and only one runs at a time. How it goes is in
`/var/lib/pinest/update.json`, so the page can be closed, and finds its way back after the dashboard restarts. If the new version doesn't work, the version
before comes back. [What that covers](../../docs/install.md#later). Its log: `sudo less /var/log/pinest.log`

## Automatic restarts

- **Crashed**: systemd starts it again after 5 s, and stops after 5 starts within 5 minutes. Pi-hole's own rule is 5 starts within
  1 minute, and Unbound keeps trying forever, because Pi-hole needs it.
- **Running but stuck**: `pinest-watchdog` checks every 30 s. After 3 failed checks in a row it restarts the service. After 3 restarts
  that didn't help it stops, and the page says that it was restarted 3 times and that it didn't help. The count starts again after 5 good minutes.
- A service that was stopped on purpose stays stopped.
- A service that needs more than about a minute to start answering would be restarted too early: raise `MISSES` in `watchdog.py`.
- Pi-hole is checked by asking it a DNS question, because that's what the house depends on. Its web page isn't checked here;
  the home page does that. A Pi-hole setting (`dns.ignoreLocalhost`) keeps these questions out of its numbers.
- What it did is under "Recent actions" until the Pi restarts, and in `sudo journalctl -u pinest-watchdog -n 50`

## Good to know

- Names on the internet: once a minute the dashboard looks up a random one through Pi-hole, because all services can run while no website opens. After 3 failed
  lookups in a row the page says so, and why. It never changes anything by itself. `NAMES_EVERY` and the lines below it in `server/server.py` say how often.
- Warning limits: `LIMITS` at the top of `server/server.py`. They're the same for everyone for now.
- Sessions end after 30 minutes without a click, key or scroll. Five wrong passwords lock sign-in for that device for 5 minutes.
- "Updates waiting" counts from the package lists on the Pi, so it's as fresh as the last `sudo apt update`.
- Pi-hole's numbers are since midnight, from its database, and up to two minutes behind.
- When Caddy is down, this page is too. It's restarted automatically; if that fails, log in to the Pi over SSH and run `sudo systemctl restart caddy`.
- The API's own log: `sudo journalctl -u pinest-dashboard -n 50`

## Work on it

The page is in [`base/web`](../web), with the home page and the apps page. It and the API run on the PC with made-up data. In two terminals, from `base/`:

```bash
python dashboard/server/sample.py
npm --prefix web run dev
```

Open `http://localhost:5174/dashboard`. The password, and the addresses that show each state (such as `/sample/hot`), are at the top of
`server/sample.py`. Tests, from `server/`: `python -m unittest`

## Without it

Set `dashboard = false` under `[parts]` in `/etc/pinest/pinest.toml` and run `sudo pinest apply`. The watchdog stays.
