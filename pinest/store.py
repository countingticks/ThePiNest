"""The apps in the repository: the list on GitHub, and getting one of them. Nothing here writes to the disk or runs anything.

tools/package_apps.py makes both, and .github/workflows/apps.yml puts them in a release called "apps". That one is marked as a
pre-release, so "pinest update" never takes it for a new ThePiNest.
"""

import gzip
import hashlib
import io
import json
import re
import tarfile
import urllib.error
import urllib.request

from .apps import MAX_BYTES, VERSION, AppError, check_files, describe
from .settings import APP_ID

PLACE = "https://github.com/countingticks/ThePiNest/releases/download/apps"
MAX_LIST = 2 * 1024**2
MAX_ARCHIVE = 20 * 1024**2
FORMAT = 1


def fetch(name, most, place=None, timeout=30):
    request = urllib.request.Request(f"{place or PLACE}/{name}", headers={"User-Agent": "pinest"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        data = answer.read(most + 1)
    if len(data) > most:
        raise ValueError("it's too big")
    return data


def listed(place=None, timeout=30):
    """The apps in the repository. Entries that this version doesn't understand are left out. AppError when GitHub doesn't answer."""
    try:
        data = json.loads(fetch("apps.json", MAX_LIST, place, timeout))
        if data["format"] != FORMAT:
            raise AppError("The list of apps needs a newer ThePiNest. First run: sudo pinest update")
        return [app for app in data["apps"] if usable(app)]
    except urllib.error.HTTPError as exc:
        exc.close()
        raise AppError(f"The list of apps couldn't be downloaded from GitHub (it answers {exc.code}). Try again later.") from None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AppError(f"The list of apps couldn't be downloaded from GitHub: {exc}. Try again later.") from None


def usable(app):
    texts = ("id", "name", "description", "version", "author", "address", "file", "sha256")
    return (isinstance(app, dict) and all(isinstance(app.get(key), str) and app[key].isprintable() for key in texts)
            and bool(re.fullmatch(APP_ID, app["id"])) and bool(re.fullmatch(VERSION, app["version"])) and bool(re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.tar\.gz", app["file"]))
            and bool(re.fullmatch(r"[0-9a-f]{64}", app["sha256"])) and type(app.get("size")) is int and 0 < app["size"] <= MAX_ARCHIVE)


def download(entry, place=None):
    """{name: content}, once everything about it is right."""
    again = "Nothing was changed. Try again later."
    try:
        data = fetch(entry["file"], entry["size"], place)
    except (OSError, ValueError) as exc:
        raise AppError(f"{entry['name']} couldn't be downloaded from GitHub: {exc}. {again}") from None
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise AppError(f"The download of {entry['name']} is damaged: its checksum is wrong. {again}")
    files = unpack(data)
    app = check_files(files)
    if (app.id, app.version) != (entry["id"], entry["version"]):
        raise AppError(f"The download isn't {entry['name']} {entry['version']}, but {app.name} {app.version}. {again}")
    return files


def unpack(data):
    """Only into the memory. Links, devices and anything else that isn't a normal file are refused, and so is what grows too big."""
    files = {}
    try:
        with gzip.open(io.BytesIO(data)) as packed:
            tar = packed.read(2 * MAX_BYTES + 1)
        if len(tar) > 2 * MAX_BYTES:
            raise AppError("It's too big for an app.")
        with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as archive:
            for member in archive:
                if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.name in files:
                    raise AppError(f"This can't be part of an app: {member.name!r}")
                files[member.name] = archive.extractfile(member).read()
    except (OSError, EOFError, ValueError, tarfile.TarError) as exc:
        raise AppError(f"The archive can't be read: {exc}") from None
    return files


def unpack_file(path):
    """One that "pinest pack" made."""
    try:
        with open(path, "rb") as file:
            data = file.read(MAX_ARCHIVE + 1)
    except OSError as exc:
        raise AppError(f"{path} can't be read: {exc.strerror}") from None
    if len(data) > MAX_ARCHIVE:
        raise AppError("It's too big for an app.")
    return unpack(data)


def pack(files):
    """The same files always give the same archive."""
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, filename="") as packed, tarfile.open(fileobj=packed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, content in sorted(files.items()):
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(content), 0o644
            archive.addfile(member, io.BytesIO(content))
    return out.getvalue()


def entry(files):
    """(what the list says about this app, its archive)"""
    app, data = describe(files["app.toml"].decode("utf-8")), pack(files)
    checksum = hashlib.sha256(data).hexdigest()
    # With a piece of the checksum, so a list that's a moment old still finds the file it means.
    name = f"{app.id}-{app.version}-{checksum[:12]}.tar.gz"
    about = {key: getattr(app, key) for key in ("id", "name", "description", "version", "author", "license", "source", "address", "memory")}
    return about | {"file": name, "size": len(data), "sha256": checksum}, data
