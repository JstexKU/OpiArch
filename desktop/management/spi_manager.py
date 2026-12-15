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
    "SPI_SD": ("Check microSD, kernel, current U-Boot and board identity. Leave NVMe unmounted.",
               "Проверьте microSD, ядро, текущий U-Boot и плату. NVMe должна быть размонтирована."),
    "SPI_USB": ("Connect one dedicated ext4 USB drive labelled OPIARCH_LEDGER.",
                "Подключите один отдельный USB-накопитель ext4 с меткой OPIARCH_LEDGER."),
    "SPI_SD_SIGNATURE": ("Public writes are closed. A verified private microSD release is required.",
                         "Публичная запись закрыта. Нужен подписанный выпуск для приёмки с microSD."),
    "SPI_STOP": ("Keep power on. Preserve the journal and use independent recovery. Do not retry.",
                 "Не отключайте питание. Сохраните журнал и используйте независимое восстановление. Не повторяйте запись."),
    "SPI_ACCEPTANCE": ("Check the signed release, local VT, RAM Recovery, USB backup and ledger.",
                       "Проверьте подписи выпуска, локальную VT, RAM Recovery, копию и журнал на USB."),
    "SPI_ALPHA_READ_ONLY": ("Alpha supports SPI inspection and backup only. Keep the compatible bootloader.",
                            "В Alpha доступны проверка и резервирование SPI. Оставьте совместимый загрузчик."),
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
    "SPI_REVIEW": ("Check the board revision, NOR geometry, access and stability of both reads.",
                   "Проверьте ревизию платы, параметры NOR, доступ к SPI и совпадение двух чтений."),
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
    if operation == "export-backup":
        from . import spi_accept
        if not isinstance(value, str) or not re.fullmatch("backup-[a-f0-9]{32}", value):
            raise Error("INVALID_ARGUMENT")
        if polkit:
            return packages.authorize(["/usr/bin/pkexec", HELPER, device, operation, value])
        return spi_accept.export(device, value)
    if operation in {"local-plan", "local-authorize", "local-execute"}:
        from . import spi_policy
        if operation == "local-plan" and (token is not None or value is not None):
            raise Error("INVALID_ARGUMENT")
        if polkit:
            if operation != "local-plan" or action not in ("update", "restore"):
                raise Error("INVALID_ARGUMENT")
            return packages.authorize(["/usr/bin/pkexec", HELPER, device, "local-plan", action])
        if operation != "local-plan":
            from . import spi_accept
            return spi_accept.authorize(operation, device, action, token, value)
        return spi_policy.request(operation, device, action)
    if operation in {"engineering-plan", "engineering-authorize", "engineering-execute"} and not polkit:
        from . import spi_local
        return spi_local.request(operation.replace("engineering-", "local-"), device, action, value, token)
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
        # Missing OTP never prevents a read-only backup. Only bind a receipt
        # after rechecking the board, the saved image and the current NOR.
        from . import spi_policy, spi_owner
        bound = False
        try:
            spi = spi_owner.backend()
            with spi.spi_lock():
                target = spi.spi_target(device)
                spi.qualified_target(target)
                board = spi_policy.hardware(spi)
                info, original = spi.backup_snapshot(path, target, private=True)
                if info["sha256"] == record["sha256"] and original == spi.current_bytes(target):
                    snapshots.save(folder / ("verified-" + info["sha256"] + ".json"),
                                   {"board": board, "sha256": info["sha256"]})
                    bound = True
        except spi_policy.FAILURES:
            pass
        return {"backup": str(path), "sha256": record["sha256"], "bytes": record["bytes"],
                "verified": True, "board_bound": bound}


def main():
    try:
        if os.geteuid() != 0:
            raise Error("NOT_AUTHORIZED")
        if len(sys.argv) == 4 and sys.argv[2] == "local-plan":
            result = request("local-plan", sys.argv[1], action=sys.argv[3])
        elif len(sys.argv) == 4 and sys.argv[2] == "export-backup":
            result = request("export-backup", sys.argv[1], value=sys.argv[3])
        elif len(sys.argv) == 3:
            result = request("transaction-plan", sys.argv[1], action=sys.argv[2])
        elif len(sys.argv) == 2:
            result = request("backup", sys.argv[1])
        else:
            raise Error("INVALID_ARGUMENT")
        print("OPIARCH_RESULT " + json.dumps(result))
    except Error as exc:
        sys.exit("OPIARCH_ERROR " + (exc.reason or exc.code))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        sys.exit("OPIARCH_ERROR SPI_REVIEW")
