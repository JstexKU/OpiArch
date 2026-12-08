#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read-only board inventory and candidate inspection. No flashing backend."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BOARD = "Orange Pi 3B v2.1"
UBOOT = "127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3"
RKBIN = "98f106532c684c1741c10d027566bfd3662a4698"
IMAGES = {"sd-emmc": "u-boot-rockchip.bin", "spi": "u-boot-rockchip-spi.bin"}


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    m = sub.add_parser("manifest", help="CI: create candidate manifest")
    m.add_argument("directory", type=Path)
    c = sub.add_parser("check", help="verify candidate integrity without writing devices")
    c.add_argument("directory", type=Path)
    c.add_argument("--medium", choices=IMAGES, required=True)
    p = sub.add_parser("plan", help="inspect candidate and board; no flashing")
    p.add_argument("directory", type=Path)
    p.add_argument("--medium", choices=IMAGES, required=True)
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
            result = {"board": inventory(), "candidate": check(args.directory, args.medium),
                      "blocked": "physical boot/recovery and authenticated release required"}
        else:
            parser.exit(2, "Unavailable: no approved physical flash/recovery procedure.\n")
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
