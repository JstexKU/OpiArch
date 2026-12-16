# SPDX-License-Identifier: GPL-3.0-only
"""Signed microSD installation with separate owner and distribution scopes."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import time

from . import live_install, snapshots as s, spi_accept as a, spi_manager, spi_policy as p

SCOPE = "opiarch-sd-owner-v1"
VERSIONS = {"update": "2026.01_armbian-2026.01-S127a-Pf040-H1795-Vba38-B56a7-R448a",
            "restore": "2026.01-g127a42c7257a"}
HELPER = "/usr/lib/opiarch/manage-spi-sd"


def require(condition, reason="SPI_SD"):
    if not condition:
        raise spi_manager.reason(reason)


@contextmanager
def storage(spi):
    root = spi.SPI_LEDGER_MOUNT
    root.mkdir(mode=0o700, exist_ok=True)
    spi.trusted_path(root, directory=True)
    mounted = False
    if not os.path.ismount(root):
        listing = subprocess.run(
            ["/usr/bin/blkid", "-c", "/dev/null", "-t", "LABEL=OPIARCH_LEDGER", "-o", "device"],
            text=True, timeout=15, capture_output=True)
        devices = listing.stdout.splitlines()
        require(listing.returncode == 0 and len(devices) == 1, "SPI_USB")
        dev = devices[0]
        require(set(subprocess.check_output(["/usr/bin/lsblk", "-snro", "TRAN", dev],
                                        text=True, timeout=10).split()) == {"usb"}, "SPI_USB")
        require(not subprocess.check_output(["/usr/bin/lsblk", "-nro", "MOUNTPOINTS", dev],
                                            text=True, timeout=10).strip(), "SPI_USB")
        subprocess.run(["/usr/bin/mount", "-i", "-t", "ext4", "-o", "rw,nodev,nosuid,noexec", dev, str(root)],
                       check=True, timeout=30)
        mounted = True
    try:
        _, spi.SPI_LEDGER_UUID = a.media(root, "rw")
        spi.trusted_path(root, directory=True)
        require(subprocess.check_output(["/usr/bin/findmnt", "-rn", "-M", str(root), "-o", "LABEL,FSTYPE"],
                                        text=True, timeout=10).split() == ["OPIARCH_LEDGER", "ext4"], "SPI_USB")
        (root / "receipts").mkdir(mode=0o700, exist_ok=True)
        with spi.approval_ledger():
            yield root
    finally:
        if mounted:
            subprocess.run(["/usr/bin/umount", str(root)], check=True, timeout=30)


def verify(spi, action, initialize=False):
    """Repeat the hardware, release, storage and isolation checks under the NOR lock."""
    spi.local_console()
    require(not os.path.lexists(a.STOP), "SPI_STOP")
    spi.recovery_runtime()
    target = spi.spi_target("mtd0")
    spi.qualified_target(target)
    state = spi.inventory()
    require(p.COMPATIBLE in state["compatible"] and state["v2_1_detected"] and
            "rockchip,rk3566" in state["compatible"])
    board = p.hardware(spi)
    root = spi.SPI_LEDGER_MOUNT
    ledger = a.media(root, "rw")
    require(ledger[1] == spi.SPI_LEDGER_UUID, "SPI_USB")
    with spi.approval_ledger():
        pass
    try:
        public = spi.INSTALLED / p.POLICY
        if os.path.lexists(public):
            policy, payload, sources = public_release(spi, target)
            require(action == "update", "SPI_ALPHA_READ_ONLY")
        else:
            policy, payload, sources = a.release(spi, target, root / "spi-sd-release", scope=SCOPE)
    except p.FAILURES as exc:
        raise spi_manager.reason("SPI_SD_SIGNATURE") from exc
    parent = spi.SPI_SNAPSHOT_PARENT
    parent.mkdir(mode=0o700, exist_ok=True)
    spi.runtime_storage(parent)
    spi.runtime_isolation()
    before = spi.current_bytes(target)
    require(before == spi.current_bytes(target))
    local, external = parent / "sd-original", root / "sd-original"
    receipt = s.STATE / "spi-sd-original.json"
    if initialize and action == "update":
        require(spi.sha(before) in sources and p.installed(spi, before) == "Armbian U-Boot 2026.01")
        for path in (local, external):
            if not os.path.lexists(path):
                spi.backup("mtd0", path)
            require(spi.backup_snapshot(path, target, private=True)[1] == before, "SPI_BACKUP")
        if not os.path.lexists(receipt):
            s.save(receipt, {"board": board, "sha256": spi.sha(before), "usb": ledger[1]})
    original = spi.backup_snapshot(external, target, private=True)[1]
    require(external.stat().st_dev == root.stat().st_dev and local.stat().st_dev == parent.stat().st_dev
            and local.stat().st_dev != external.stat().st_dev, "SPI_BACKUP")
    require(spi.backup_snapshot(local, target, private=True)[1] == original and
            s.json_read(receipt) == {"board": board, "sha256": spi.sha(original), "usb": ledger[1]}, "SPI_BACKUP")
    step = p.transition(spi, action, original, before, payload, sources)
    desired = original if action == "restore" else payload + original[len(payload):]
    changed = sum(before[i:i+4096] != desired[i:i+4096] for i in range(0, step["extent"], 4096))
    require(changed > 0)
    return p.binding(spi, board, target, step, policy) | {
        "ledger": ledger, "changed": changed, "runtime": VERSIONS[action]}


def session(action, ru):
    require(os.geteuid() == 0 and action in VERSIONS)
    require(all((s.STATE / n).is_file() for n in ("setup-complete", "admin-ready")))
    spi = live_install.load_backend("sd_acceptance", "opiarch-boot.py")
    spi.local_console()
    require(not os.path.lexists(a.STOP), "SPI_STOP")
    spi.SPI_QUALIFIER = Path("/usr/lib/opiarch/installer/opiarch-spi-readonly-qualification.sh")
    spi.SD_ACCEPTANCE_VERSION = VERSIONS[action]
    spi.recovery_runtime()
    with s.lock(), s.pacman_idle(), storage(spi):
        with spi.spi_lock():
            fresh = verify(spi, action, initialize=True)
        step = fresh["transition"]
        print("Установка OpiArch" if ru and action == "update" else "Восстановление Armbian" if ru
              else "Install OpiArch" if action == "update" else "Restore Armbian")
        print("U-Boot", fresh["runtime"], "→", "OpiArch 2026.01" if action == "update" else "Armbian 2026.01")
        print("microSD + USB SHA256", step["backup"])
        print("mtd0", step["before"], "→", step["after"])
        print("[0, 0x1b2000)", fresh["changed"], "× 4096")
        nonce = secrets.token_hex(4)
        deadline = time.clock_gettime(time.CLOCK_BOOTTIME) + 300
        print("Сбой питания может лишить плату загрузки. Не отключайте питание или USB." if ru else
              "Power loss may prevent boot. Keep power and USB connected.")
        print(("Для записи введите код за 5 минут. Enter отменяет." if ru else
               "Enter the code within five minutes to write. Empty input cancels."), nonce, flush=True)
        if not secrets.compare_digest(input().strip().encode(), nonce.encode()):
            return False
        with spi.spi_lock():
            require(time.clock_gettime(time.CLOCK_BOOTTIME) < deadline and verify(spi, action) == fresh)
        result = a.execute(spi, fresh, deadline, sd_check=lambda: verify(spi, action))
        print("Проверено чтением" if ru else "Readback verified", result["sha256"])
    return True


def prepare_console(state, ru):
    ctl = ["/usr/bin/systemctl"]
    unit = "display-manager.service"
    active = subprocess.run(ctl + ["is-active", "--quiet", unit]).returncode
    if active == 0:
        print("Все графические сеансы будут закрыты. Несохранённые данные потеряются." if ru else
              "All graphical sessions will close. Unsaved work will be lost.")
        if input("Выйти из сеанса? [y/N] " if ru else "Log out? [y/N] ").strip().lower() not in ("y", "д"):
            return False
        vt = os.ttyname(0).removeprefix("/dev/tty")
        require(vt.isdecimal())
        (state / "restart").touch(exist_ok=False)
        subprocess.run(ctl + ["stop", unit], check=True)
        subprocess.run(["/usr/bin/chvt", vt], check=True)
        # Allow logind to drain the user manager and its FUSE portals.
        time.sleep(12)
    else:
        require(active in (3, 4))
    print("Проверка изоляции и резервных копий…" if ru else "Checking isolation and backups…", flush=True)
    return True


def failure(exc, ru):
    msg = str(exc)
    if not ru:
        return msg
    if msg == "NVMe must remain unmounted":
        return "Раздел NVMe смонтирован. Завершите работу с ним и размонтируйте."
    if not msg.startswith("B."):
        return msg
    stage = msg.split()[0]
    reason = {"B.access": "Не удалось дважды проверить процессы и их дескрипторы",
              "B.namespaces": "Меняется состав процессов или пространств имён",
              "B.mounts": "Проверьте монтирования NVMe и FUSE",
              "B.btrfs": "Не подтверждена изоляция устройств Btrfs",
              "B.fd": "Открыт дескриптор устройства или проверка неполна",
              "B.mtd": "Не подтверждён свободный доступ к SPI"}.get(stage, "Изоляция не подтверждена")
    return reason + "\n" + msg


def public_release(spi, target):
    policy, payload, sources = a.release(spi, target, spi.INSTALLED, scope="opiarch-sd-release-v1")
    require(sources == ["1fd307bd9da9c76f02be542a42178392a898a6ff114ff50667cdbe25f939c887"])
    return policy, payload, sources


def install_step(target):
    # The combined path never erases a partitioned disk, including on retry.
    if target.get("partitions") or target.get("partition_table"):
        return "occupied"
    if target["medium"] == "emmc":
        return "emmc"
    spi = live_install.load_backend("install_spi", "opiarch-boot.py")
    try:
        nor = spi.spi_target("mtd0")
        spi.qualified_target(nor)
        state = spi.inventory()
        require(state["v2_1_detected"] and p.COMPATIBLE in state["compatible"])
        p.hardware(spi)
        current = spi.current_bytes(nor)
        require(current == spi.current_bytes(nor))
        if spi.sha(current) == "195f768f2393bb16b2fcdbffd3d6c9da27c700ed6426baf7534beca59ab22432":
            return "installed" if state["bootloader_version"] == VERSIONS["restore"] else "restart"
        _, _, sources = public_release(spi, nor)
        if spi.sha(current) in sources and state["bootloader_version"] == VERSIONS["update"]:
            return "update"
    except p.FAILURES:
        pass
    return "unsupported"
