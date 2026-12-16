#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Board inventory and fail-closed, explicitly authorized SPI transactions."""
import argparse
import contextlib
import fcntl
import hmac
import tempfile
import hashlib
import json
import os
import re
import stat
from pathlib import Path
import subprocess
import sys
import struct
import time

BOARD = "Orange Pi 3B v2.1"
UBOOT = "127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3"
RKBIN = "98f106532c684c1741c10d027566bfd3662a4698"
IMAGES = {"sd-emmc": "u-boot-rockchip.bin", "spi": "u-boot-rockchip-spi.bin"}
INSTALLED = Path("/usr/share/opiarch/uboot")
CHUNK = 1024 * 1024
# No physically approved layout or release signing key yet. No CLI override.
APPROVED_SPI_LAYOUTS = ()
# Exact engineering candidate, not an authenticated public release.
SPI_SHA256 = "4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12"
SPI_BYTES = 0x1B1600
SPI_UPDATE_EXTENT = 0x1B2000
SPI_CONFIG_SHA256 = "6d553ec40f121f94cbee616d2681ca2478ce6fddaa5397e4e8fcb0210f00dc90"
SPI_MAP_SHA256 = "814ff60f316f756f8ad73b75e8b156005fe34f47058fee0c2349aafb007d971c"
# Separate reviewed physical safety gate: enrollment alone cannot enable mutation.
SPI_PHYSICAL_WRITE_QUALIFIED = False
# Separate, reviewed, per-board first-write ceremony. Never enable in a public
# package, via CLI, or merely because engineering read-only checks passed.
SPI_FIRST_WRITE_ENABLED = False
SPI_FIRST_WRITE_CASES = ()  # (qualified_board_id, original_sha256, candidate_sha256)
SPI_FIRST_WRITE_SIGNERS = ()
# Pin the exact freshly reviewed public keyring, including revocations.
SPI_KEYRING_SHA256 = None
SPI_KEYRING_REVIEWED_AT = None
SPI_KEYRING_VALID_UNTIL = None
SPI_APPROVAL_MAX_AGE = 900
SPI_CLOCK_SKEW = 15
SPI_SNAPSHOT_PARENT = Path("/var/lib/opiarch/backups")
RECOVERY_VERSION = "2026.01-opiarch-ram-recovery-1c4495317d5c+"
# Physical recovery access passed; release/owner authorization has NOT been enrolled.
# No command-line key, fingerprint or bypass. Enroll only in a reviewed commit.
TRUSTED_SPI_SIGNERS = ()
# No board identity source has been qualified on hardware.
QUALIFIED_SPI_BOARD_IDS = ()
SPI_USED_APPROVALS = Path("/var/lib/opiarch/spi-used-approvals")
SPI_LEDGER_MOUNT = Path("/var/lib/opiarch-spi-ledger")
# A reviewed deployment must enroll the UUID of its dedicated ext4 USB volume.
SPI_LEDGER_UUID = None
SPI_KEYRING = Path("/usr/share/opiarch/keys/spi-release.gpg")
SPI_LOCK = Path("/run/lock/opiarch-spi.lock")
SPI_QUALIFIER = Path("/usr/bin/opiarch-spi-qualify")
SPI_EVIDENCE = Path("/usr/lib/opiarch/spi-evidence.py")
ISOLATION_STAGES = {"B"} | {"B." + name for name in (
    "inventory", "namespaces", "access", "mounts", "btrfs", "swap", "holders",
    "block", "controllers", "generic", "mtd", "fd", "repeat")}


def read_text(path):
    try:
        return path.read_bytes().decode("utf-8", errors="replace").strip("\x00\n ")
    except OSError:
        return None


def inventory(dt=Path("/sys/firmware/devicetree/base"), mtd=Path("/sys/class/mtd")):
    model = read_text(dt / "model")
    compatible = (read_text(dt / "compatible") or "").split("\x00")
    supported = bool(model and "orange pi 3b" in model.lower()
                     and "v2.1" in model.lower()
                     and "rockchip,rk3566" in compatible)
    devices = []
    for p in sorted(mtd.glob("mtd[0-9]*")):
        if not p.name[3:].isdigit():
            continue
        devices.append({k: read_text(p / k) for k in ("name", "type", "size", "erasesize")} | {"device": p.name})
    return {"model": model, "compatible": compatible, "v2_1_detected": supported,
            "bootloader_version": read_text(dt / "chosen/u-boot,version"),
            "mtd": devices, "writes_enabled": False,
            "reference_recovery_access_qualified": True,
            "physical_write_qualified": SPI_PHYSICAL_WRITE_QUALIFIED,
            "write_policy_configured": bool(SPI_PHYSICAL_WRITE_QUALIFIED and TRUSTED_SPI_SIGNERS
                                            and QUALIFIED_SPI_BOARD_IDS and SPI_LEDGER_UUID and APPROVED_SPI_LAYOUTS
                                            and SPI_KEYRING_SHA256 and SPI_KEYRING_REVIEWED_AT and SPI_KEYRING_VALID_UNTIL),
            "first_write_qualification_enabled": SPI_FIRST_WRITE_ENABLED,
            "first_write_policy_configured": bool(SPI_FIRST_WRITE_ENABLED and SPI_FIRST_WRITE_CASES
                                                   and SPI_FIRST_WRITE_SIGNERS and QUALIFIED_SPI_BOARD_IDS
                                                   and SPI_LEDGER_UUID and APPROVED_SPI_LAYOUTS
                                                   and SPI_KEYRING_SHA256 and SPI_KEYRING_REVIEWED_AT
                                                   and SPI_KEYRING_VALID_UNTIL)}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_regular_snapshot(path, limit):
    """Read one bounded regular file without following a final symlink."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise ValueError(f"invalid or oversized input: {path.name}")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if (len(data) != before.st_size or before.st_size != after.st_size
                or before.st_ctime_ns != after.st_ctime_ns or before.st_mtime_ns != after.st_mtime_ns):
            raise ValueError(f"input changed during read: {path.name}")
        return data


def manifest(directory, *, spi_payload=None):
    images = {}
    for medium, name in IMAGES.items():
        if medium == "spi" and spi_payload is not None:
            images[medium] = {"file": name, "bytes": len(spi_payload), "sha256": sha(spi_payload)}
            continue
        p = directory / name
        size = p.stat().st_size
        if not size or not p.is_file() or p.is_symlink():
            raise ValueError(f"invalid image: {name}")
        images[medium] = {"file": name, "bytes": size, "sha256": digest(p)}
    if images["spi"]["sha256"] == images["sd-emmc"]["sha256"]:
        raise ValueError("SPI and SD/eMMC images unexpectedly identical")
    return {"board": BOARD, "uboot_commit": UBOOT, "rkbin_commit": RKBIN,
            "images": images, "physical_acceptance": False}


def check(directory, medium, *, spi_payload=None):
    expected = unique_json(read_regular_snapshot(directory / "manifest.json", 65536))
    actual = manifest(directory, spi_payload=spi_payload)
    if expected != actual:
        raise ValueError("candidate manifest mismatch")
    return {"medium": medium, **actual["images"][medium],
            "integrity": "pass (local manifest; not an authenticated release)",
            "physical_acceptance": False, "writes_enabled": False}



def spi_target(device, dt=Path("/sys/firmware/devicetree/base"),
               mtd=Path("/sys/class/mtd")):
    """Identify an explicit MTD NOR target; never infer a device or write range."""
    if not re.fullmatch(r"mtd[0-9]+", device):
        raise ValueError("explicit mtdN device name required")
    if not inventory(dt, mtd)["v2_1_detected"]:
        raise ValueError("Orange Pi 3B v2.1 not identified")
    p = mtd / device
    name = read_text(p / "name")
    kind = read_text(p / "type")
    dev = read_text(p / "dev")
    if kind != "nor" or not name or not dev or not re.fullmatch(r"\d+:\d+", dev):
        raise ValueError("unknown or non-NOR MTD target")
    try:
        size = int(read_text(p / "size") or "")
        erase = int(read_text(p / "erasesize") or "")
    except ValueError as exc:
        raise ValueError("missing MTD geometry") from exc
    if not (0 < erase <= size <= 128 * 1024 * 1024 and size % erase == 0):
        raise ValueError("unsupported MTD geometry")
    return {"board": BOARD, "device": device, "name": name, "type": kind,
            "size": size, "erasesize": erase, "dev": dev,
            "offset": read_text(p / "offset"),
            "sysfs": str(p.resolve())}


def open_spi_read(target):
    """Use only the explicit character device, never a block disk or symlink."""
    fd = os.open("/dev/" + target["device"],
                 os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        s = os.fstat(fd)
        if not stat.S_ISCHR(s.st_mode):
            raise ValueError("target is not a character device")
        if f"{os.major(s.st_rdev)}:{os.minor(s.st_rdev)}" != target["dev"]:
            raise ValueError("device identity changed")
        return os.fdopen(fd, "rb", buffering=0)
    except BaseException:
        os.close(fd)
        raise


def read_exact(reader, size, writer=None):
    """Hash exactly the device extent, rejecting truncated reads."""
    h = hashlib.sha256()
    remaining = size
    while remaining:
        block = reader.read(min(CHUNK, remaining))
        if not block:
            raise ValueError("short read from SPI")
        if writer is not None:
            writer.write(block)
        h.update(block)
        remaining -= len(block)
    return h.hexdigest()


def backup(device, output):
    target = spi_target(device)
    # New private directory only; never overwrite a previous backup.
    output.mkdir(mode=0o700, exist_ok=False)
    image = output / "spi-backup.bin"
    with open_spi_read(target) as src, image.open("xb") as dst:
        os.fchmod(dst.fileno(), 0o600)
        expected = read_exact(src, target["size"], dst)
        dst.flush()
        os.fsync(dst.fileno())
    # Independently re-read the device and saved bytes before writing metadata.
    if spi_target(device) != target:
        raise ValueError("MTD identity changed during backup; incomplete backup retained")
    with open_spi_read(target) as src:
        actual = read_exact(src, target["size"])
    if spi_target(device) != target:
        raise ValueError("MTD identity changed during backup; incomplete backup retained")
    if actual != expected or digest(image) != expected or image.stat().st_size != target["size"]:
        raise ValueError("backup verification failed; incomplete backup retained")
    info = {"schema": 1, "target": target, "bytes": target["size"],
            "sha256": expected, "file": image.name,
            "scope": "exact MTD device extent; not necessarily whole SPI flash"}
    publish_json(output, "backup.json", info)
    sync_directory(output.parent)
    return info


def backup_snapshot(directory, target, *, private=False):
    if private:
        directory = trusted_path(directory, directory=True)
        if directory.stat().st_mode & 0o077:
            raise ValueError("backup directory is not private")
        info = unique_json(read_privileged_file(directory / "backup.json", 65536, private=True))
        data = read_privileged_file(directory / "spi-backup.bin", target["size"], private=True)
    else:
        info = unique_json(read_regular_snapshot(directory / "backup.json", 65536))
        data = read_regular_snapshot(directory / "spi-backup.bin", target["size"])
    if (not isinstance(info, dict) or type(info.get("schema")) is not int or info["schema"] != 1
            or json.dumps(info.get("target"), sort_keys=True) != json.dumps(target, sort_keys=True)
            or info.get("file") != "spi-backup.bin" or type(info.get("bytes")) is not int
            or info["bytes"] != target["size"] or len(data) != target["size"]
            or info.get("sha256") != sha(data)):
        raise ValueError("backup integrity or target identity mismatch")
    return info, data


def verify_backup(directory, target):
    info, _ = backup_snapshot(directory, target)
    return info


def update_plan(directory, medium, device=None, backup_dir=None):
    candidate = check(directory, medium)
    board = inventory()
    blockers = ["authenticated release and pinned release key unavailable",
                "candidate SPI boot and write/restore not accepted",
                "signed SPI authorization required"]
    target = None
    if not board["v2_1_detected"]:
        blockers.append("board revision not positively identified")
    if medium != "spi":
        blockers.append("SD/eMMC requires installer-specific raw layout validation")
    elif device is None:
        blockers.append("explicit SPI MTD target required")
    else:
        target = spi_target(device)
        if candidate["bytes"] > target["size"]:
            blockers.append("image exceeds target capacity")
        if not layout_approved(target):
            blockers.append("no approved SPI layout for this target")
        if backup_dir is None:
            blockers.append("verified backup required")
        else:
            info = verify_backup(backup_dir, target)
            with open_spi_read(target) as src:
                current = read_exact(src, target["size"])
            if current != info["sha256"]:
                blockers.append("backup does not match current target contents")
    return {"board": board, "candidate": candidate, "target": target,
            "blockers": blockers, "writes_enabled": False}


def simulate_update(before, payload, capacity, erase_size, *, confirmed=False,
                    authenticated=False, layout_approved=False, recovery_verified=False,
                    backend=None):
    """Exercise erase/write/readback protocol on an injected TEST backend only.

    No CLI, device path or production backend. Bytes outside the erase-rounded
    image extent are preserved. Any failure raises and requires recovery.
    """
    if not all((confirmed, authenticated, layout_approved, recovery_verified)):
        raise ValueError("update prerequisites not satisfied")
    if not (0 < erase_size <= capacity and capacity % erase_size == 0
            and len(before) == capacity and 0 < len(payload) <= capacity):
        raise ValueError("invalid update geometry")
    extent = ((len(payload) + erase_size - 1) // erase_size) * erase_size
    desired = payload + before[len(payload):extent]
    if backend.read() != before:
        raise ValueError("target changed since backup")
    backend.erase(extent)
    backend.write(desired)
    if backend.read() != payload + before[len(payload):]:
        raise ValueError("readback mismatch: stop and recover")
    return {"bytes": len(payload), "erase_extent": extent, "readback": "pass"}


def validate_spi_sidecars(config, layout):
    # Digests from the exact SHA-verified original engineering ZIP, not the local manifest.
    if sha(config) != SPI_CONFIG_SHA256 or sha(layout) != SPI_MAP_SHA256:
        raise ValueError("SPI config/map differ from pinned engineering artifact")
    lines = config.decode("utf-8").splitlines()
    if ("CONFIG_ENV_IS_NOWHERE=y" not in lines
            or "# CONFIG_ENV_IS_IN_SPI_FLASH is not set" not in lines
            or "# CONFIG_ENV_REDUNDANT is not set" not in lines
            or any(line.startswith("CONFIG_ENV_IS_IN_") and line.endswith("=y") for line in lines)):
        raise ValueError("candidate environment is not volatile")


def spi_layout_snapshot(directory):
    """Check the pinned artifact and return its report and exact checked bytes.

    This verifies candidate structure only; not the existing SPI environment
    layout, authentication, boot success or recovery.
    """
    payload = read_regular_snapshot(directory / IMAGES["spi"], SPI_BYTES)
    if len(payload) != SPI_BYTES or sha(payload) != SPI_SHA256:
        raise ValueError("SPI candidate differs from pinned engineering image")
    info = check(directory, "spi", spi_payload=payload)
    config_bytes = read_regular_snapshot(directory / "uboot.config", 1024 * 1024)
    map_bytes = read_regular_snapshot(directory / (info["file"] + ".layout.txt"), 1024 * 1024)
    validate_spi_sidecars(config_bytes, map_bytes)
    config = config_bytes.decode("utf-8").splitlines()
    for flag in ("CONFIG_TARGET_ORANGEPI_3B_RK3566", "CONFIG_ROCKCHIP_SPI_IMAGE",
                 "CONFIG_NVME_PCI", "CONFIG_PCIE_DW_ROCKCHIP"):
        if flag + "=y" not in config:
            raise ValueError("candidate config missing " + flag)
    if not any("rk3566-orangepi-3b-v2.1" in line for line in config):
        raise ValueError("v2.1 device tree absent")
    entries = []
    for line in map_bytes.decode("utf-8").splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+(.+?)\s*$", line)
        if m:
            pos, offset, size = (int(m.group(i), 16) for i in (1, 2, 3))
            entries.append({"position": pos, "offset": offset, "bytes": size, "name": m.group(4)})
    if not entries:
        raise ValueError("no binman map entries")
    if entries[0]["position"] != 0 or entries[0]["bytes"] != len(payload):
        raise ValueError("binman root does not match image")
    fits = []
    for entry in entries:
        pos, size = entry["position"], entry["bytes"]
        if not (0 <= pos <= len(payload) and 0 <= size <= len(payload)-pos):
            raise ValueError("binman entry outside image")
        if entry["name"].strip() == "fit" and size >= 40:
            magic, total = struct.unpack_from(">II", payload, pos)
            if magic == 0xd00dfeed and 40 <= total <= size:
                fits.append({"position": pos, "bytes": size, "fdt_bytes": total})
    if fits != [{"position": 0x60000, "bytes": SPI_BYTES - 0x60000, "fdt_bytes": 0x1200}]:
        raise ValueError("unexpected pinned FIT geometry")
    if not any(e["name"] == "mkimage" and e["position"] == 0x8000 and e["bytes"] == 0x31000 for e in entries):
        raise ValueError("unexpected pinned DDR/SPL geometry")
    report = {"candidate": info, "binman_entries": entries, "fit": fits,
              "image_start": 0, "structure": "pass", "physical_acceptance": False,
              "writes_enabled": False}
    return report, payload


def spi_layout(directory):
    report, _ = spi_layout_snapshot(directory)
    return report


def plan_bytes(before, payload, erase_size, *, restore=False):
    """Calculate exact intended bytes and erase range, preserving outside data."""
    capacity = len(before)
    if not (0 < erase_size <= capacity and capacity % erase_size == 0
            and 0 < len(payload) <= capacity):
        raise ValueError("invalid geometry")
    if restore and len(payload) != capacity:
        raise ValueError("restore requires entire verified MTD extent")
    extent = ((len(payload) + erase_size - 1) // erase_size) * erase_size
    desired = payload + before[len(payload):]
    return {"capacity": capacity, "payload_bytes": len(payload),
            "erase_start": 0, "erase_extent": extent,
            "preserved_bytes": capacity - len(payload),
            "before_sha256": hashlib.sha256(before).hexdigest(),
            "desired_sha256": hashlib.sha256(desired).hexdigest(),
            "writes_enabled": False}, desired


def current_bytes(target):
    with open_spi_read(target) as src:
        blocks = []
        remaining = target["size"]
        while remaining:
            block = src.read(min(CHUNK, remaining))
            if not block:
                raise ValueError("short read from SPI")
            blocks.append(block)
            remaining -= len(block)
        data = b"".join(blocks)
    if len(data) != target["size"] or spi_target(target["device"]) != target:
        raise ValueError("short read or changed MTD identity")
    return data


def spi_audit(directory, device, backup_dir=None):
    layout, payload = spi_layout_snapshot(directory)
    target = spi_target(device)
    before = current_bytes(target)
    if current_bytes(target) != before:
        raise ValueError("SPI changed between reads")
    plan, _ = plan_bytes(before, payload, target["erasesize"])
    if backup_dir is not None:
        info = verify_backup(backup_dir, target)
        if info["sha256"] != plan["before_sha256"]:
            raise ValueError("backup does not match current SPI")
    return {"target": target, "layout": layout, "current_prefix_sha256": hashlib.sha256(before[:len(payload)]).hexdigest(),
            "prefix_matches": before[:len(payload)] == payload, "plan": plan,
            "backup_matches_current": True if backup_dir is not None else None,
            "blockers": ["existing SPI environment/layout not approved",
                         "authenticated release unavailable", "qualified RAM Recovery must be running for writes"],
            "writes_enabled": False}


def restore_plan(device, directory):
    target = spi_target(device)
    info, payload = backup_snapshot(directory, target)
    before = current_bytes(target)
    if current_bytes(target) != before:
        raise ValueError("SPI changed between reads")
    plan, _ = plan_bytes(before, payload, target["erasesize"], restore=True)
    return {"target": target, "backup": info, "plan": plan,
            "writes_enabled": False, "blocker": "signed restore authorization and qualified RAM Recovery required"}


def simulate_restore(before, payload, erase_size, *, confirmed=False,
                     authenticated=False, layout_approved=False, recovery_verified=False,
                     backend=None):
    """Full-extent restore on an injected test backend only."""
    plan_bytes(before, payload, erase_size, restore=True)
    return simulate_update(before, payload, len(before), erase_size,
                           confirmed=confirmed, authenticated=authenticated,
                           layout_approved=layout_approved, recovery_verified=recovery_verified,
                           backend=backend)



def sha(data):
    return hashlib.sha256(data).hexdigest()


def trusted_path(path, directory=False):
    """Privileged inputs must live in root-controlled, non-symlink paths."""
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        st = component.lstat()
        is_directory = component != path or directory
        if (st.st_uid != 0 or st.st_mode & 0o022 or
                not (stat.S_ISDIR(st.st_mode) if is_directory else stat.S_ISREG(st.st_mode))):
            raise ValueError("unsafe privileged path: " + str(component))
    return path


def layout_approved(target):
    return (target["name"], target["size"], target["erasesize"], target["offset"]) in APPROVED_SPI_LAYOUTS


def qualified_target(target):
    # This is the single whole NOR extent observed in the physical qualification.
    if (target["board"], target["device"], target["name"], target["type"],
        target["size"], target["erasesize"], target["offset"], target["sysfs"]) != (
        BOARD, "mtd0", "spi4.0", "nor", 16 * 1024 * 1024, 4096, None,
        "/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0"):
        raise ValueError("target is not the qualified whole SPI NOR")
    if len(inventory()["mtd"]) != 1:
        raise ValueError("ambiguous MTD topology")


SD_ACCEPTANCE_VERSION = None


def recovery_runtime():
    board = inventory()
    if SD_ACCEPTANCE_VERSION is not None:
        if (not board["v2_1_detected"] or board["bootloader_version"] != SD_ACCEPTANCE_VERSION
                or os.uname().release != "7.3.8-opiarch-pciefix"):
            raise ValueError("unapproved microSD boot environment")
    elif not board["v2_1_detected"] or board["bootloader_version"] != RECOVERY_VERSION:
        raise ValueError("boot the physically qualified RAM Recovery first")
    for mount, expected in (("/", "/dev/mmcblk1p2[/@]"), ("/boot", "/dev/mmcblk1p1")):
        actual = subprocess.check_output(
            ["/usr/bin/findmnt", "-rn", "-o", "SOURCE", "--mountpoint", mount], text=True).strip()
        if actual != expected:
            raise ValueError("recovery root/boot is not the qualified SD")
    tree = json.loads(subprocess.check_output(
        ["/usr/bin/lsblk", "--json", "--output", "NAME,MOUNTPOINTS"], text=True))
    def mounted(node):
        return any(node.get("mountpoints") or []) or any(mounted(c) for c in node.get("children", []))
    if any(mounted(n) for n in tree["blockdevices"] if n["name"].startswith("nvme")):
        raise ValueError("NVMe must remain unmounted")


def runtime_isolation():
    """Require the complete installed B probe before a writable MTD open."""
    try:
        qualifier = trusted_path(SPI_QUALIFIER)
        result = subprocess.run(
            ["/usr/bin/bash", "-p", str(qualifier), "--isolation-only"],
            capture_output=True, text=True, timeout=240,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        seen = set()
        failures = []
        for line in result.stdout.splitlines():
            fields = line.split(" | ", 2)
            if (len(fields) != 3 or fields[0] not in ISOLATION_STAGES
                    or fields[0] in seen or fields[1] not in ("PASS", "STOP", "NOT PROVEN") or not fields[2]):
                raise ValueError("SPI runtime isolation evidence incomplete or unsafe")
            seen.add(fields[0])
            if fields[1] != "PASS":
                failures.append(fields)
        if failures:
            stage, status, detail = min(failures, key=lambda row: (
                row[1] != "STOP", row[0] in ("B", "B.repeat"), row[0] == "B.namespaces"))
            raise ValueError(f"{stage} {status} — {detail}")
        if result.returncode or seen != ISOLATION_STAGES:
            raise ValueError("SPI runtime isolation evidence incomplete or unsafe")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("SPI runtime isolation probe unavailable") from exc


def unique_json(data):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate JSON field")
            obj[key] = value
        return obj

    return json.loads(data, object_pairs_hook=pairs)


def read_privileged_file(path, limit, *, private=False):
    """Walk from root with anchored directory FDs; no symlink or writable ancestor."""
    parts = Path(os.path.abspath(path)).parts
    if len(parts) < 2:
        raise ValueError("expected privileged file")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        for component in (*parts[1:-1], None):
            st = os.fstat(fd)
            if st.st_uid != 0 or st.st_mode & 0o022 or not stat.S_ISDIR(st.st_mode):
                raise ValueError("unsafe privileged ancestor")
            if component is not None:
                child = os.open(component, flags, dir_fd=fd)
                os.close(fd)
                fd = child
        file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
        with os.fdopen(file_fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if (st.st_uid != 0 or st.st_mode & (0o077 if private else 0o022)
                    or not stat.S_ISREG(st.st_mode) or st.st_size > limit or st.st_nlink != 1):
                raise ValueError("unsafe or oversized SPI input")
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
            def identity(s):
                return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns,
                        s.st_uid, s.st_mode, s.st_nlink)
            if len(data) != st.st_size or identity(st) != identity(after):
                raise ValueError("SPI input changed during read")
            return data
    finally:
        os.close(fd)


def local_console():
    try:
        fd = sys.stdin.fileno()
        term = os.ttyname(fd)
        local = (re.fullmatch(r"/dev/tty[1-9][0-9]*", term)
                 and read_text(Path("/sys/class/tty/tty0/active")) == Path(term).name
                 and os.tcgetpgrp(fd) == os.getpgrp()
                 and not any(os.environ.get(key) for key in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")))
    except (OSError, ValueError):
        local = False
    if not local:
        raise ValueError("SPI writes require the active foreground local virtual console")


def qualified_board_id():
    path = Path("/sys/firmware/devicetree/base/serial-number")
    serial = read_text(path)
    identity = sha(serial.encode()) if serial and re.fullmatch(r"[a-f0-9]{16}", serial) else None
    if identity is None or identity not in QUALIFIED_SPI_BOARD_IDS:
        raise ValueError("no qualified identity for this physical board")
    # Execute a root-controlled snapshot of the installed two-read OTP helper.
    try:
        code = read_privileged_file(SPI_EVIDENCE, 262144)
        result = subprocess.run(
            ["/usr/bin/python3", "-I", "-S", "-B", "-", "otp"],
            input=code, capture_output=True, timeout=30,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("hardware OTP identity probe unavailable") from exc
    if (result.returncode or result.stderr
            or result.stdout.splitlines() != [
                b"D.otp | PASS | Two cell reads agree and reproduce the expected U-Boot DT derivation."]
            or read_text(path) != serial):
        raise ValueError("hardware OTP identity does not match the qualified board")
    return identity


def approval_signers(qualification=False):
    if set(TRUSTED_SPI_SIGNERS) & set(SPI_FIRST_WRITE_SIGNERS):
        raise ValueError("production and first-write signers must be distinct")
    return SPI_FIRST_WRITE_SIGNERS if qualification else TRUSTED_SPI_SIGNERS


def gate_blocker(qualification=False):
    if qualification:
        if not SPI_FIRST_WRITE_ENABLED or not SPI_FIRST_WRITE_CASES:
            return "first-write engineering qualification not authorized"
    elif not SPI_PHYSICAL_WRITE_QUALIFIED:
        return "physical write safety qualification not approved"
    return None


def first_write_case(board_id, original):
    if (board_id, sha(original), SPI_SHA256) not in SPI_FIRST_WRITE_CASES:
        raise ValueError("board/original/candidate not enrolled for first-write qualification")


def clock_sample():
    boot_id = read_text(Path("/proc/sys/kernel/random/boot_id"))
    if not boot_id or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", boot_id):
        raise ValueError("recovery boot identity unavailable")
    return {"boot_id": boot_id, "boottime_ns": time.clock_gettime_ns(time.CLOCK_BOOTTIME)}


def trusted_approval_time(clock, expires):
    """Signed owner-observed UTC anchor, tied to this recovery boot and uptime."""
    if (not isinstance(clock, dict) or set(clock) != {"boot_id", "boottime_ns", "utc"}
            or type(clock["utc"]) is not int or clock["utc"] <= 0
            or type(clock["boottime_ns"]) is not int or clock["boottime_ns"] < 0
            or type(expires) is not int):
        raise ValueError("invalid signed SPI clock anchor")
    sample = clock_sample()
    elapsed = sample["boottime_ns"] - clock["boottime_ns"]
    if (sample["boot_id"] != clock["boot_id"] or not 0 <= elapsed <= SPI_APPROVAL_MAX_AGE * 10**9
            or not clock["utc"] < expires <= clock["utc"] + SPI_APPROVAL_MAX_AGE):
        raise ValueError("stale or different-boot SPI clock anchor")
    now = clock["utc"] + elapsed / 10**9
    # The board's wall time must agree with the signed externally observed
    # anchor. This is not a trusted RTC or proof against a hostile kernel.
    if abs(time.time() - now) > SPI_CLOCK_SKEW or now >= expires:
        raise ValueError("untrusted recovery time or expired SPI approval")
    if (type(SPI_KEYRING_REVIEWED_AT) is not int or type(SPI_KEYRING_VALID_UNTIL) is not int
            or not SPI_KEYRING_REVIEWED_AT <= now < SPI_KEYRING_VALID_UNTIL
            or not 0 < SPI_KEYRING_VALID_UNTIL - SPI_KEYRING_REVIEWED_AT <= 86400):
        raise ValueError("SPI revocation/keyring review missing or stale")
    return now


def signed_approval(directory, *, qualification=False):
    signers = approval_signers(qualification)
    if not signers:
        raise ValueError("no pinned SPI release/owner signer enrolled")
    if os.geteuid() != 0:
        raise ValueError("SPI authorization requires root")
    directory = trusted_path(directory, directory=True)
    data = read_privileged_file(directory / "approval.json", 65536)
    signature = read_privileged_file(directory / "approval.json.sig", 65536)
    keyring = read_privileged_file(SPI_KEYRING, 1024 * 1024)
    if not isinstance(SPI_KEYRING_SHA256, str) or not hmac.compare_digest(sha(keyring), SPI_KEYRING_SHA256):
        raise ValueError("SPI keyring is not the pinned reviewed snapshot")
    with tempfile.TemporaryDirectory(prefix="opiarch-spi-verify-") as home:
        payload = Path(home) / "approval.json"
        sig = Path(home) / "approval.json.sig"
        keys = Path(home) / "spi-release.gpg"
        payload.write_bytes(data)
        sig.write_bytes(signature)
        keys.write_bytes(keyring)
        result = subprocess.run(
            ["/usr/bin/gpg", "--no-options", "--batch", "--homedir", home,
             "--no-default-keyring", "--keyring", str(keys), "--no-auto-key-retrieve",
             "--trust-model", "always", "--status-fd", "1", "--verify", str(sig), str(payload)],
            capture_output=True, text=True, timeout=15, env={"PATH": "/usr/bin", "LC_ALL": "C"})
    records = [line.split()[1:] for line in result.stdout.splitlines()
               if line.startswith("[GNUPG:] ")]
    valid = [r for r in records if r and r[0] == "VALIDSIG"]
    bad = {"BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG", "KEYEXPIRED",
           "SIGEXPIRED", "NO_PUBKEY", "KEYREVOKED"}
    if (result.returncode or len(valid) != 1 or len(valid[0]) != 11
            or valid[0][1] not in signers or valid[0][10] != valid[0][1]
            or valid[0][7] != "22" or valid[0][8] not in {"8", "9", "10"}
            or valid[0][9] != "00" or any(r and r[0] in bad for r in records)):
        raise ValueError("SPI approval signature or signer rejected")
    return unique_json(data)


def validate_approval(approval, target, original, operation, plan, board_id, *, qualification=False):
    expected = {"schema": 3, "purpose": "first-write" if qualification else "production",
                "target": target, "board_id": board_id,
                "original_sha256": sha(original), "candidate_sha256": SPI_SHA256,
                "recovery_version": SD_ACCEPTANCE_VERSION or RECOVERY_VERSION, "operation": operation,
                "before_sha256": plan["before_sha256"], "desired_sha256": plan["desired_sha256"],
                "erase_start": plan["erase_start"], "erase_extent": plan["erase_extent"],
                "layout_reviewed": True, "offboard_backup_verified": True}
    if not isinstance(approval, dict) or set(approval) != set(expected) | {"id", "expires_at", "clock"}:
        raise ValueError("unexpected SPI approval fields")
    for key, value in expected.items():
        # Canonical serialization distinguishes booleans, integers and floats, including nested fields.
        if json.dumps(approval[key], sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError("signed SPI approval mismatch: " + key)
    approval_id = approval["id"]
    if not isinstance(approval_id, str) or not re.fullmatch(r"[a-f0-9]{32}", approval_id):
        raise ValueError("invalid SPI approval ID")
    trusted_approval_time(approval["clock"], approval["expires_at"])
    return approval_id


def authorize_transaction(directory, target, original, operation, plan, board_id, *, qualification=False):
    return validate_approval(signed_approval(directory, qualification=qualification),
                             target, original, operation, plan, board_id, qualification=qualification)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fd_mount_id(fd):
    info = Path(f"/proc/self/fdinfo/{fd}").read_text()
    match = re.search(r"^mnt_id:[ \t]+([0-9]+)$", info, re.M)
    if not match:
        raise ValueError("SPI approval ledger mount ID unavailable")
    return match[1]


def validate_ledger_mount(fd):
    mount_id = fd_mount_id(fd)
    pinned = os.fstat(fd)
    live = os.stat(SPI_LEDGER_MOUNT, follow_symlinks=False)
    if not os.path.samestat(pinned, live) or not stat.S_ISDIR(live.st_mode):
        raise ValueError("SPI approval ledger mount changed")
    dev = pinned.st_dev
    devnum = f"{os.major(dev)}:{os.minor(dev)}"
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        mount, _, superblock = line.partition(" - ")
        fields = mount.split()
        if fields[0] == mount_id:
            if (fields[2:5] == [devnum, "/", str(SPI_LEDGER_MOUNT)]
                    and "rw" in fields[5].split(",") and superblock.split()[0:1] == ["ext4"]):
                break
            raise ValueError("SPI approval ledger requires a dedicated writable ext4 mount")
    else:
        raise ValueError("SPI approval ledger mount is unavailable")

    block = (Path("/sys/dev/block") / devnum).resolve(strict=True)
    if not any((parent / "subsystem").resolve().name == "usb" for parent in block.parents):
        raise ValueError("SPI approval ledger must be on a direct USB block device")
    identity = (Path("/dev/disk/by-uuid") / SPI_LEDGER_UUID).stat()
    if not stat.S_ISBLK(identity.st_mode) or identity.st_rdev != dev:
        raise ValueError("SPI approval ledger UUID does not match the mounted device")
    return mount_id


@contextlib.contextmanager
def approval_ledger():
    if not isinstance(SPI_LEDGER_UUID, str) or not re.fullmatch(
            r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", SPI_LEDGER_UUID):
        raise ValueError("external SPI approval ledger is not enrolled")
    if os.path.lexists(SPI_USED_APPROVALS) and any(trusted_path(SPI_USED_APPROVALS, directory=True).iterdir()):
        raise ValueError("legacy SPI approval receipts require reviewed offline migration")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    mount_fd = os.open(trusted_path(SPI_LEDGER_MOUNT, directory=True), flags)
    try:
        root = os.fstat(mount_fd)
        if root.st_uid != 0 or root.st_mode & 0o022:
            raise ValueError("unsafe SPI approval ledger root")
        mount_id = validate_ledger_mount(mount_fd)
        receipts_fd = os.open("receipts", flags, dir_fd=mount_fd)
        try:
            receipts = os.fstat(receipts_fd)
            if receipts.st_uid != 0 or stat.S_IMODE(receipts.st_mode) != 0o700:
                raise ValueError("SPI approval receipts directory must be private and root-owned")
            if fd_mount_id(receipts_fd) != mount_id:
                raise ValueError("SPI approval receipts directory is on another mount")
            yield mount_fd, receipts_fd
            live = os.stat("receipts", dir_fd=mount_fd, follow_symlinks=False)
            if (validate_ledger_mount(mount_fd) != mount_id
                    or fd_mount_id(receipts_fd) != mount_id
                    or not os.path.samestat(receipts, live)
                    or live.st_uid != 0 or stat.S_IMODE(live.st_mode) != 0o700):
                raise ValueError("SPI approval ledger changed during receipt access")
        finally:
            os.close(receipts_fd)
    finally:
        os.close(mount_fd)


def approval_receipt(approval_id, *, consume=False, require_consumed=False):
    if consume and require_consumed:
        raise ValueError("conflicting SPI receipt request")
    if not isinstance(approval_id, str) or not re.fullmatch(r"[a-f0-9]{32}", approval_id):
        raise ValueError("invalid SPI approval ID")
    with approval_ledger() as (mount_fd, receipts_fd):
        if consume:
            fd = os.open(approval_id, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=receipts_fd)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(receipts_fd)
            os.fsync(mount_fd)
        else:
            try:
                receipt = os.stat(approval_id, dir_fd=receipts_fd, follow_symlinks=False)
            except FileNotFoundError:
                if require_consumed:
                    raise ValueError("consumed SPI receipt disappeared")
                return
            if require_consumed:
                if (not stat.S_ISREG(receipt.st_mode) or receipt.st_uid != 0
                        or stat.S_IMODE(receipt.st_mode) != 0o600 or receipt.st_nlink != 1
                        or receipt.st_size != 0):
                    raise ValueError("consumed SPI receipt is unsafe")
                return
            raise ValueError("SPI approval already consumed")


def transaction_plan(operation, device, backup_dir, approval_dir, directory=INSTALLED, *, qualification=False):
    if operation not in ("update", "restore"):
        raise ValueError("unknown SPI operation")
    target = spi_target(device)
    qualified_target(target)
    info, original = backup_snapshot(backup_dir, target, private=True)
    before = current_bytes(target)
    if current_bytes(target) != before:
        raise ValueError("SPI changed between reads")
    if operation == "update":
        _, payload = spi_layout_snapshot(directory)
        if before != original:
            raise ValueError("update requires original backup matching current SPI")
    else:
        payload = original
    plan, desired = plan_bytes(before, payload, target["erasesize"], restore=operation == "restore")
    if qualification and operation == "restore":
        # First-write restore is limited to the reviewed update erase envelope.
        # An unexpected changed byte outside it requires a different review.
        if len(before) != 16 * 1024 * 1024 or before[SPI_UPDATE_EXTENT:] != original[SPI_UPDATE_EXTENT:]:
            raise ValueError("first-write restore has unexpected changes outside approved envelope")
        plan["erase_extent"] = SPI_UPDATE_EXTENT
    if qualification and before == desired:
        raise ValueError("first-write qualification cannot be a no-op")
    if operation == "update" and (plan["erase_start"], plan["erase_extent"]) != (0, SPI_UPDATE_EXTENT):
        raise ValueError("unexpected SPI update erase range")
    blockers = []
    if not layout_approved(target):
        blockers.append("no approved SPI layout for this target")
    gate = gate_blocker(qualification)
    if gate:
        blockers.append(gate)
    try:
        local_console()
        recovery_runtime()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        blockers.append(str(exc))
    board_id = approval_id = None
    try:
        board_id = qualified_board_id()
    except ValueError as exc:
        blockers.append(str(exc))
    if qualification and board_id is not None:
        try:
            first_write_case(board_id, original)
        except ValueError as exc:
            blockers.append(str(exc))
    if not approval_signers(qualification):
        blockers.append("no pinned SPI release/owner signer enrolled")
    elif approval_dir is None:
        blockers.append("signed SPI authorization required")
    elif board_id is not None and not blockers:
        approval_id = authorize_transaction(approval_dir, target, original, operation, plan,
                                            board_id, qualification=qualification)
        approval_receipt(approval_id)
    if not SPI_LEDGER_UUID:
        blockers.append("external SPI approval ledger is not enrolled")
    if os.geteuid() != 0:
        blockers.append("root required")
    purpose = "first-write" if qualification else "production"
    token_data = {"purpose": purpose, "operation": operation, "target": target, "before": sha(before),
                  "desired": sha(desired), "original": info["sha256"], "approval_id": approval_id,
                  "board_id": board_id}
    token = sha(json.dumps(token_data, sort_keys=True, separators=(",", ":")).encode())
    report = {"purpose": purpose, "operation": operation, "target": target, "plan": plan,
              "blockers": blockers, "ready": not blockers, "approval_id": approval_id,
              "confirmation": None if blockers else "SPI-" + ("FIRST-" if qualification else "") + operation.upper() + "-" + token}
    return report, before, desired


@contextlib.contextmanager
def spi_lock():
    if os.geteuid() != 0:
        raise ValueError("root required")
    fd = os.open(SPI_LOCK, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_nlink != 1:
            raise ValueError("unsafe SPI lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


class MtdWriter:
    """Linux AArch64/x86_64 MTD UAPI, never opens a block device."""
    INFO = struct.Struct("=B3xIIIIIQ")
    MEMGETINFO = 0x80204d01
    MEMERASE = 0x40084d02

    def __init__(self, target):
        self.target = target
        self.fd = None

    def __enter__(self):
        target = self.target
        qualified_target(target)
        if spi_target(target["device"]) != target:
            raise ValueError("MTD identity changed before opening")
        fd = os.open("/dev/" + target["device"], os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if not stat.S_ISCHR(st.st_mode) or f"{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}" != target["dev"]:
                raise ValueError("MTD character identity mismatch")
            buf = bytearray(self.INFO.size)
            fcntl.ioctl(fd, self.MEMGETINFO, buf, True)
            kind, flags, size, erase, write, oob, _ = self.INFO.unpack(buf)
            if (kind, size, erase, write, oob) != (3, target["size"], target["erasesize"], 1, 0) or not flags & 0x400 or flags & 0x1000:
                raise ValueError("unsupported or read-only kernel MTD geometry")
            self.fd = fd
            return self
        except BaseException:
            os.close(fd)
            raise

    def __exit__(self, *exc):
        os.close(self.fd)  # mtdchar release calls mtd_sync for writable handles
        self.fd = None

    def read_at(self, offset, size):
        if not 0 <= offset <= self.target["size"] or not 0 <= size <= self.target["size"] - offset:
            raise ValueError("read outside MTD")
        data = bytearray()
        while len(data) < size:
            part = os.pread(self.fd, min(CHUNK, size-len(data)), offset+len(data))
            if not part:
                raise ValueError("short MTD read")
            data.extend(part)
        return bytes(data)

    def erase_sector(self, offset):
        erase = self.target["erasesize"]
        if offset < 0 or offset % erase or offset + erase > self.target["size"]:
            raise ValueError("erase outside MTD")
        fcntl.ioctl(self.fd, self.MEMERASE, struct.pack("=II", offset, erase))

    def write_sector(self, offset, data):
        erase = self.target["erasesize"]
        if offset < 0 or offset % erase or len(data) != erase or offset + erase > self.target["size"]:
            raise ValueError("write outside MTD")
        if os.pwrite(self.fd, data, offset) != len(data):
            raise ValueError("short MTD write: stop and recover")


def apply_sectors(backend, before, desired, extent, erase):
    """Shared real/mock transaction engine; no retry or automatic rollback."""
    if not (len(before) == len(desired) and 0 < extent <= len(before)
            and 0 < erase <= extent and extent % erase == 0
            and len(before) % erase == 0 and before[extent:] == desired[extent:]):
        raise ValueError("invalid transaction extent")
    if backend.read_at(0, len(before)) != before:
        raise ValueError("SPI changed before erase")
    count = 0
    for pos in range(0, extent, erase):
        old, new = before[pos:pos+erase], desired[pos:pos+erase]
        if old == new:
            continue
        if backend.read_at(pos, erase) != old:
            raise ValueError("SPI changed during transaction")
        backend.erase_sector(pos)
        if backend.read_at(pos, erase) != b"\xff" * erase:
            raise ValueError("erase verification failed")
        if new != b"\xff" * erase:
            backend.write_sector(pos, new)
        if backend.read_at(pos, erase) != new:
            raise ValueError("sector readback mismatch: stop and recover")
        count += 1
    if backend.read_at(0, len(before)) != desired:
        raise ValueError("full readback mismatch: stop and recover")
    return count


def publish_json(directory, name, value):
    """Publish a complete record without clobbering an earlier one."""
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    pending = "." + name + "." + os.urandom(8).hex()
    try:
        temporary = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                            0o600, dir_fd=fd)
        try:
            with os.fdopen(temporary, "w") as stream:
                json.dump(value, stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.link(pending, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(pending, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(fd)


def journal(directory, report, phase, failure=None):
    publish_json(directory, phase + ".json", {"phase": phase, "transaction": report, "failure": failure})


def runtime_storage(path):
    """Verify the qualified private single-member SD path and its live mount."""
    path = Path(path)
    if path != SPI_SNAPSHOT_PARENT and path.parent != SPI_SNAPSHOT_PARENT:
        raise ValueError("SPI snapshot must be a direct child of the qualified backup directory")
    path = trusted_path(path, directory=True)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        mount_id = fd_mount_id(fd)
        free = os.fstatvfs(fd)
        if (info.st_uid != 0 or info.st_mode & 0o077
                or free.f_flag & os.ST_RDONLY or free.f_bavail * free.f_frsize < 32 * 1024 * 1024):
            raise ValueError("SPI snapshot storage must be private, writable and have free space")
        result = subprocess.run(
            ["/usr/bin/bash", "-p", str(trusted_path(SPI_QUALIFIER)), "--storage-only", str(path)],
            capture_output=True, text=True, timeout=60,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        if result.returncode or result.stdout.splitlines() != ["E.runtime | PASS | Qualified private SD storage."]:
            raise ValueError("SPI snapshot storage is not the qualified single-member SD filesystem")
        live_fd = os.open(path, flags)
        try:
            live = os.fstat(live_fd)
            if (not os.path.samestat(info, live) or fd_mount_id(live_fd) != mount_id
                    or live.st_uid != 0 or live.st_mode & 0o077):
                raise ValueError("SPI snapshot storage changed")
        finally:
            os.close(live_fd)
        return info.st_dev, info.st_ino, mount_id
    finally:
        os.close(fd)


def execute_transaction(operation, device, backup_dir, approval_dir, snapshot, confirmation, directory=INSTALLED,
                        *, qualification=False, pre_open=None):
    # Missing trust is rejected before opening *any* writable device.
    if not approval_signers(qualification):
        raise ValueError("no pinned SPI release/owner signer enrolled; write disabled")
    gate = gate_blocker(qualification)
    if gate:
        raise ValueError(gate + "; write disabled")
    local_console()
    board_id = qualified_board_id()
    with spi_lock():
        report, before, desired = transaction_plan(operation, device, backup_dir, approval_dir, directory,
                                                   qualification=qualification)
        if not report["ready"]:
            raise ValueError("SPI write blocked: " + "; ".join(report["blockers"]))
        if not hmac.compare_digest(confirmation, report["confirmation"]):
            raise ValueError("confirmation does not match exact transaction")
        snapshot = Path(os.path.abspath(snapshot))
        parent_identity = runtime_storage(snapshot.parent)
        if snapshot.exists() or snapshot.is_symlink():
            raise ValueError("pre-operation snapshot must be a new directory")
        target = report["target"]
        info = backup(device, snapshot)
        if info["target"] != target or info["sha256"] != sha(before):
            raise ValueError("pre-operation snapshot does not match approved plan")
        snapshot_identity = runtime_storage(snapshot)
        if (snapshot_identity[0], snapshot_identity[2]) != (parent_identity[0], parent_identity[2]):
            raise ValueError("SPI snapshot is not on its qualified parent mount")
        journal(snapshot, report, "prepared")

        def check_storage():
            if (runtime_storage(snapshot.parent) != parent_identity
                    or runtime_storage(snapshot) != snapshot_identity):
                raise ValueError("SPI snapshot or parent changed")

        try:
            recovery_runtime()
            runtime_isolation()  # No receipt is spent on a failed preliminary B.
            check_storage()
            # Recheck signature and runtime state after durable backup and before erase.
            new_report, new_before, new_desired = transaction_plan(operation, device, backup_dir, approval_dir, directory,
                                                                  qualification=qualification)
            if not new_report["ready"] or new_report != report or new_before != before or new_desired != desired:
                raise ValueError("transaction changed after snapshot")
            approval_receipt(report["approval_id"], consume=True)
            journal(snapshot, report, "writing")
            local_console()
            if qualified_board_id() != board_id:
                raise ValueError("physical board identity changed")
            recovery_runtime()
            runtime_isolation()
            # The isolation sweep can take time. Revalidate the exact signed
            # authorization and time anchor, consumed receipt and storage.
            if pre_open is not None:
                pre_open()
            original = before if operation == "update" else desired
            if authorize_transaction(approval_dir, target, original, operation, report["plan"], board_id,
                                     qualification=qualification) != report["approval_id"]:
                raise ValueError("SPI authorization changed before writable open")
            approval_receipt(report["approval_id"], require_consumed=True)
            check_storage()
            local_console()
            with MtdWriter(target) as backend:
                count = apply_sectors(backend, before, desired, report["plan"]["erase_extent"], target["erasesize"])
            if current_bytes(target) != desired or current_bytes(target) != desired:
                raise ValueError("independent post-close readback mismatch")
            check_storage()
            journal(snapshot, report, "verified")
            return {"operation": operation, "changed_sectors": count, "readback": "pass",
                    "sha256": sha(desired), "snapshot": str(snapshot)}
        except BaseException as exc:
            try:
                check_storage()
                journal(snapshot, report, "failed-stop-and-recover", f"{type(exc).__name__}: {exc}")
            except (OSError, ValueError, subprocess.SubprocessError) as journal_error:
                exc.add_note(f"Could not persist failure record: {journal_error}")
                print(f"SPI failure journal unavailable: {journal_error}", file=sys.stderr)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("clock-sample", help="private current boot ID and monotonic sample; no device writes")
    m = sub.add_parser("manifest", help="CI: create candidate manifest")
    m.add_argument("directory", type=Path)
    c = sub.add_parser("check", help="verify candidate integrity without writing devices")
    c.add_argument("directory", type=Path, nargs="?", default=INSTALLED)
    c.add_argument("--medium", choices=IMAGES, required=True)
    p = sub.add_parser("plan", help="inspect candidate and board; no flashing")
    p.add_argument("directory", type=Path, nargs="?", default=INSTALLED)
    p.add_argument("--medium", choices=IMAGES, required=True)
    p.add_argument("--device")
    p.add_argument("--backup", type=Path)
    b = sub.add_parser("backup", help="read and verify an explicit SPI NOR device locally")
    b.add_argument("--device", required=True)
    b.add_argument("--output", type=Path, required=True)
    layout = sub.add_parser("spi-layout", help="inspect pinned image and original binman map")
    layout.add_argument("directory", type=Path, nargs="?", default=INSTALLED)
    audit = sub.add_parser("spi-audit", help="read twice, compare and calculate write plan; no writes")
    audit.add_argument("directory", type=Path, nargs="?", default=INSTALLED)
    audit.add_argument("--device", required=True)
    audit.add_argument("--backup", type=Path)
    restore = sub.add_parser("restore-plan", help="verify full backup and calculate restore; no writes")
    restore.add_argument("--device", required=True)
    restore.add_argument("--backup", type=Path, required=True)
    for name in ("write-plan", "update", "restore"):
        a = sub.add_parser(name, help="guarded SPI transaction; no writes without signed approval")
        if name == "write-plan":
            a.add_argument("--operation", choices=("update", "restore"), required=True)
        a.add_argument("--qualification", action="store_true",
                       help="select separate, disabled-by-default first-write policy; not an override")
        a.add_argument("--device", required=True)
        a.add_argument("--backup", type=Path, required=True)
        a.add_argument("--approval", type=Path, required=name != "write-plan")
        a.add_argument("--candidate", type=Path, default=INSTALLED)
        if name != "write-plan":
            a.add_argument("--snapshot", type=Path, required=True)
            a.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = inventory()
            try:
                result["storage"] = json.loads(subprocess.check_output(
                    ["lsblk", "--json", "--output", "NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS,TRAN"],
                    text=True))
            except (OSError, subprocess.SubprocessError, ValueError):
                result["storage"] = None
        elif args.command == "clock-sample":
            result = clock_sample()
        elif args.command == "manifest":
            result = manifest(args.directory)
            (args.directory / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
        elif args.command == "check":
            result = check(args.directory, args.medium)
        elif args.command == "plan":
            result = update_plan(args.directory, args.medium, args.device, args.backup)
        elif args.command == "backup":
            with spi_lock():
                result = backup(args.device, args.output)
        elif args.command == "spi-layout":
            result = spi_layout(args.directory)
        elif args.command == "spi-audit":
            result = spi_audit(args.directory, args.device, args.backup)
        elif args.command == "restore-plan":
            result = restore_plan(args.device, args.backup)
        elif args.command == "write-plan":
            result, _, _ = transaction_plan(args.operation, args.device, args.backup, args.approval, args.candidate,
                                            qualification=args.qualification)
        elif args.command in ("update", "restore"):
            result = execute_transaction(args.command, args.device, args.backup, args.approval,
                                         args.snapshot, args.confirm, args.candidate,
                                         qualification=args.qualification)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
