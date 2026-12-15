# SPDX-License-Identifier: GPL-3.0-only
"""Install or restore individual OpiArch Violet user configuration templates."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .core import Error

ASSETS = Path("/usr/share/opiarch/violet")
COMPONENTS = {"foot": "foot/foot.ini", "starship": "starship.toml",
              "gtk3": "gtk-3.0/gtk.css", "gtk4": "gtk-4.0/gtk.css",
              "fish": "fish/conf.d/opiarch-violet.fish", "fastfetch": "fastfetch/config.jsonc"}


def read(path):
    if path.is_symlink() or path.exists() and (not path.is_file() or path.stat().st_size > 2 * 1024**2):
        raise Error("INVALID_ARGUMENT")
    return path.read_bytes() if path.exists() else None


def state(folder, value):
    operation, _, name = value.partition("-")
    if operation not in {"install", "restore"} or name not in COMPONENTS:
        raise Error("INVALID_ARGUMENT")
    path = folder.parent / COMPONENTS[name]
    if path.parent.resolve() != path.parent:
        raise Error("INVALID_ARGUMENT")
    template = read(ASSETS / path.name)
    if template is None:
        raise Error("NOT_INSTALLED")
    journal = folder / ("violet-" + name + ".json")
    raw = read(journal)
    previous = json.loads(raw) if raw is not None else None
    current = read(path)
    if operation == "install":
        if previous is not None and (previous["applied"] != checksum(template)
                                     or previous["original"] != encoded(current)):
            raise Error("STALE_PLAN")
        if current is not None and len(current) > 1024**2:
            raise Error("INVALID_ARGUMENT")
        target = template
    else:
        if previous is None or previous["applied"] != checksum(current):
            raise Error("STALE_PLAN")
        saved = previous["original"]
        target = base64.b64decode(saved, validate=True) if saved is not None else None
    return path, journal, current, target


def encoded(value):
    return base64.b64encode(value).decode() if value is not None else None


def checksum(value):
    return hashlib.sha256(value).hexdigest() if value is not None else None


def atomic(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".opiarch-violet-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(name).unlink(missing_ok=True)


def apply(folder, value):
    path, journal, current, target = state(folder, value)
    installing = value.startswith("install-")
    if installing:
        atomic(journal, json.dumps({"original": encoded(current), "applied": checksum(target)}).encode())
    if target is None:
        path.unlink(missing_ok=True)
    else:
        atomic(path, target)
    if read(path) != target:
        raise Error("OPERATION_FAILED")
    if not installing:
        journal.unlink()
