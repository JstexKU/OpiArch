#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Require exact input package inventory, apart from the pinned local packages
and the signed closure of missing image package dependencies."""
import sys
from pathlib import Path

REQUIRED = {"kitty-terminfo", "ncurses", "kbd", "fastfetch"}
TOUCH = set((Path(__file__).resolve().parents[1] / "profiles/touch/packages.txt").read_text().split()) | {"plymouth"}
LOCAL = {"linux-opiarch": "7.3.8-2", "uboot-opiarch": "2026.01-3", "opiarch-branding": "0.1.0-5"}


def parse_inventory(text):
    result = {}
    for line in text.splitlines():
        name, version = line.split()
        if name in result:
            raise ValueError(f"duplicate package: {name}")
        result[name] = version
    return result


def verify(before, after, selected, variant="base", resolved=None):
    if not {"linux-opiarch", "uboot-opiarch"} <= before.keys():
        raise ValueError("missing local packages in input")
    required = REQUIRED | (TOUCH if variant == "touch" else set())
    if not required - before.keys() <= selected.keys():
        raise ValueError("missing required signed packages")
    if selected.keys() & (before.keys() | LOCAL.keys()):
        raise ValueError("signed inputs cannot replace an installed or local package")
    if set(selected) != (required - before.keys() if resolved is None else set(resolved)):
        raise ValueError("installed signed inputs differ from the resolved transaction")
    if variant == "base" and "plymouth" in selected:
        raise ValueError("Plymouth cannot be added to Base")
    expected = before | selected | LOCAL
    if expected != after:
        raise ValueError("unexpected installed package inventory change")
    return expected


if __name__ == "__main__":
    if len(sys.argv) != 6:
        raise SystemExit("usage: check-image-package-delta.py BEFORE AFTER SELECTED VARIANT RESOLUTION")
    variant = sys.argv[4]
    if variant not in {"base", "touch"}:
        raise SystemExit("unsupported image variant")
    resolved = [line.split()[0] for line in Path(sys.argv[5]).read_text().splitlines()]
    verify(*(parse_inventory(Path(p).read_text()) for p in sys.argv[1:4]), variant, resolved)
    print("PASS: exact existing packages preserved; only pinned local packages and resolved signed inputs")
