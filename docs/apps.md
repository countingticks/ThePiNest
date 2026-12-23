# Writing an app

An app is a folder with a small Python program and, if you like, a page. ThePiNest does the rest: the web address, a place on the home page and the dashboard, starting
it with the Pi, restarting it when it's stuck, and keeping it away from everything else.

**The format can still change until apps have been out for a while.** Then this page says so.

## Start

You need Python 3.11 or newer, and for a page with React also [Node.js](https://nodejs.org). Then get a copy of this repository, and in its folder run:

```
python -m pinest new apps/todo
python -m pinest try apps/todo
```

The first command makes a small app that already works: a list that everyone at home shares. The second one runs it at `http://localhost:8400`. Change its files and
reload the page. When you change the program, it starts again by itself.

For a page with React, use `python -m pinest new apps/todo --react`. `try` then also says which command shows your changes while you type.

`try` runs the app without the closed box it has on the Pi. So only use it for code that you trust, and test on the Pi before you share something.

## What to build it with

| Part | What to use |
|---|---|
| The program | Python with its standard library, nothing else. Every package would be more code from strangers that someone has to read |
| What it saves | SQLite, which is part of Python |
| The page | Anything that ends up as HTML, CSS and JavaScript files. **Plain files** are enough for something small. For more, `--react` gives you Vite, React, TypeScript and Tailwind |
| Between them | `fetch("/api/...")` with JSON. To see what others changed, ask again every few seconds |

To use [shadcn/ui](https://ui.shadcn.com) in the React version, run `npx shadcn@latest init` in `web`. Vue, Svelte and others work too, as long as `npm run build` makes the page.

`apps/notes` is another small one to read. It's a demo, so it can't be installed from the list.

## The folder

```
todo/
├── app.toml       what it is
├── server/        the program
├── web/           the page, if it has one. With React, its source, and what's built from it in web/dist
├── LICENSE        only needed to share it
├── README.md      optional
└── tests/         optional, stays on your computer
```

Only what's in this list is installed, without `tests` and files that begin with a dot. Links aren't allowed. All together it can have 2000 files and 30 MB.

## app.toml

```toml
format = 1
id = "todo"
name = "To-dos"
description = "Shared lists for everyone at home."
version = "1.0.0"
start = "server/server.py"

[web]
files = "web"
```

| Setting | What it is |
|---|---|
| `format` | Always 1 |
| `id` | 2 to 20 lowercase letters, numbers and dashes. It never changes, because the saved data belongs to it |
| `name`, `description` | What people see on the home page |
| `version` | Three numbers. Make it higher for every change you install or share |
| `start` | The Python file in `server/` that runs |
| `address` | Optional: the address to suggest, if it isn't the `id`. `todo` becomes `http://todo.home.internal`. Everyone can choose another one |
| `memory` | Optional: the most it can use, from `"32M"` to `"1024M"`. Without it, that's 128 MB |
| `restart` | Optional: what a restart means for people, shown before they confirm it |
| `author`, `license` | Needed to share it |
| `source` | Optional: a link to its own page, with `https://` |
| `[web] files` | The folder of the finished page, `web` or one inside it such as `web/dist`. It needs an `index.html` |

There's no port to choose, and nothing to register anywhere.

## The program

It runs with Debian's Python 3.13 and only the standard library, and gets three environment variables:

| Variable | What it is |
|---|---|
| `PORT` | Answer HTTP on `127.0.0.1` with this port |
| `DATA` | The folder for everything you want to keep. A SQLite database is a good choice |
| `ADDRESS` | Its web address, such as `http://todo.home.internal` |

- With a page, only addresses that begin with `/api/` come to the program. Without one, all of them do.
- It has to answer `/` with something below 500, also when that's a 404. That's how ThePiNest sees that it's all right. If it stops answering, it's restarted.
- What it prints is its log on the dashboard.
- It can be stopped at any moment, so write in a way that survives that. SQLite does.
- Accept changes only when the `Origin` header is your `ADDRESS`. Otherwise other pages could make them in someone's browser.
- A new version gets the data of the one before. If it doesn't start, the old version comes back with its data as it was.

## The bar at the top

ThePiNest puts a bar with links to Home, Apps and Dashboard over your page, so nobody gets stuck in an app, and a button for light or dark. It's there by itself, also with `try`, and your files stay as they are.
It scrolls away with the page and doesn't mix with your styles. With `npm run dev` it isn't shown.

- **A page that fills the window** should leave room for it: `height: calc(100dvh - var(--pinest-bar, 0px))`.
- **Light or dark** is what someone chose with the button, on any page or in any app. Light is the default, and what the device is set to doesn't count.
  For dark, `<html>` gets `data-pinest-theme="dark"`, so put your dark colours under `:root[data-pinest-theme="dark"]`. The apps that `pinest new` makes do that already.
- **Something that stays at the top** works with `position: sticky`. With `fixed` it would cover the bar.
- **Other pages than `index.html`**, and apps whose program makes the pages itself, need this line in their `<head>`: `<script src="/.pinest/bar.js"></script>`

Addresses that begin with `/.pinest/` belong to ThePiNest and never reach your program.

## What an app can't do

Every app runs in a closed box, whoever wrote it. This isn't something you can turn off or ask for:

- **No network.** Not the internet, not other devices, not other programs on the Pi. The only way in is its web address.
- **No files** besides its own, which it can only read, and `DATA`. `/tmp` has 64 MB and is emptied at every start.
- **No other programs.** There's no shell, and nothing that it writes can be started or loaded.
- **Limits** for memory, 64 threads, and 512 MB for each file.
- **In the browser**, the page can only load from its own address and send to it. So bring fonts and libraries along. Scripts and event handlers inside the HTML don't run: put
  them in files.

If your app needs something that isn't possible, open an issue. It could become a permission that people see before they install an app.

## On your own Pi

```
python -m pinest pack apps/todo
scp todo-1.0.0.tar.gz pi@192.168.1.50:
ssh -t pi@192.168.1.50 sudo pinest install ./todo-1.0.0.tar.gz
```

`pack` builds the page if that's needed, says everything that's wrong at once, and makes one file with only what the Pi needs. For the next version, make `version` higher and
do the same again. Nobody has to approve an app that you only use yourself.

| Command | What it does |
|---|---|
| `pinest apps` | What you have, and what you can install. The page `http://home.internal/apps` shows the same |
| `sudo pinest address todo lists` | Moves it to `http://lists.home.internal` |
| `sudo pinest remove todo` | Removes it. What you saved in it stays, unless you say otherwise |
| `sudo journalctl -u pinest-app-todo -n 50` | What it printed |

## Sharing it

1. Add `author` and `license` to `app.toml`, and the text of the license as `LICENSE`.
2. Make a pull request that only changes `apps/todo/`. For a new version of it too, with a higher `version`.
3. GitHub builds the page from your source, installs the app in its closed box, and says whether it works. If something's wrong, change it in the same pull request.
4. Someone reads the code and accepts it. **That's all:** GitHub publishes it by itself, and some minutes later everyone can install it, on their page `http://home.internal/apps` or with `sudo pinest install todo`.

Don't add `web/dist` or `node_modules` to the pull request. Git leaves them out by itself. What people get is always built from the source that was read, so:

- Add `package-lock.json`. All packages have to come from npm, and `npm run build` has to work without the internet and without scripts that packages run when they're installed.
- Keep it readable: no minified or packed files without their source, and as few packages as you can.
- Say in the pull request what the app does and, for a new version, what's new.
