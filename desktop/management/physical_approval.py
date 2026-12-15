# SPDX-License-Identifier: GPL-3.0-only
"""Read signed owner authorizations from fixed, administrator-managed locations."""
import json
import os
import re
from pathlib import Path
import tempfile
import time
import subprocess

from . import repository, snapshots
from .core import Error, digest

DIRECTORY = Path("/etc/opiarch/physical-approval")


def read_signed(name):
    """Use the locally enrolled OpiArch owner key, never a key in the approval."""
    path = DIRECTORY / (name + ".json")
    snapshots.trusted(DIRECTORY.parent, directory=True)
    snapshots.trusted(DIRECTORY, directory=True)
    with tempfile.TemporaryDirectory(prefix="opiarch-owner-") as home:
        local = Path(home) / "approval.json"
        for suffix in ("", ".sig"):
            original = Path(str(path) + suffix)
            snapshots.trusted(original)
            with original.open("rb") as stream:
                data = stream.read(16385)
            if not 0 < len(data) <= 16384:
                raise ValueError("invalid owner approval size")
            Path(str(local) + suffix).write_bytes(data)
        key = repository.owner_key(home)
        repository.verify(home, key, local)
        return json.loads(local.read_text())


def live_storage_claim():
    try:
        approval = read_signed("storage")
        now = int(time.clock_gettime(time.CLOCK_BOOTTIME))
        start = approval["issued_boottime"]
        if (set(approval) == {"scope", "issued_boottime"} and isinstance(approval["scope"], dict)
                and type(start) is int and 0 <= now - start < 300):
            return approval["scope"]
    except (Error, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        pass
    return None


def preferred_storage_token(scope, device):
    token = scope.get("plan_token") if scope and scope.get("device") == device else None
    return token if isinstance(token, str) and re.fullmatch(r"[a-f0-9]{64}", token) else None


def storage_approval(scope):
    approved = live_storage_claim()
    return approved is not None and digest(approved) == digest(scope)


def consume(token):
    folder = snapshots.STATE / "used-storage-approvals"
    folder.mkdir(mode=0o700, exist_ok=True)
    snapshots.trusted(folder, directory=True, mode_mask=0o077)
    try:
        with (folder / token).open("x") as receipt:
            receipt.flush()
            os.fsync(receipt.fileno())
    except FileExistsError:
        raise Error("STALE_PLAN") from None
    snapshots.flush_directory(folder)
