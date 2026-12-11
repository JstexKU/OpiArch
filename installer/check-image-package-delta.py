#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Require exact input package inventory, apart from the pinned local packages
and the signed, previously absent mandatory console packages."""
import sys
from pathlib import Path

CONSOLE = {"kitty-terminfo", "ncurses", "kbd"}
LOCAL = {"linux-opiarch": "7.3.8-2", "uboot-opiarch": "2026.01-3", "opiarch-branding": "0.1.0-1"}


def parse_inventory(text):
    result = {}
    for line in text.splitlines():
        name, version = line.split()
        if name in result:
            raise ValueError(f"duplicate package: {name}")
        result[name] = version
    return result


def verify(before, after, selected):
    if not {"linux-opiarch", "uboot-opiarch"} <= before.keys():
        raise ValueError("missing local packages in input")
    if set(selected) != CONSOLE - before.keys():
        raise ValueError("console selection is not exactly the missing packages")
    expected = before | selected | LOCAL
    if expected != after:
        raise ValueError("unexpected installed package inventory change")
    return expected


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: check-image-package-delta.py BEFORE AFTER SELECTED")
    verify(*(parse_inventory(Path(p).read_text()) for p in sys.argv[1:]))
    print("PASS: exact existing packages preserved; only pinned local packages and signed missing console inputs")
