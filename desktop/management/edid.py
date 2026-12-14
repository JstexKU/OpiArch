# SPDX-License-Identifier: GPL-3.0-only
"""Validate EDID files and export the original bytes reported by DRM."""
import hashlib
import os
from pathlib import Path
import re

from .core import Error

HEADER = bytes.fromhex("00ffffffffffff00")
CONNECTOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,40}")


def validate(data):
    if (len(data) not in range(128, 4097, 128) or data[:8] != HEADER or
            data[18] != 1 or data[126] != len(data) // 128 - 1 or
            any(sum(data[index:index + 128]) % 256 for index in range(0, len(data), 128))):
        raise Error("INVALID_ARGUMENT")
    manufacturer = int.from_bytes(data[8:10], "big")
    letters = [(manufacturer >> shift) & 31 for shift in (10, 5, 0)]
    if not all(1 <= letter <= 26 for letter in letters):
        raise Error("INVALID_ARGUMENT")
    return {"manufacturer": "".join(chr(64 + letter) for letter in letters),
            "product": int.from_bytes(data[10:12], "little"), "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def read_profile(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise Error("INVALID_ARGUMENT")
    with path.open("rb") as stream:
        return stream.read(4097)


def inspect(path):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    return validate(read_profile(path))


def live_read(device):
    if not CONNECTOR.fullmatch(device):
        raise Error("INVALID_ARGUMENT")
    paths = list(Path("/sys/class/drm").glob("card[0-9]*-" + device + "/edid"))
    if len(paths) != 1:
        raise Error("UNSUPPORTED")
    with paths[0].open("rb") as stream:
        return stream.read(4097)


def write_new(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def export(device, output):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    data = live_read(device)
    result = validate(data)
    write_new(output, data)
    return result


def import_profile(device, path):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    live = validate(live_read(device))
    data = read_profile(path)
    patched = validate(data)
    if any(patched[key] != live[key] for key in ("manufacturer", "product")):
        raise Error("PRECONDITION_FAILED")
    folder = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "opiarch/edid"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.geteuid() or folder.stat().st_mode & 0o077:
        raise Error("NOT_AUTHORIZED")
    target = folder / f'{device}-{live["sha256"]}-{patched["sha256"]}.bin'
    try:
        write_new(target, data)
    except FileExistsError:
        if inspect(target) != patched:
            raise Error("OPERATION_FAILED") from None
    return patched | {"connector": device, "original_sha256": live["sha256"], "stored": True}
