"""Does the work in a process of its own, so a lost connection never stops it halfway. What it does goes in a log."""

import json
import os
import signal
import sys
import time
import traceback

from .install import InstallError

LOG = "/var/log/pinest.log"      # the last one, and .1 is the one before
LOCK = "/run/pinest.lock"
BUSY = ("pinest is still at work here, maybe from a connection that was lost or from the dashboard. It finishes by itself.\n"
        f"To see how far it is: sudo tail -f {LOG}")
MORE = f"Everything it did is in: sudo less {LOG}"


def check_free():
    """InstallError while another one is at work."""
    import fcntl
    try:
        with open(LOCK, encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        pass
    except BlockingIOError:
        raise InstallError(BUSY) from None


def start(installer, work):
    """Starts work() apart. Gives a function that follows it, and ends the way work() does."""
    import fcntl
    check_free()
    lock = open(os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o644), "w", encoding="utf-8")
    for wait in (0.1,) * 20 + (None,):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if wait is None:
                raise InstallError(BUSY) from None
            time.sleep(wait)      # check_free() and the dashboard hold it for a moment when they look
    if os.path.exists(LOG):
        os.replace(LOG, f"{LOG}.1")
    log = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    receive, send = os.pipe()
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(receive)
            _work(installer, work, log, send)
        finally:
            os._exit(0)      # the lock goes with it
    for number in (send, log):
        os.close(number)
    lock.close()
    return lambda: _follow(installer, pid, receive)


def _work(installer, work, log, send):
    os.setsid()      # away from the terminal, and from what sudo stops when that goes
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    nothing = os.open(os.devnull, os.O_RDONLY)
    for number, target in ((nothing, 0), (log, 1), (log, 2)):
        os.dup2(number, target)

    def write(text):
        os.write(log, "".join(f"{time.strftime('%H:%M:%S')}  {line}\n" for line in text.splitlines()).encode("utf-8", "replace"))

    def tell(**event):
        try:
            os.write(send, json.dumps(event).encode() + b"\n")
        except BrokenPipeError:
            pass      # nobody is watching any more

    def say(text):
        write(text)
        tell(say=text)

    installer.say, installer.m.log = say, write
    write(time.strftime("Started on %d %B %Y"))
    end = {}
    try:
        work()
        write("Done.")
    except KeyboardInterrupt:
        write("Stopped with Ctrl+C.")
        end = {"stopped": True}
    except InstallError as exc:
        write(f"It failed: {exc}")
        end = {"error": str(exc)}
    except BaseException as exc:
        write(traceback.format_exc())
        end = {"error": f"Something unexpected went wrong: {type(exc).__name__}: {exc}"}
    tell(end=end, restart=installer.restart_needed)


def _follow(installer, pid, receive):
    end = None
    with open(receive, encoding="utf-8") as events:
        asked = False
        while True:
            try:
                line = events.readline()
                if not line:
                    break
                event = json.loads(line)
                if "say" in event:
                    installer.say(event["say"])
                else:
                    end, installer.restart_needed = event["end"], event["restart"]
            except KeyboardInterrupt:
                if not asked:      # once: it may be putting Pi-hole back on
                    asked = True
                    os.killpg(pid, signal.SIGINT)
    os.waitpid(pid, 0)
    installer.m.reread()
    if end is None:
        raise InstallError(f"It ended unexpectedly. {MORE}")
    if end.get("stopped"):
        raise KeyboardInterrupt
    if "error" in end:
        raise InstallError(end["error"] + ("" if end["error"].startswith("Nothing was changed") else f"\n{MORE}"))
