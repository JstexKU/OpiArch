#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Copy a trusted Docker export, omitting only runtime container markers."""
import sys
import tarfile

MARKERS = {".dockerenv", "run/.containerenv", "run/systemd/container"}


def marker(name):
    while name.startswith("./"):
        name = name[2:]
    return name.rstrip("/") in MARKERS


def filter_archive(source, target):
    # PAX retains long names, numeric ownership, fractional mtime and
    # SCHILY.xattr.* (including binary capabilities), plus link/device metadata.
    # No extraction, path resolution or in-place tar deletion.
    removed = 0
    with tarfile.open(fileobj=source, mode="r|", errorlevel=2) as src:
        with tarfile.open(fileobj=target, mode="w|", format=tarfile.PAX_FORMAT) as dst:
            for member in src:
                if marker(member.name):
                    removed += 1
                    continue
                if member.issparse():
                    raise ValueError("unexpected sparse Docker export member")
                if member.islnk() and marker(member.linkname):
                    raise ValueError("hardlink to excluded container marker")
                if member.isreg():
                    with src.extractfile(member) as data:
                        dst.addfile(member, data)
                else:
                    dst.addfile(member)
    return removed


if __name__ == "__main__":
    count = filter_archive(sys.stdin.buffer, sys.stdout.buffer)
    print(f"Removed {count} container marker entries", file=sys.stderr)
