# Home page

The page at the home's own domain, such as `http://home.internal`: every service on the Pi, whether it answers, and a link to it.

```
home/
├── part.toml             what pinest needs to know about it
├── pinest-home.service   systemd unit that keeps the API running
└── server/               API on 127.0.0.1:9000 (Python standard library only), and its tests
```

`pinest` installs it. The list comes from `/etc/pinest/generated/home.json`, which `pinest` writes from the installed parts and apps.
To add your own links, use `[[links]]` in `/etc/pinest/pinest.toml`, then run `sudo pinest apply`.

The page itself is in [`base/web`](../web), one project (Vite, React, TypeScript, Tailwind) for the home page, the dashboard and the apps page.

A service with an address but no web page, such as a game server, shows that address, with a button that copies it.

## Work on it

Needs Python and Node.js on the PC. The API for the live preview, from the main folder, in PowerShell:

```powershell
python -m pinest generate pinest/pinest.example.toml out
$env:HOME_PAGE_SERVICES = "out/etc/pinest/generated/home.json"
python base/home/server/server.py
```

Most services show as down, because they aren't on the PC. In another terminal, from `base/web/`:

```bash
npm ci
npm run dev      # live preview
npm run build    # type-checks and writes dist
```

On Windows, keep the folder path short: the TypeScript compiler crashes in very deep folders.
