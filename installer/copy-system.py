#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Offline copy engine. Only the CI harness may call it until physical acceptance."""
import os
import re
from pathlib import Path
import subprocess

VOLUMES = ("@", "@home", "@log", "@cache", "@snapshots")


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def copy_system(source, destination, source_boot, dest_boot, *, configured=True):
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
    verify_input(source, configured)
    # Do not silently flatten nested snapshots/subvolumes.
    listed = run("btrfs", "subvolume", "list", "-o", str(source)).splitlines()
    actual = {line.split(" path ", 1)[1] for line in listed if " path " in line}
    unknown = actual - set(VOLUMES)
    if not set(VOLUMES) <= actual or any(
            not (name.startswith("@snapshots/") or re.fullmatch(r"@opiarch-restore-[0-9a-f]{24}", name))
            for name in unknown):
        raise ValueError("unexpected/nested source subvolumes; manual migration required")
    copy_payload(source, destination, source_boot, dest_boot)
    return src_uuid, dst_uuid


def verify_input(source, configured):
    if (source / "@/var/lib/opiarch/setup-complete").is_file() != configured:
        raise ValueError("input does not match the clean/configured scenario")
    # Refuse known private signing-key locations on a supposedly portable source.
    keyrings = [source / "@/root/.gnupg", *(p / ".gnupg" for p in (source / "@home").iterdir()
                                           if p.is_dir() and not p.is_symlink())]
    for keyring in keyrings:
        secret = keyring / "private-keys-v1.d"
        legacy = keyring / "secring.gpg"
        if (keyring.is_symlink() or secret.is_symlink() or legacy.is_symlink() or legacy.exists()
                or secret.exists() and (not secret.is_dir() or any(secret.iterdir()))):
            raise ValueError("source contains a user OpenPGP private-key store")


def verify_copy(command, volume, *options):
    diff = command("rsync", "--info=nonreg0", "--itemize-changes", *options)
    if diff:
        lines = diff.splitlines()
        sample = "\n".join(line[:160] for line in lines[:5])
        omitted = f"\n({len(lines) - 5} more differences)" if len(lines) > 5 else ""
        raise ValueError(f"copy verification failed: {volume}\n{sample}{omitted}")


def copy_payload(source, destination, source_boot, dest_boot, *, command=run):
    source, destination, source_boot, dest_boot = map(Path, (source, destination, source_boot, dest_boot))
    for volume in VOLUMES:
        s, d = source / volume, destination / volume
        if not s.is_dir() or s.is_symlink() or not d.is_dir() or d.is_symlink() or any(d.iterdir()):
            raise ValueError("missing source or nonempty destination subvolume")
    for volume in VOLUMES:
        if volume == "@snapshots":
            continue
        s, d = source / volume, destination / volume
        extra = []
        if volume == "@":
            extra = ["--exclude=/dev/*", "--exclude=/proc/*", "--exclude=/sys/*",
                     "--exclude=/run/*", "--exclude=/tmp/*", "--exclude=/boot/*",
                     "--exclude=/home/*", "--exclude=/var/log/*", "--exclude=/var/cache/*",
                     "--exclude=/.snapshots/*"]
        options = ["-aHAX", "--no-devices", "--no-specials", "--numeric-ids", "--one-file-system",
                   *extra, str(s) + "/", str(d) + "/"]
        command("rsync", "--info=nonreg0", *options)
        verify_copy(command, volume, "-nc", "--delete", *options)
    if any(dest_boot.iterdir()):
        raise ValueError("destination boot partition not empty")
    options = ["--exclude=/opiarch-recovery/", "--exclude=/opiarch-nvme/", "--exclude=/extlinux/extlinux.opiarch.previous",
               "--exclude=/extlinux/extlinux.before-edid"]
    command("rsync", "-rt", *options, str(source_boot) + "/", str(dest_boot) + "/")
    verify_copy(command, "boot", "-rnc", "--delete", *options, str(source_boot) + "/", str(dest_boot) + "/")
