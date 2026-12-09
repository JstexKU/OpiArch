#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read-only preflight for the exact AP6256 paths, including compressed variants."""
import argparse
import json
from pathlib import Path
import sys

NAMES = ("brcmfmac43456-sdio.bin", "brcmfmac43456-sdio.clm_blob",
         "brcmfmac43456-sdio.txt", "BCM4345C5.hcd")
PREFIX = "usr/lib/firmware/brcm/"
SUFFIXES = ("", ".xz", ".zst", ".gz")
PATHS = {p + name + suffix for p in (PREFIX, "lib/firmware/brcm/")
         for name in NAMES for suffix in SUFFIXES}


def section(path, name):
    lines = path.read_text().splitlines()
    try:
        index = lines.index("%" + name + "%") + 1
    except ValueError:
        return []
    result = []
    for line in lines[index:]:
        if not line or line.startswith("%"):
            break
        result.append(line)
    return result


def inspect(root):
    db = root / "var/lib/pacman/local"
    if not db.is_dir():
        raise ValueError("missing Pacman local database")
    packages = {}
    owners = {}
    for entry in sorted(db.iterdir()):
        if not (entry / "desc").is_file():
            continue
        name, = section(entry / "desc", "NAME")
        version, = section(entry / "desc", "VERSION")
        packages[name] = version
        if (entry / "files").is_file():
            for path in section(entry / "files", "FILES"):
                if path in PATHS:
                    owners.setdefault(path, []).append(name)
    existing = sorted(p for p in PATHS if (root / p).exists() or (root / p).is_symlink())
    return {"wireless_regdb": packages.get("wireless-regdb"),
            "linux_firmware_broadcom": packages.get("linux-firmware-broadcom"),
            "owners": owners, "existing_paths": existing}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/"))
    parser.add_argument("--fresh", action="store_true", help="require clean image before copying")
    args = parser.parse_args()
    result = inspect(args.root)
    print(json.dumps(result, indent=2))
    if not result["wireless_regdb"] or not result["linux_firmware_broadcom"]:
        return 1
    if args.fresh and (result["owners"] or result["existing_paths"]):
        return 1
    # Any existing package ownership or compressed alternative needs review.
    if result["owners"] or any(p.endswith((".xz", ".zst", ".gz")) for p in result["existing_paths"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
