#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Verify the exact archived AP6256 paths without extracting onto disk."""
import hashlib
from pathlib import Path
import subprocess
import sys


def verify(archive):
    archive = Path(archive).resolve(strict=True)
    if not archive.is_file() or archive.stat().st_size > 4 * 1024**2:
        raise ValueError("Invalid AP6256 package size")
    manifest = Path(__file__).with_name("confirmed.sha256").read_text()
    expected = {"usr/lib/firmware/brcm/" + name: checksum
                for checksum, name in (line.split() for line in manifest.splitlines())}
    listing = subprocess.check_output(["bsdtar", "-tf", str(archive)], text=True).splitlines()
    files = [path for path in listing if not path.endswith("/")]
    if sorted(path for path in files if path not in {".BUILDINFO", ".MTREE", ".PKGINFO"}) != sorted(expected):
        raise ValueError("Unexpected or duplicate AP6256 package paths")
    metadata = subprocess.check_output(["bsdtar", "-xOf", str(archive), ".PKGINFO"], text=True).splitlines()
    if [line for line in metadata if line.startswith("pkgname = ")] != ["pkgname = opiarch-firmware-ap6256"]:
        raise ValueError("Unexpected AP6256 package identity")
    for path, checksum in expected.items():
        data = subprocess.check_output(["bsdtar", "-xOf", str(archive), path])
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError("AP6256 checksum mismatch: " + path)


if __name__ == "__main__":
    try:
        verify(sys.argv[1])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
