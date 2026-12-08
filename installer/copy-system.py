#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Offline copy engine. Only the CI harness may call it until physical acceptance."""
import os
from pathlib import Path
import subprocess

VOLUMES = ("@", "@home", "@log", "@cache", "@snapshots")


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def copy_system(source, destination, source_boot, dest_boot):
    """Both top-level Btrfs mounts; source read-only and destination fresh."""
    source, destination, source_boot, dest_boot = map(
        lambda p: Path(p).resolve(), (source, destination, source_boot, dest_boot))
    paths = (source, destination, source_boot, dest_boot)
    if len(set(paths)) != 4 or any(a.is_relative_to(b) for a in paths for b in paths if a != b):
        raise ValueError("overlapping source/destination mounts")
    for path in (source, source_boot):
        opts = run("findmnt", "-n", "-o", "OPTIONS", "--mountpoint", str(path)).split(",")
        if "ro" not in opts:
            raise ValueError("source must be mounted read-only")
    for path in paths:
        if not os.path.ismount(path):
            raise ValueError("expected distinct mounts")
    for path in (source, destination):
        if run("findmnt", "-n", "-o", "FSTYPE", "--mountpoint", str(path)) != "btrfs":
            raise ValueError("expected Btrfs source and destination")
        if run("findmnt", "-n", "-o", "FSROOT", "--mountpoint", str(path)) != "/":
            raise ValueError("expected top-level Btrfs mount")
    for path in (destination, dest_boot):
        opts = run("findmnt", "-n", "-o", "OPTIONS", "--mountpoint", str(path)).split(",")
        if "rw" not in opts:
            raise ValueError("destination must be writable")
    src_uuid = run("findmnt", "-n", "-o", "UUID", "--mountpoint", str(source))
    dst_uuid = run("findmnt", "-n", "-o", "UUID", "--mountpoint", str(destination))
    if not src_uuid or not dst_uuid or src_uuid == dst_uuid:
        raise ValueError("source/destination UUID collision")
    if not (source / "@/var/lib/opiarch/setup-complete").is_file():
        raise ValueError("source setup incomplete")
    # Do not silently flatten nested snapshots/subvolumes. Explicitly refuse
    # until recursive Btrfs snapshot transfer is supported.
    listed = run("btrfs", "subvolume", "list", "-o", str(source)).splitlines()
    actual = {line.split(" path ", 1)[1] for line in listed if " path " in line}
    if actual != set(VOLUMES):
        raise ValueError("unexpected/nested source subvolumes; manual migration required")
    for volume in VOLUMES:
        s, d = source / volume, destination / volume
        if not s.is_dir() or s.is_symlink() or not d.is_dir() or d.is_symlink() or any(d.iterdir()):
            raise ValueError("missing source or nonempty destination subvolume")
    for volume in VOLUMES:
        s, d = source / volume, destination / volume
        extra = []
        if volume == "@":
            extra = ["--exclude=/dev/*", "--exclude=/proc/*", "--exclude=/sys/*",
                     "--exclude=/run/*", "--exclude=/tmp/*", "--exclude=/boot/*",
                     "--exclude=/home/*", "--exclude=/var/log/*", "--exclude=/var/cache/*",
                     "--exclude=/.snapshots/*"]
        subprocess.run(["rsync", "-aHAX", "--numeric-ids", "--one-file-system",
                        *extra, str(s) + "/", str(d) + "/"], check=True)
        diff = run("rsync", "-aHAXnc", "--numeric-ids", "--one-file-system",
                   "--itemize-changes", *extra, str(s) + "/", str(d) + "/")
        if diff:
            raise ValueError("copy verification failed: " + volume)
    if any(dest_boot.iterdir()):
        raise ValueError("destination boot partition not empty")
    subprocess.run(["rsync", "-rt", str(source_boot) + "/", str(dest_boot) + "/"], check=True)
    if run("rsync", "-rnc", "--itemize-changes", str(source_boot) + "/", str(dest_boot) + "/"):
        raise ValueError("boot copy verification failed")
    return src_uuid, dst_uuid
