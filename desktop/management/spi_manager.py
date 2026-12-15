# SPDX-License-Identifier: GPL-3.0-only
"""Read-only NOR backup through the installed bootloader backend."""
import json
import os
from pathlib import Path
import re
import sys
import subprocess
import uuid

from . import packages, snapshots
from .core import Error

HELPER = "/usr/lib/opiarch/manage-spi-backup"
BACKEND = "/usr/bin/opiarch-boot"


def request(operation, device, polkit=False, action=None, value=None, token=None):
    if not isinstance(device, str) or not re.fullmatch(r"mtd[0-9]{1,4}", device):
        raise Error("INVALID_ARGUMENT")
    if operation == "transaction-plan" and polkit and action in {"update", "restore"}:
        return packages.authorize(["/usr/bin/pkexec", HELPER, device, action])
    if operation in {"register", "authorization", "transaction-plan", "execute"} and not polkit:
        from . import spi_owner
        return spi_owner.request(operation, device, action, value, token)
    if operation == "plan" and not polkit:
        return json.loads(packages.capture(BACKEND, "plan", "--medium", "spi", "--device", device, timeout=30))
    if operation != "backup":
        raise Error("INVALID_ARGUMENT")
    if polkit:
        return packages.authorize(["/usr/bin/pkexec", HELPER, device])
    return backup(device)


def backup(device):
    with snapshots.lock():
        folder = snapshots.STATE / "spi-backups"
        folder.mkdir(mode=0o700, exist_ok=True)
        snapshots.trusted(folder, directory=True, mode_mask=0o077)
        path = folder / ("backup-" + uuid.uuid4().hex)
        record = json.loads(packages.capture(BACKEND, "backup", "--device", device, "--output", str(path),
                                             timeout=120))
        return {"backup": str(path), "sha256": record["sha256"], "bytes": record["bytes"], "verified": True}


def main():
    try:
        if len(sys.argv) not in (2, 3) or os.geteuid() != 0:
            raise Error("NOT_AUTHORIZED")
        result = (request("backup", sys.argv[1]) if len(sys.argv) == 2 else
                  request("transaction-plan", sys.argv[1], action=sys.argv[2]))
        print("OPIARCH_RESULT " + json.dumps(result))
    except Error as exc:
        sys.exit("OPIARCH_ERROR " + (exc.reason or exc.code))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        sys.exit("OPIARCH_ERROR TRANSACTION")
