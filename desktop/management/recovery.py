# SPDX-License-Identifier: GPL-3.0-only
"""Offline recovery into an alternate Btrfs root with a non-default boot entry."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from . import snapshots as s
from .core import Error, tool


def assert_offline(top, boot):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    root, fat = s.mounted(top), s.mounted(boot)
    if (top == s.ROOT or root["fstype"] != "btrfs" or root["fsroot"] != "/" or
            fat["fstype"] != "vfat" or not root["uuid"] or not fat["uuid"]):
        s.fail("LAYOUT")
    rows = json.loads(tool("findmnt", "-J", "-l", "-o", "TARGET,UUID"))["filesystems"]
    if {r["target"] for r in rows if r["uuid"] == root["uuid"]} != {str(top)} or {
            r["target"] for r in rows if r["uuid"] == fat["uuid"]} != {str(boot)}:
        s.fail("LAYOUT")
    for volume in ("@home", "@log", "@cache", "@snapshots"):
        s.trusted(top / volume, directory=True)
        tool("btrfs", "subvolume", "show", str(top / volume))
    return {"root_uuid": root["uuid"].lower(), "boot_uuid": fat["uuid"].lower()}


def fstab_for(data, identity, old, target):
    lines = []
    expected = {**s.SEGMENTS, "/": "/" + old}
    for line in data.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            lines.append(line)
            continue
        fields = line.split()
        if len(fields) != 6:
            s.fail("LAYOUT")
        device, mount, fstype, opts, _, _ = fields
        if mount == "/boot":
            if device.lower() != "uuid=" + identity["boot_uuid"] or fstype != "vfat":
                s.fail("LAYOUT")
            lines.append(line)
            continue
        volume = expected.pop(mount, None)
        options = opts.split(",")
        spec = "subvol=" + volume.removeprefix("/") if volume else None
        if (volume is None or fstype != "btrfs" or device.lower() != "uuid=" + identity["root_uuid"] or
                [part for part in options if part.startswith(("subvol=", "subvolid="))] != [spec]):
            s.fail("LAYOUT")
        if mount == "/":
            fields[3] = ",".join(("subvol=" + target if part == spec else part) for part in options)
        lines.append(" ".join(fields))
    if expected or not any(len(line.split()) >= 2 and line.split()[1] == "/boot" for line in lines):
        s.fail("LAYOUT")
    return "\n".join(lines) + "\n"


def append_entry(config, info, target):
    ident = info["id"]
    label = "recovery-" + ident
    if re.search(rf"^LABEL {label}$", config, re.M | re.I):
        s.fail("SNAPSHOT_DATA")
    s.boot_entry(config, info | {"root_volume": "@"})
    args = info["boot_entry"]["APPEND"].split()
    args = ["rootflags=subvol=" + target if arg.startswith("rootflags=subvol=") else arg for arg in args]
    stanzas = ["", "LABEL " + label, "  MENU LABEL OpiArch recovery " + ident]
    for key in ("LINUX", "INITRD", "FDT"):
        stanzas.append(f"  {key} /opiarch-recovery/{ident}/{key.lower()}")
    stanzas.append("  APPEND " + " ".join(args))
    return config.rstrip() + "\n" + "\n".join(stanzas) + "\n"


def stage(top, boot, ident, token):
    s.require_token(token)
    identity = assert_offline(top, boot)
    base = s.store(top / "@snapshots")
    place = s.entry_dir(base, ident)
    pending = s.json_read(base / "pending.json")
    if pending.get("id") != ident:
        raise Error("STALE_PLAN")
    info = s.verify_point(place, identity)
    config_path = s.asset(boot, "extlinux/extlinux.conf")
    config = config_path.read_text()
    report = {"point": s.public_point(info), "pending": pending,
              "boot_config_sha256": s.file_digest(config_path),
              "source": info["subvolume_uuid"], "target": "@opiarch-restore-" + ident}
    actual = s.digest(report)
    if token == "0" * 64:
        return report | {"plan_token": actual}
    if token != actual:
        raise Error("STALE_PLAN")
    target = report["target"]
    target_path = top / target
    destination = boot / "opiarch-recovery" / ident
    if target_path.exists() or destination.exists() or destination.is_symlink() or target_path.is_symlink():
        s.fail("SNAPSHOT_DATA")
    new_config = append_entry(config, info, target)
    fstab = s.trusted(place / "root/etc/fstab")
    new_fstab = fstab_for(fstab.read_text(), identity, info["root_volume"], target)
    if shutil.disk_usage(boot).free < info["boot_bytes"] + 1024**2:
        s.fail("SNAPSHOT_SPACE")
    root_source = place / "root"
    destination.parent.mkdir(exist_ok=True)
    if destination.parent.is_symlink():
        s.fail("SNAPSHOT_BOOT")
    destination.mkdir()
    # Leave existing boot files and the default entry intact until all new files are verified.
    for key in ("LINUX", "INITRD", "FDT"):
        name = info["boot_entry"][key].lstrip("/")
        with s.asset(place / "boot", name).open("rb") as source, (destination / key.lower()).open("xb") as output:
            shutil.copyfileobj(source, output)
            output.flush()
            os.fsync(output.fileno())
        if s.file_digest(destination / key.lower()) != info["boot_files"][name]:
            s.fail("SNAPSHOT_BOOT")
    s.atomic(destination / "extlinux.before", config, None)
    tool("btrfs", "subvolume", "snapshot", str(root_source), str(target_path), timeout=60)
    s.trusted(target_path / "etc", directory=True)
    database = s.trusted(target_path / "var/lib/pacman", directory=True)
    lock = database / "db.lck"
    if os.path.lexists(lock):
        s.trusted(lock)
        if not s.PACMAN_LOCK_MARKER.fullmatch(lock.read_text()):
            s.fail("SNAPSHOT_DATA")
        lock.unlink()
        s.flush_directory(database)
    s.atomic(s.trusted(target_path / "etc/fstab"), new_fstab, 0o644)
    tool("btrfs", "filesystem", "sync", str(top), timeout=60)
    if s.file_digest(config_path) != report["boot_config_sha256"]:
        raise Error("STALE_PLAN")
    s.atomic(config_path, new_config, None)
    save = base / "pending.json"
    s.save(save, pending | {"staged": True, "boot_label": "recovery-" + ident, "root_volume": target})
    s.index(base)
    return report | {"staged": True, "boot_label": "recovery-" + ident}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("operation", choices=("plan", "stage"))
    parser.add_argument("--top", required=True, type=Path)
    parser.add_argument("--boot", required=True, type=Path)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    try:
        if bool(args.confirm) != (args.operation == "stage") or args.confirm == "0" * 64:
            raise Error("INVALID_ARGUMENT")
        # A global lock also serializes Recovery on its own independent root.
        with s.lock():
            for path in (args.top, args.boot):
                if not path.is_absolute() or path != path.resolve(strict=True):
                    s.fail("LAYOUT")
            data = stage(args.top, args.boot,
                         args.snapshot, args.confirm or "0" * 64)
        print(json.dumps(data, ensure_ascii=False, indent=2))
    except (Error, OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
