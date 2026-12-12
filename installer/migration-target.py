#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Pure target policy and offline destination finalization; no raw device writes."""
import argparse
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import subprocess
import uuid

GIB = 1024**3
MIB = 1024**2
REQUIRED_BOOT = (
    "Image-opiarch-pciefix", "initramfs-opiarch-pciefix.img",
    "dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb",
    "Image", "initramfs-linux.img", "dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb",
)
POLICY = {
    "nvme": {"embed_loader": False, "boot_path": "compatible SPI U-Boot required"},
    "emmc": {"embed_loader": True, "boot_path": "SD/eMMC loader in user area; actual boot path unverified"},
}


def plan(medium, source_bytes, destination_bytes):
    if medium not in POLICY:
        raise ValueError("unsupported target medium")
    # Conservative: do not infer shrinkability from compressed used bytes.
    if source_bytes < 2*GIB or destination_bytes < source_bytes + 512*MIB:
        raise ValueError("target must exceed source image capacity by at least 512 MiB")
    return {"medium": medium, "source_bytes": source_bytes,
            "destination_bytes": destination_bytes, **POLICY[medium],
            "first_partition_sector": 32768, "root_start_sector": 2129920,
            "physical_write_available": False}


def load_layout():
    loader = importlib.machinery.SourceFileLoader("layout", str(Path(__file__).with_name("image-layout.py")))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def require_mount(path, fs, fsroot):
    if run("findmnt", "-n", "-o", "FSTYPE", "--mountpoint", str(path)) != fs:
        raise ValueError("unexpected destination filesystem")
    if run("findmnt", "-n", "-o", "FSROOT", "--mountpoint", str(path)) != fsroot:
        raise ValueError("unexpected destination subvolume")
    if "rw" not in run("findmnt", "-n", "-o", "OPTIONS", "--mountpoint", str(path)).split(","):
        raise ValueError("destination is not writable")
    return run("findmnt", "-n", "-o", "UUID", "--mountpoint", str(path))


def finalize(top, boot, medium, source_root_uuid, source_boot_uuid):
    """Only invoked by the disposable CI target harness until physical gates pass."""
    if medium not in POLICY:
        raise ValueError("unsupported medium")
    top, boot = Path(top).resolve(), Path(boot).resolve()
    if top == boot or top.is_relative_to(boot) or boot.is_relative_to(top):
        raise ValueError("overlapping destination mounts")
    root_uuid = require_mount(top, "btrfs", "/")
    boot_uuid = require_mount(boot, "vfat", "/")
    if uuid.UUID(root_uuid) == uuid.UUID(source_root_uuid) or boot_uuid.upper() == source_boot_uuid.upper():
        raise ValueError("destination UUID collision")
    root = top / "@"
    if not (root / "var/lib/opiarch/setup-complete").is_file():
        raise ValueError("copied setup state missing")
    for item in REQUIRED_BOOT:
        p = boot / item
        if not p.is_file() or p.is_symlink() or p.stat().st_size == 0:
            raise ValueError("missing boot file: " + item)
    for version in ("7.3.8-opiarch-pciefix", "7.3.8-1-aarch64-ARCH"):
        if not (root / "usr/lib/modules" / version / "modules.dep").is_file():
            raise ValueError("missing matching module tree: " + version)
    layout = load_layout()
    current_extlinux = (boot / "extlinux/extlinux.conf").read_text()
    old_fstab, old_extlinux = layout.configs(source_root_uuid, source_boot_uuid)
    splash = current_extlinux != old_extlinux and current_extlinux == layout.configs(
        source_root_uuid, source_boot_uuid, splash=True)[1]
    if splash:
        archive = boot / "initramfs-opiarch-splash.img"
        if not archive.is_file() or archive.is_symlink() or archive.stat().st_size == 0:
            raise ValueError("missing Plymouth initramfs")
        old_fstab, old_extlinux = layout.configs(source_root_uuid, source_boot_uuid, splash=True)
    new_fstab, new_extlinux = layout.configs(root_uuid, boot_uuid, splash=splash)
    # Reject custom boot configuration rather than silently dropping user settings.
    if (root / "etc/fstab").read_text() != old_fstab or current_extlinux != old_extlinux:
        raise ValueError("custom source fstab or extlinux; manual review required")
    (root / "etc/fstab").write_text(new_fstab)
    (boot / "extlinux/extlinux.conf").write_text(new_extlinux)
    (root / "usr/share/opiarch/sd-layout-v1").unlink(missing_ok=True)
    (root / "var/lib/opiarch/sd-expanded").unlink(missing_ok=True)
    # Remove only the known enable symlink, never an arbitrary service.
    link = root / "etc/systemd/system/multi-user.target.wants/opiarch-expand.service"
    if link.is_symlink():
        if str(link.readlink()) != "/etc/systemd/system/opiarch-expand.service":
            raise ValueError("unexpected expansion unit link")
        link.unlink()
    elif link.exists():
        raise ValueError("unexpected expansion unit file")
    record = {"medium": medium, "root_uuid": root_uuid, "boot_uuid": boot_uuid,
              "boot_path": POLICY[medium]["boot_path"], "physical_boot_verified": False}
    (root / "var/lib/opiarch/migration.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("medium", choices=POLICY)
    parser.add_argument("source_bytes", type=int)
    parser.add_argument("destination_bytes", type=int)
    args = parser.parse_args()
    print(json.dumps(plan(args.medium, args.source_bytes, args.destination_bytes), indent=2))


if __name__ == "__main__":
    main()
