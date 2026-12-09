#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Board inventory, verified local backup and update preflight. No live flashing."""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path
import subprocess
import sys
import struct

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
SPI_BYTES = 1775104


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
            "mtd": devices, "writes_enabled": False}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(directory):
    images = {}
    for medium, name in IMAGES.items():
        p = directory / name
        size = p.stat().st_size
        if not size or not p.is_file() or p.is_symlink():
            raise ValueError(f"invalid image: {name}")
        images[medium] = {"file": name, "bytes": size, "sha256": digest(p)}
    if images["spi"]["sha256"] == images["sd-emmc"]["sha256"]:
        raise ValueError("SPI and SD/eMMC images unexpectedly identical")
    return {"board": BOARD, "uboot_commit": UBOOT, "rkbin_commit": RKBIN,
            "images": images, "physical_acceptance": False}


def check(directory, medium):
    expected = json.loads((directory / "manifest.json").read_text())
    actual = manifest(directory)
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
    if actual != expected or digest(image) != expected or image.stat().st_size != target["size"]:
        raise ValueError("backup verification failed; incomplete backup retained")
    info = {"schema": 1, "target": target, "bytes": target["size"],
            "sha256": expected, "file": image.name,
            "scope": "exact MTD device extent; not necessarily whole SPI flash"}
    with (output / "backup.json").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(info, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    directory_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    return info


def verify_backup(directory, target):
    metadata = directory / "backup.json"
    image = directory / "spi-backup.bin"
    if metadata.is_symlink() or image.is_symlink() or not image.is_file():
        raise ValueError("invalid backup files")
    info = json.loads(metadata.read_text())
    if (info.get("schema") != 1 or info.get("target") != target
            or info.get("file") != image.name or info.get("bytes") != target["size"]
            or image.stat().st_size != target["size"]
            or info.get("sha256") != digest(image)):
        raise ValueError("backup integrity or target identity mismatch")
    return info


def update_plan(directory, medium, device=None, backup_dir=None):
    candidate = check(directory, medium)
    board = inventory()
    blockers = ["authenticated release and pinned release key unavailable",
                "physical boot and recovery not accepted",
                "live flash backend disabled"]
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
        if (target["name"], target["size"], target["erasesize"], target["offset"]) not in APPROVED_SPI_LAYOUTS:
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


def spi_layout(directory):
    """Check exact build artifact, original binman map and FIT header.

    This verifies candidate structure only; not the existing SPI environment
    layout, authentication, boot success or recovery.
    """
    info = check(directory, "spi")
    if info["sha256"] != SPI_SHA256 or info["bytes"] != SPI_BYTES:
        raise ValueError("SPI candidate differs from pinned engineering image")
    payload = (directory / info["file"]).read_bytes()
    config = (directory / "uboot.config").read_text().splitlines()
    for flag in ("CONFIG_TARGET_ORANGEPI_3B_RK3566", "CONFIG_ROCKCHIP_SPI_IMAGE",
                 "CONFIG_NVME_PCI", "CONFIG_PCIE_DW_ROCKCHIP"):
        if flag + "=y" not in config:
            raise ValueError("candidate config missing " + flag)
    if not any("rk3566-orangepi-3b-v2.1" in line for line in config):
        raise ValueError("v2.1 device tree absent")
    entries = []
    for line in (directory / (info["file"] + ".layout.txt")).read_text().splitlines():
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
    if not fits:
        raise ValueError("no bounded FIT header at binman position")
    return {"candidate": info, "binman_entries": entries, "fit": fits,
            "image_start": 0, "structure": "pass", "physical_acceptance": False,
            "writes_enabled": False}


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
        data = src.read(target["size"])
    if len(data) != target["size"] or spi_target(target["device"]) != target:
        raise ValueError("short read or changed MTD identity")
    return data


def spi_audit(directory, device, backup_dir=None):
    layout = spi_layout(directory)
    target = spi_target(device)
    before = current_bytes(target)
    if current_bytes(target) != before:
        raise ValueError("SPI changed between reads")
    payload = (directory / IMAGES["spi"]).read_bytes()
    plan, _ = plan_bytes(before, payload, target["erasesize"])
    if backup_dir is not None:
        info = verify_backup(backup_dir, target)
        if info["sha256"] != plan["before_sha256"]:
            raise ValueError("backup does not match current SPI")
    return {"target": target, "layout": layout, "current_prefix_sha256": hashlib.sha256(before[:len(payload)]).hexdigest(),
            "prefix_matches": before[:len(payload)] == payload, "plan": plan,
            "backup_matches_current": True if backup_dir is not None else None,
            "blockers": ["existing SPI environment/layout not approved",
                         "authenticated release unavailable", "independent recovery unverified"],
            "writes_enabled": False}


def restore_plan(device, directory):
    target = spi_target(device)
    info = verify_backup(directory, target)
    before = current_bytes(target)
    payload = (directory / info["file"]).read_bytes()
    plan, _ = plan_bytes(before, payload, target["erasesize"], restore=True)
    return {"target": target, "backup": info, "plan": plan,
            "writes_enabled": False, "blocker": "independent recovery not approved"}


def simulate_restore(before, payload, erase_size, *, confirmed=False,
                     authenticated=False, layout_approved=False, recovery_verified=False,
                     backend=None):
    """Full-extent restore on an injected test backend only."""
    plan_bytes(before, payload, erase_size, restore=True)
    return simulate_update(before, payload, len(before), erase_size,
                           confirmed=confirmed, authenticated=authenticated,
                           layout_approved=layout_approved, recovery_verified=recovery_verified,
                           backend=backend)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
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
    for name in ("update", "restore"):
        sub.add_parser(name, help="unavailable until physical recovery acceptance")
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
        elif args.command == "manifest":
            result = manifest(args.directory)
            (args.directory / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
        elif args.command == "check":
            result = check(args.directory, args.medium)
        elif args.command == "plan":
            result = update_plan(args.directory, args.medium, args.device, args.backup)
        elif args.command == "backup":
            result = backup(args.device, args.output)
        elif args.command == "spi-layout":
            result = spi_layout(args.directory)
        elif args.command == "spi-audit":
            result = spi_audit(args.directory, args.device, args.backup)
        elif args.command == "restore-plan":
            result = restore_plan(args.device, args.backup)
        else:
            parser.exit(2, "Unavailable: no approved physical flash/recovery procedure.\n")
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
