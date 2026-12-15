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
from .core import Error, localized

HELPER = "/usr/lib/opiarch/manage-spi-backup"
BACKEND = "/usr/bin/opiarch-boot"


DETAILS = {
    "SPI_ENROLLMENT": ("Register this board with a valid signed owner enrollment first.",
                       "Сначала зарегистрируйте плату с действующей подписью владельца."),
    "SPI_APPROVAL": ("A valid signed owner authorization is required for this SPI operation.",
                     "Для этой операции SPI нужно действующее подписанное разрешение владельца."),
    "SPI_RECOVERY": ("Boot the qualified RAM Recovery for this board and check its storage layout.",
                     "Загрузите квалифицированную RAM Recovery для этой платы и проверьте схему накопителей."),
    "SPI_CONSOLE": ("Switch to the active local text console and review the SPI operation from there.",
                    "Переключитесь на активную локальную текстовую консоль и проверьте операцию SPI оттуда."),
    "SPI_LEDGER": ("Check the enrolled external SPI approval ledger.",
                   "Проверьте зарегистрированный внешний журнал разрешений SPI."),
    "SPI_BACKUP": ("Provide the private verified original SPI backup for this board.",
                   "Предоставьте закрытую проверенную резервную копию исходного SPI этой платы."),
    "SPI_REVIEW": ("SPI verification failed. Check the target, original backup and qualified bootloader files.",
                   "Не удалось проверить SPI. Проверьте цель, исходную копию и файлы квалифицированного загрузчика."),
}

BLOCKERS = {
    "signed SPI authorization required": "SPI_APPROVAL",
    "boot the physically qualified RAM Recovery first": "SPI_RECOVERY",
    "recovery root/boot is not the qualified SD": "SPI_RECOVERY",
    "NVMe must remain unmounted": "SPI_RECOVERY",
    "SPI writes require the active foreground local virtual console": "SPI_CONSOLE",
    "no pinned SPI release/owner signer enrolled": "SPI_ENROLLMENT",
    "no qualified identity for this physical board": "SPI_ENROLLMENT",
    "hardware OTP identity probe unavailable": "SPI_ENROLLMENT",
    "hardware OTP identity does not match the qualified board": "SPI_ENROLLMENT",
    "external SPI approval ledger is not enrolled": "SPI_LEDGER",
}


def reason(key):
    return Error("PRECONDITION_FAILED", key, localized(*DETAILS[key]))


def blocker_detail(message):
    key = BLOCKERS.get(message)
    return localized(*DETAILS[key]) if key else localized(message, message)


def request(operation, device, polkit=False, action=None, value=None, token=None):
    if not isinstance(device, str) or not re.fullmatch(r"mtd[0-9]{1,4}", device):
        raise Error("INVALID_ARGUMENT")
    if operation in {"local-plan", "local-authorize", "local-execute"} and not polkit:
        from . import spi_local
        return spi_local.request(operation, device, action, value, token)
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
        sys.exit("OPIARCH_ERROR SPI_REVIEW")
