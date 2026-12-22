# Writing an app

An app is a folder with a small Python program and, if you like, a page. ThePiNest does the rest: the web address, a place on the home page and the dashboard, starting
it with the Pi, restarting it when it's stuck, and keeping it away from everything else.

`apps/notes` is a demo to copy from. It isn't published, and it will go once there are real apps. **The format can still change until apps have been out for a while.** Then this page says so.

## The folder

```
todo/
├── app.toml       what it is
├── server/        the program
├── web/           the page, if it has one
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
| `[web] files` | The folder of the page, `web` or one inside it such as `web/dist`. It needs an `index.html` |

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

## What an app can't do

Every app runs in a closed box, whoever wrote it. This isn't something you can turn off or ask for:

- **No network.** Not the internet, not other devices, not other programs on the Pi. The only way in is its web address.
- **No files** besides its own, which it can only read, and `DATA`. `/tmp` has 64 MB and is emptied at every start.
- **No other programs.** There's no shell, and nothing that it writes can be started or loaded.
- **Limits** for memory, 64 threads, and 512 MB for each file.
- **In the browser**, the page can only load from its own address and send to it. So bring fonts and libraries along. Scripts and event handlers inside the HTML don't run: put
  them in files.

If your app needs something that isn't possible, open an issue. It could become a permission that people see before they install an app.

## Trying it

On your computer, from a copy of this repository:

```
python -m pinest check path/to/todo
```

It says everything that's wrong at once. To run the program itself, set `PORT` and `DATA`. Its page needs the Pi, because Caddy serves it.

Then copy the folder to the Pi and install it from there:

```
scp -r todo pi@192.168.1.50:
ssh -t pi@192.168.1.50 sudo pinest install ./todo
```

The same two commands install your next version. Nobody has to approve an app that you only use yourself.

| Command | What it does |
|---|---|
| `pinest apps` | What you have, and what you can install |
| `sudo pinest address todo lists` | Moves it to `http://lists.home.internal` |
| `sudo pinest remove todo` | Removes it. What you saved in it stays, unless you say otherwise |
| `sudo journalctl -u pinest-app-todo -n 50` | What it printed |

## Sharing it

Make a pull request that only adds `apps/todo/`, with `author`, `license` and a `LICENSE` file. GitHub checks it by itself, and then someone reads all of it. So keep it
readable: no minified or packed files without their source. After it's accepted, everyone can install it with `sudo pinest install todo`.
