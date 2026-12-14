#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Pure image layout and configuration generation; never opens a device."""
import argparse
import json
from pathlib import Path
import uuid

MIB = 1024**2
SECTOR = 512
BOOT_START = 16 * MIB
BOOT_SIZE = 1024 * MIB
UBOOT_OFFSET = 64 * SECTOR
SUBVOLUMES = {"@": "/", "@home": "/home", "@log": "/var/log",
              "@cache": "/var/cache", "@snapshots": "/.snapshots"}
PATCH_DTB = "/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb"
STOCK_DTB = "/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb"


def layout(size_gib, uboot_size, *, boot_mib=None):
    if boot_mib is None:
        if size_gib not in (5, 8, 12):
            raise ValueError("unsupported candidate image size")
        boot_bytes = BOOT_SIZE
    else:
        if not (1 <= size_gib <= 999 and 512 <= boot_mib <= 4096
                and size_gib * 1024 > boot_mib + 16 + 1024):
            raise ValueError("unsupported offline image geometry")
        boot_bytes = boot_mib * MIB
    if not 0 < uboot_size <= BOOT_START - UBOOT_OFFSET:
        raise ValueError("U-Boot overlaps boot partition")
    root_start = (BOOT_START + boot_bytes) // SECTOR
    return {"bytes": size_gib * 1024**3, "sector_bytes": SECTOR,
            "uboot_offset": UBOOT_OFFSET, "uboot_bytes": uboot_size,
            "boot_start": BOOT_START // SECTOR,
            "boot_end": root_start - 1,
            "root_start": root_start}


def configs(root_uuid, boot_uuid, splash=False, *, stock=True):
    root_uuid = str(uuid.UUID(root_uuid))
    import re
    if not re.fullmatch(r"[A-Fa-f0-9]{4}-[A-Fa-f0-9]{4}", boot_uuid):
        raise ValueError("invalid FAT UUID")
    fstab = "# OpiArch SD image; UUIDs refer to this image's filesystems.\n"
    for volume, target in SUBVOLUMES.items():
        fstab += f"UUID={root_uuid} {target} btrfs rw,noatime,compress=zstd:3,subvol={volume} 0 0\n"
    fstab += f"UUID={boot_uuid} /boot vfat rw,umask=0077 0 2\n"
    extlinux = "DEFAULT pciefix\nTIMEOUT 30\nMENU TITLE OpiArch boot menu\n\n"
    patched = "/Image-opiarch-pciefix"
    diagnostics = "/initramfs-opiarch-pciefix.img"
    disable = " plymouth.enable=0" if splash else ""
    entries = [
        ("pciefix", "OpiArch patched kernel", patched, diagnostics, PATCH_DTB, ""),
    ]
    if stock:
        entries.append(("arch", "Arch stock kernel (fallback)", "/Image", "/initramfs-linux.img", STOCK_DTB, disable))
    if splash:
        entries[:1] = [
            ("pciefix", "OpiArch", patched, "/initramfs-opiarch-splash.img", PATCH_DTB, " quiet splash"),
            ("pciefix-text", "OpiArch diagnostics (text)", patched, diagnostics, PATCH_DTB, disable),
        ]
    for label, name, image, initrd, dtb, options in entries:
        extlinux += (f"LABEL {label}\n  MENU LABEL {name}\n  LINUX {image}\n"
                     f"  INITRD {initrd}\n  FDT {dtb}\n"
                     f"  APPEND root=UUID={root_uuid} rootflags=subvol=@ rw rootwait console=tty1{options}\n\n")
    return fstab, extlinux


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("layout")
    p.add_argument("gib", type=int)
    p.add_argument("uboot_bytes", type=int)
    p.add_argument("--boot-mib", type=int, help="FAT32 size for offline recovery images")
    c = sub.add_parser("configs")
    c.add_argument("root_uuid")
    c.add_argument("boot_uuid")
    c.add_argument("output", type=Path)
    c.add_argument("--splash", action="store_true")
    c.add_argument("--no-stock", action="store_true")
    args = parser.parse_args()
    if args.command == "layout":
        print(json.dumps(layout(args.gib, args.uboot_bytes, boot_mib=args.boot_mib)))
    else:
        fstab, extlinux = configs(args.root_uuid, args.boot_uuid, args.splash, stock=not args.no_stock)
        args.output.mkdir(exist_ok=True, parents=True)
        (args.output / "fstab").write_text(fstab)
        (args.output / "extlinux.conf").write_text(extlinux)


if __name__ == "__main__":
    main()
