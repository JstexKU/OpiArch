#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Require exact input package inventory, apart from the pinned local packages
and the signed closure of missing image package dependencies."""
import json
import subprocess
import sys
from pathlib import Path

REQUIRED = {"kitty-terminfo", "ncurses", "kbd", "fastfetch", "pacman-contrib", "fakeroot", "restic"}
TOUCH = set((Path(__file__).resolve().parents[1] / "profiles/touch/packages.txt").read_text().split()) | {"plymouth"}
BOOT = {"linux-opiarch": "7.3.8-2", "uboot-opiarch": "2026.01-3",
        "linux-aarch64": "7.3.8-1", "opiarch-kernel-hooks": "1-1"}
FROZEN = json.loads(Path(__file__).with_name("alpha-freeze.json").read_text())["packages"]
LOCAL = {name: FROZEN[name] for name in ("opiarch-management", "opiarch-branding")}
FRONTEND = {"opiarch-control-center": FROZEN["opiarch-control-center"]}
PRIVATE_FIRMWARE = {"opiarch-firmware-ap6256": "0.1.d1d1061dc4275766-1"}


def parse_inventory(text):
    result = {}
    for line in text.splitlines():
        name, version = line.split()
        if name in result:
            raise ValueError(f"duplicate package: {name}")
        result[name] = version
    return result


def verify(before, after, selected, variant="base", resolved=None, visibility="public"):
    if any(before.get(name) != version for name, version in BOOT.items()):
        raise ValueError("input boot package version does not match the accepted image")
    local = LOCAL | (FRONTEND if variant == "touch" else {})
    if visibility == "private":
        local |= PRIVATE_FIRMWARE
    elif (PRIVATE_FIRMWARE.keys() | {"opiarch-firmware"}) & before.keys():
        raise ValueError("private firmware in public image input")
    required = REQUIRED | (TOUCH if variant == "touch" else set())
    if not required - before.keys() <= selected.keys():
        raise ValueError("missing required signed packages")
    if selected.keys() & (before.keys() | LOCAL.keys() | FRONTEND.keys() | PRIVATE_FIRMWARE.keys()):
        raise ValueError("signed inputs cannot replace an installed or local package")
    if set(selected) != (required - before.keys() if resolved is None else set(resolved)):
        raise ValueError("installed signed inputs differ from the resolved transaction")
    if variant == "base" and {"plymouth", "gtk4", "libadwaita", *FRONTEND} & after.keys():
        raise ValueError("graphical stack cannot be added to Base")
    restic = after.get("restic", "")
    if not restic or int(subprocess.check_output(["vercmp", restic, "0.20.0"], text=True)) < 0:
        raise ValueError("Restic with the 0.20.0 restore security fixes is required")
    expected = before | selected | local
    if expected != after:
        raise ValueError("unexpected installed package inventory change")
    return expected


if __name__ == "__main__":
    if len(sys.argv) != 7:
        raise SystemExit("usage: check-image-package-delta.py BEFORE AFTER SELECTED VARIANT RESOLUTION VISIBILITY")
    variant = sys.argv[4]
    if variant not in {"base", "touch"} or sys.argv[6] not in {"public", "private"}:
        raise SystemExit("unsupported image variant")
    resolved = [line.split()[0] for line in Path(sys.argv[5]).read_text().splitlines()]
    verify(*(parse_inventory(Path(p).read_text()) for p in sys.argv[1:4]), variant, resolved, sys.argv[6])
    print("PASS: exact existing packages preserved; only pinned local packages and resolved signed inputs")
