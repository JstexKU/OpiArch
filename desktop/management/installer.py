# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed planning and preparation of private, offline storage images."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys

from . import backup, snapshots
from .core import Error, digest, localized, require_token

STORE = Path("/var/lib/opiarch/install")
ENGINE = "/usr/lib/opiarch/installer/migrate-offline-image.sh"
HELPER = "/usr/lib/opiarch/manage-install"
GIB = 1024**3
MIB = 1024**2
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}\.img")
PHASES = {"source_capture", "source_verification", "target_verification", "validation", "partitioning", "filesystems", "copying", "boot_configuration", "verification"}
DETAILS = {
    "BOOT_MOUNT": ("Temporary mount failed. Check the filesystem and mount options.",
                   "Не удалось временно смонтировать раздел. Проверьте файловую систему и параметры монтирования."),
    "BOOT_UNMOUNT": ("Could not unmount the temporary volume.", "Не удалось отключить временно смонтированный раздел."),
    "BOOT_BUSY": ("The partition is in use. Unmount it first.", "Раздел занят. Сначала отключите его."),
    "BOOT_UUID": ("A filesystem or partition UUID is missing, duplicated or mismatched.",
                  "UUID файловой системы или раздела отсутствует, повторяется или не совпадает."),
    "BOOT_FILE": ("A required file is missing, empty or unsafe.", "Обязательный файл отсутствует, пуст или небезопасен."),
    "BOOT_CONFIG": ("Incompatible boot configuration or subvolume.", "Несовместимая загрузочная конфигурация или подтом."),
    "BOOT_KERNEL": ("Kernel, modules or initramfs verification failed.", "Не прошла проверка ядра, модулей или initramfs."),
    "BOOT_STALE": ("The boot plan expired or changed. Review a new plan.",
                   "План загрузки устарел или изменился. Проверьте новый план."),
    "INSTALL_BOOT": ("Verify the SD selector, UUIDs, mounts, kernel and initramfs before switching.",
                     "Проверьте меню microSD, UUID, монтирования, ядро и initramfs перед переключением."),
    "INSTALL_LIVE_SOURCE": ("The current system is not a supported OpiArch microSD source.",
                            "Текущая система не подходит в качестве исходной microSD OpiArch."),
    "INSTALL_LIVE_SETUP": ("Complete first-boot setup before planning migration.",
                          "Перед планированием переноса завершите первоначальную настройку."),
    "INSTALL_LIVE_TARGET": ("The selected device is unavailable or ineligible for migration. Scan again.",
                           "Выбранный накопитель недоступен или не подходит для переноса. Повторите поиск."),
    "INSTALL_LIVE_INSPECTION": ("Could not inspect storage. Check that the storage tools and device metadata are available.",
                               "Не удалось проверить накопители. Проверьте доступность системных утилит и метаданных устройств."),
    "INSTALL_LIVE_FAILED": ("Migration stopped. Review the saved operation state before reusing the target.",
                            "Перенос прерван. Проверьте сохранённое состояние операции перед использованием цели."),
    "INSTALL_INPUT": ("Use a root-owned, read-only verified .img in the private installer directory.",
                      "Используйте проверенный root-образ .img без прав на запись в закрытом каталоге установщика."),
    "INSTALL_OUTPUT": ("Choose a new output name in the private installer directory.",
                       "Выберите новое имя результата в закрытом каталоге установщика."),
    "INSTALL_SPACE": ("Allow at least 512 MiB of growth and enough backing storage for the result.",
                      "Оставьте не менее 512 МиБ запаса и достаточно места для результирующего образа."),
    "INSTALL_FAILED": ("Image preparation stopped. Review the private installation journal before retrying.",
                       "Подготовка образа остановлена. Перед повтором проверьте закрытый журнал установки."),
    "INSTALL_TOOLS": ("Required storage tools are missing. See the installation guide.",
                      "Отсутствуют утилиты работы с накопителями. См. инструкцию установки."),
}


def reason(key, code="PRECONDITION_FAILED"):
    return Error(code, key, localized(*DETAILS[key]))


def fail(key, code="PRECONDITION_FAILED"):
    raise reason(key, code)


def image_name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise Error("INVALID_ARGUMENT")
    return value


def store():
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    try:
        # Privileged code never follows directories provided by the caller.
        if STORE.resolve() != STORE:
            fail("INSTALL_INPUT")
        snapshots.trusted(STORE, directory=True, mode_mask=0o077)
    except OSError:
        fail("INSTALL_INPUT")
    return STORE


def current(source, output, medium, scenario, size, boot_mib, sha256):
    directory = store()
    source, output = image_name(source), image_name(output)
    if medium not in {"nvme", "emmc"} or scenario not in {"configured", "clean"}:
        raise Error("INVALID_ARGUMENT")
    if type(size) is not int or type(boot_mib) is not int or not (3 <= size <= 999 and 512 <= boot_mib <= 4096):
        raise Error("INVALID_ARGUMENT")
    require_token(sha256)
    if any(shutil.which(executable) is None for executable in ("lsinitcpio", "sgdisk", "mkfs.vfat",
                                                               "mkfs.btrfs", "rsync", "losetup", "unshare")):
        fail("INSTALL_TOOLS")
    if source == output or os.path.lexists(directory / output):
        fail("INSTALL_OUTPUT")
    try:
        info = (directory / source).lstat()
    except OSError:
        fail("INSTALL_INPUT")
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o277 or info.st_nlink != 1:
        fail("INSTALL_INPUT")
    if (info.st_size < 2 * GIB or size * GIB < info.st_size + 512 * MIB
            or size * 1024 <= boot_mib + 16 + 1024
            or shutil.disk_usage(directory).free < size * GIB + 128 * MIB):
        fail("INSTALL_SPACE")
    return {"source": source, "output": output, "medium": medium, "scenario": scenario, "size_gib": size,
            "boot_mib": boot_mib, "source_sha256": sha256, "source_bytes": info.st_size,
            "root_start_sector": 32768 + boot_mib * 2048,
            "source_identity": [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns],
            "filesystem": "btrfs", "destination": "new-regular-image",
            "boot_path": "spi-uboot" if medium == "nvme" else "emmc-user-area",
            "physical_write_available": False, "preserve_identity": scenario == "configured",
            "transfer_recovery_history": False}


def plan(source, output, medium, scenario, size, boot_mib, sha256):
    reviewed = current(source, output, medium, scenario, size, boot_mib, sha256)
    return reviewed | {"plan_token": digest(reviewed)}


def run(source, output, medium, scenario, size, boot_mib, sha256, token):
    require_token(token)
    directory = store()
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock, snapshots.lock():
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error("BUSY") from None
        reviewed = current(source, output, medium, scenario, size, boot_mib, sha256)
        if digest(reviewed) != token:
            raise Error("STALE_PLAN")
        backup.before_change("storage", already_locked=True)
        journal = directory / "last-install.json"
        report = {"plan": reviewed, "started_at": snapshots.now(), "state": "confirmed"}
        snapshots.save(journal, report)
        # New files and all formatting are confined to the engine's owned loop.
        argv = ["/usr/bin/unshare", "--mount", "--propagation", "private", "/usr/bin/bash", ENGINE,
                medium, str(directory / source), str(directory / output), str(size), "--confirm-new-image",
                "--reuse-initramfs", scenario, str(boot_mib), sha256]
        code = 1
        interrupted = False
        with open(directory / "last-install.log", "a", opener=secure_log) as log:
            log.write("\n" + report["started_at"] + "\n")
            log.flush()
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  errors="replace", start_new_session=True,
                                  env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}) as proc:
                try:
                    for line in proc.stdout:
                        log.write(line)
                        phase = line.strip().removeprefix("OPIARCH_PROGRESS ")
                        if phase in PHASES and line.startswith("OPIARCH_PROGRESS "):
                            report["state"] = phase
                            snapshots.save(journal, report)
                            print("OPIARCH_PROGRESS " + phase, file=sys.stderr, flush=True)
                    code = proc.wait()
                except KeyboardInterrupt:
                    interrupted = True
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait()
        report |= {"state": "completed" if code == 0 else "interrupted" if interrupted else "failed",
                   "finished_at": snapshots.now()}
        if code == 0:
            try:
                report["output_sha256"] = snapshots.file_digest(directory / output)
            except (OSError, Error):
                report["state"] = "verification-failed"
                code = 1
        snapshots.save(journal, report)
        if code:
            fail("INSTALL_FAILED", "OPERATION_FAILED")
        return report


def secure_log(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW, 0o600)


def request(operation, source=None, output=None, medium=None, scenario=None, size=None, boot_mib=None,
            sha256=None, token=None, polkit=False):
    if operation == "install-report":
        if any(value is not None for value in (source, output, medium, scenario, size, boot_mib, sha256, token)):
            raise Error("INVALID_ARGUMENT")
        if not polkit:
            return snapshots.json_read(store() / "last-install.json")
        args = []
    else:
        image_name(source)
        image_name(output)
        if (operation == "install-apply") != bool(token):
            raise Error("INVALID_ARGUMENT")
        require_token(sha256)
        if token:
            require_token(token)
        if medium not in {"nvme", "emmc"} or scenario not in {"configured", "clean"}:
            raise Error("INVALID_ARGUMENT")
        if type(size) is not int or type(boot_mib) is not int:
            raise Error("INVALID_ARGUMENT")
        args = [source, output, medium, scenario, str(size), str(boot_mib), sha256]
        if token:
            args.append(token)
        if not polkit:
            values = [source, output, medium, scenario, size, boot_mib, sha256]
            return run(*values, token) if token else plan(*values)
    from .packages import authorize
    return authorize(["/usr/bin/pkexec", HELPER, operation, *args])
