# Working on ThePiNest

ThePiNest sets up a home server on a Raspberry Pi: Pi-hole, encrypted DNS through Unbound, Caddy, a home page and a dashboard.
`pinest` reads one settings file, generates every config from it, installs everything and can undo it.
It has been tested on a clean Debian 13 (x86, in WSL) and on a Raspberry Pi 5 over Wi-Fi.

## Layout

| Path | What it is |
|---|---|
| `pinest/` | The command. `settings.py` reads and checks `pinest.toml`, `parts.py` reads the parts, `generate.py` makes the files, `install.py` applies and undoes them, `uninstall.py` removes everything, `machine.py` does every change to files and services. `apps.py` reads apps, writes the box each one runs in, and gets them in and out, `store.py` has the list on GitHub and the downloads. `asked.py` does what the apps page asked for. `writing.py` is for people who write an app: `new`, `try` and `pack`. `setup.py` asks the questions, `terminal.py` is their colourful version with the progress, `network.py` finds the address and router, `doctor.py` tests and advises, `update.py` installs a newer release and goes back when it doesn't work, `pihole.py` does the same with a new Pi-hole, `backup.py` makes a backup and puts it back, `apart.py` runs the work in a process of its own, with a log |
| `install.sh` | Copies a release to `/opt/pinest` and adds the command. The first time it goes on with `pinest setup` |
| `docs/` | The guide (`install.md`), and this page. Its pictures aren't in the download. `router.md` is also on the Pi, because `pinest router` and `doctor` point to it |
| `base/*/part.toml` | What each part needs around it, see below |
| `apps/` | Apps that anyone can install, each in its own folder. They aren't in the release download. How to write one is in `docs/apps.md` |
| `templates/` | The two apps that `pinest new` copies. They aren't in the release download either |
| `tests/` | Tests for `pinest/`. `tests/debian` installs and updates a release in a clean Debian, and has an app that tries to break out |
| `tools/` | `package.sh` makes the release download, `build_apps.py` builds their pages in a closed container, `package_apps.py` packs the apps and makes the list of them, `licenses.mjs` collects the licenses of what's in the pages |
| `.github/workflows` | The same checks on GitHub for every push, the release, and publishing the apps |
| `base/home`, `base/dashboard`, `base/apps` | `server/` is a Python API on localhost, each with its own user and rights |
| `base/web` | Their three pages, in one project: `src/home`, `src/dashboard` and `src/apps`. They share one address, and with it the sign-in. `src/components` has what they look like: `Landscape.tsx` is the top of every page with its menu, `Drawing.tsx` the house and what it can say, `Page.tsx` a page with one card, and the colours are in `index.css`. `motion.ts` is how one page turns into another and how rows and the card move when something on a page changes, `Moves.tsx` has the smaller movements, and `sky.ts` how day turns into night. `bar.js` is the bar over every app and Pi-hole, and `bar-part.js` brings it to Pi-hole |
| `base/unbound`, `base/pihole`, `base/caddy` | What `pinest` needs to know about them |
| `base/system` | Settings of the Pi itself. Done by `install.py` |

On the Pi: the release in `/opt/pinest`, settings in `/etc/pinest`, generated files in `/etc/pinest/generated`, and how everything was before
in `/var/lib/pinest`, for undo. `added.json` there lists what was installed, and stays after undo, for uninstall. `update.json` says how the last update went,
for the dashboard, and `app-work.json` the same about an app, for the apps page. `restore.json` is there until a backup is completely back. During an update, `/opt/pinest.old` is the last version that worked. Installed apps are in `/opt/pinest-apps`, and what people save in them is
in `/var/lib/pinest-apps`.

## part.toml

One per part of the base. Apps have an `app.toml` instead, which can say much less. The web address, home page entry, dashboard entry, watchdog check and restart
permission all come from it.

| Setting | What it does |
|---|---|
| `id`, `name` | Unique short name, and the name people see |
| `the` | The name in the middle of a sentence, such as `the home page` |
| `unit` | The systemd unit, ending in `.service`. The dashboard may restart it |
| `check` | What must answer: `http://…`, `tcp://host:port` or `dns://ip:port`. Apps get `unix:` with their door |
| `restart` | What a restart does, shown before confirming. `{domain}` becomes the home's domain |
| `port` | Only for things that aren't websites, such as a game server |
| `[web]` | A website: `subdomain` and `port`. `start` is the path to open first. `bar` is a script that all its pages load: Caddy brings ThePiNest's bar in with it, see `bar-part.js`. ThePiNest's own pages have a `path` on the home's address instead, see `pages_site` in `generate.py` |
| `[home_page]` | Lists it on the home page: `description`, and its own `name` or `check` if they differ. With `apps_page = true` it's on the apps page instead, unless there's no dashboard |

## Commands

```
python -m unittest discover tests -t .              # tests for pinest/
python -m pinest generate pinest/pinest.example.toml out    # writes every generated file into out/, to look at
cd base/dashboard/server && python -m unittest     # the dashboard's tests; the same in base/home/server and base/apps/server
npm --prefix base/web ci                           # exact packages for the pages
npm --prefix base/web run build                    # type-checks and writes dist
python base/dashboard/server/sample.py             # the dashboard's API with made-up data, and base/apps/server/sample.py for the apps. Then:
npm --prefix base/web run dev                      # the pages, at http://localhost:5174
python tools/build_apps.py                         # the pages of apps that need it, with Docker or Podman
python tools/package_apps.py                       # out/apps: every app, packed, and the list
tools/package.sh                                   # out/thepinest.tar.gz, from the last commit and the built pages
sudo tests/debian/run.sh out/thepinest.tar.gz      # installs, updates and removes it in a clean Debian, on Debian or Ubuntu
```

## Making a release

1. Set `VERSION` in `pinest/__init__.py`, commit and push. Wait until the checks on GitHub pass.
2. Tag that commit with the same number and push the tag: `git tag v0.1.0`, then `git push origin v0.1.0`.
3. GitHub runs all checks again and makes a draft release with exactly the download it tested. Write what's new, and publish it.

`pinest update` and the commands in the README take the newest published release, so drafts and pre-releases reach nobody. Keep the names
`thepinest.tar.gz` and `thepinest.tar.gz.sha256`, and the folder `thepinest` in it: installed versions look for those. An installed version also starts
the new one with `pinest update --finish` and reads what it says, so the lines that `finish()` in `update.py` prints have to stay the same.

## Accepting an app

Merging is all there is to do. The workflow "Publish apps" then runs every check again and replaces the list in the release called `apps`, so everyone can install it a few
minutes later. Before you merge:

1. The pull request only changes `apps/<id>/`. If it touches anything else, such as `tools/` or `.github/`, don't trust its green checks.
2. The checks are green. For someone's first pull request, GitHub asks you to start them.
3. Read all of its code. The box keeps an app away from the Pi and the network, but it can't see whether a page pretends to be a sign-in page or sends people to another website.

- **To take one out:** delete its folder and merge that. Nobody can install it any more, but it stays where it's already installed.
- A version that's out never changes. A change needs a higher `version`, and the checks insist on it.
- The demo `apps/notes` never gets into the list, see `DEMOS` in `package_apps.py`.
- If publishing fails, GitHub sends you a mail, and the list stays as it was. When the reason was only a bad connection, start the workflow again.
- The release called `apps` has to stay a pre-release: otherwise `pinest update` would take it for the newest ThePiNest.

## Going back to an older release

When a release doesn't work somewhere, the version before it comes back and applies the settings its own way. So it has to understand what the new one left:

- `state.json`, `added.json`, `update.json` and the dashboard's own files only get new fields. What's in them never changes its meaning.
- Everything a version changes on the Pi goes through `Machine.manage` or a field that the version before already puts back.
- The new pages can meet the API of the version before for a moment, so a new field in its answers may be missing.
- A page can stay open while the version before comes back. A 404 for its question means that a version before 0.3.0 is there, and it goes to that one's address, see `isFromBefore` in `api.ts`.

## Rules

- The house must never lose internet because of the Pi. Test DNS before switching to it, and switch back if the test fails.
- Every installation can stop at any moment. The same command again must finish it, so write down what's going to happen before doing it.
- Work that changes the Pi runs through `apart.start`, so it survives a lost connection. Whatever belongs to it, such as saving the password, goes inside.
- Passwords in a command: add the word before it to `SECRET` in `machine.py`, which keeps it out of the log and the errors.
- `apply` can run any number of times. What it changes must show in `plan()`, so a second run has an empty plan (except for a blocklist that stays empty, which is tried again), and must go back with `undo`.
- `uninstall` removes only what `added.json` lists, and of that nothing that another package needs or that has settings of the owner's own.
- Commands print through `show` and `fail` and ask through `asker()`, so they look the same everywhere and still work in a plain terminal.
- Change files only through `Machine.manage`, which remembers what was there.
- Pi-hole's own files and pages are never changed, so it can be updated at any time. Use its command and its API, and accept only the answers we know.
- `blocklists` go through Pi-hole's API. Only lists that `pinest` added are ever removed, and someone's own Pi-hole doesn't get the default one.
- Change Pi-hole's settings only through `write_pihole`, which stops Pi-hole meanwhile. Otherwise a restart can hang for a minute.
- The watchdog asks DNS only for `localhost`, because a restart can't bring the internet back. The dashboard looks up real names too, and only warns: going on without
  encryption is for the owner to decide.
- `doctor` never changes anything, and its report can be shared: no passwords, MAC addresses or names someone looked up.
- An update downloads, checks and tries the new version before it touches the installed one. The new version then applies the settings itself. If that fails,
  the version that ran before puts itself back. `tests/test_update.py` cuts an update off at every change it makes, and each time the same command has to finish it.
- The dashboard can only start `pinest-update.service`, which takes nothing from the page. Never give that unit an argument, a file or an address to read
  that the dashboard's user can write.
- The apps page is a program of its own, with a user of its own, and it can only start `pinest-store-work.service`. That unit reads the request the page wrote, and
  `asked.py` doesn't trust it: only install, move or remove, an id, an address, and whether the data goes too, or update, which is only for `pihole`. Never a path, a web address, a version or a command.
  `tests/debian/page.sh` tries to get further as the page's user.
- Signing in counts for `http://home.internal` and nothing else. Its cookie never gets a `Domain`: the browser would then send it to every app. Every request that changes
  something has to come from that address (`Origin`), because apps count as the same site.
  Apps can set cookies for every address at home, so Caddy passes on only the ones with the right name, and the programs try each of those. `tests/debian/apps.sh` goes after all of it.
- The old addresses `dashboard.` and `apps.` only lead to the new ones, with temporary redirects. A page of 0.2.0 that's still open needs `/api/status` there.
- An app is never trusted, also not a reviewed one. What it can't do is in `BOX` in `apps.py` and in its site for Caddy, and `tests/debian/hostile` has to fail at all of it.
  Something new that apps may do is a new setting in `app.toml`, off by default and shown before installing. An app never gets commands, scripts or units of its own.
- Code from an app or its packages only runs in its box, or in the container of `build_apps.py`. Never in a job that may write to the repository.
- The bar over apps is `base/web/bar.js`. It runs inside pages that nobody here wrote, so it leaves no names behind, asks for nothing, and only has one link: back to the apps page, or to the home page when there's none. An app could take it out or change it,
  so nothing may ever depend on it. The app's own files stay as they are: Caddy serves a copy of its `index.html` with one line more.
- Pi-hole is on the apps page as if it were an app that's always installed. It's still a part of the base and never runs in the box for apps. Nobody can move or remove it there.
- Updating Pi-hole is its own `pihole -up`, and never by itself. It says that all went well also when it stopped halfway, so its exit code is never trusted: only the versions, DNS, blocking and its page count.
- Before that, `pihole.py` copies all of Pi-hole to `/var/lib/pinest/pihole-before`. That folder is there exactly as long as the update isn't finished, and whatever runs next puts it back: the same command, `apply`, `undo`,
  or `pinest-pihole-back.service`, which is only there meanwhile. `tests/test_pihole.py` cuts it off everywhere, and `tests/debian/pihole.sh` updates a real one.
- A backup is checked completely before anything changes, also its checksums and what kind of files are in it. Something new in it needs a higher `FORMAT` in `backup.py`, so an older version says "update first".
  It never has `state.json` or `added.json` in it: they say how one card was before, and on another one `undo` would do the wrong thing. It has no password that can be read, except the key of Pi-hole's own two-factor sign-in if that's on.
- Putting one back uses Pi-hole's own import, with the same copy and way back as an update. The import replaces all of Pi-hole's settings, so what belongs to this Pi goes in again before Pi-hole starts, see `only_here`.
  The history isn't in Pi-hole's export, so it's a copy of its database, never read into the memory. It has to come from the same or an older Pi-hole.
  `tests/test_backup.py` cuts it off at every change of its own, and `tests/debian/backup.sh` puts a real one on a Pi with another address.
- `/etc/pihole/versions` belongs to the user `pihole`, so for root it's only text: numbers to show and compare, never a part of a command.
- Over Pi-hole, the bar comes with a script that all its pages load: Caddy answers for that one with `bar-part.js`, which loads Pi-hole's own and then the bar. Pi-hole's files, pages and
  security rules stay as they are. When a new version doesn't load that script any more, only the bar is gone, and `tests/debian` says so. There it's light or dark like the device, as Pi-hole is by default.
- The bar stays slim (28 high) and in quiet colours, so it doesn't bother anyone who's using an app. It doesn't say who's signed in, which an app must not know.
- A page is shown when it's complete (`openSoon` in `motion.ts`), so nothing jumps or appears later. After a refresh it begins with the last answers, kept in the tab by `kept.ts`, which signing out empties.
- Browsers must never keep a page without asking: Caddy sends `no-cache` with every file except those in `assets`, whose names change with what's in them, and `gone.js` for a program that an update took away. Otherwise the old version stays, or a white page.
- Installed apps aren't on the home page. They're opened from the apps page.
- No field ever gets the focus by itself: not when a page or dialog opens, and not after a mistake. A field with the focus has a darker border and no ring around it.
- Light or dark is only what someone chose with the button, never what the device says, and light is the default. The choice is the cookie `pinest-theme` for every address at home,
  because apps follow it too, through the bar, see `theme.ts`. Apps can read and change it, so it must never decide anything but colours.
- Whatever goes wrong with an app is a note. It never stops `apply`, an update or the base.
- Settings come from `pinest.toml` and nowhere else. Generated files are never edited by hand.
- Python uses the standard library only. Don't add dependencies without asking.
- Servers listen on localhost and never run as root. Caddy is what the network sees.
- Nobody should end up with a password they've never seen: `setup` asks for it before installing. A page can't, because anyone on the network could be first.
- No passwords, tokens or personal details in the repository. Passwords go in files on the Pi that only root and their service can read.
- Lookups through `127.0.0.1` skip ad blocking. To test blocking, ask the Pi's network address.
- The questions work in every terminal: `setup.py` has them in plain text, and `terminal.py` only changes how they look. A new question needs a `label` for it.
- Nothing gets a line around it, also not when it has the focus. All buttons have a thin edge at the bottom, see `button.tsx` and `.raised` in `index.css`. What has the focus from the keyboard gets a tint, so it can still be seen.
- The sun and the moon have the same place on a page. On the pages with the street it's a different one, so they wander between pages. A part of the drawing that's on several pages keeps its name (`data-part`), otherwise it fades in again.
- Pages: plain rows instead of card grids, colour only when it means something, no emojis, fonts bundled and never loaded from the web.
- The drawing is decoration: the title next to it always says the same in words. It has to stay off the text in every window from 320 wide.
- There's one landscape for all pages (`Stage` in `Landscape.tsx`). A page only says what's different, and it keeps its last answers for when it's opened again.
- Motion never holds anyone up: address, focus and theme change at once, and only the look follows. With reduced motion, everything changes at once. No library for it.
- Going back, a page is scrolled to where it was before it moves, see `tops` in `nav.tsx`. Browsers do that one frame too late, and then everything jumps. On touch screens, the browser's back and forward never have a movement of ours: a swipe from the edge has the phone's own already, and not every browser says so.
- A row that can come, go or move says so with `data-row`, and `settle` in `motion.ts` does the rest. It needs a `key` that stays with what it shows. Text that changes in place goes in `Fade`.
- Every colour that differs between light and dark is a mix of both in `index.css`, so it can turn with the sky.
- Pages are plain HTTP, so what browsers only allow with HTTPS isn't there, such as `navigator.clipboard`.
- Apps stay in the order they were installed in, also after an update or a new address: it decides which home each one has on the apps page.
- Files that go to the Pi keep LF line endings.
