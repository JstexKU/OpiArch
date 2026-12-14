#!/usr/bin/python -I
# SPDX-License-Identifier: GPL-3.0-only
"""Recover data or prepare an offline OpiArch image with trusted host tools."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(PROJECT / "desktop" if (PROJECT / "desktop/management").is_dir() else PROJECT))
from management import backup
from management.core import Error


def restore_image(data, snapshot, output, medium, size, boot_mib):
    ident = backup.snapshot_id(snapshot)
    # A symlink or writable parent would let another process redirect publication.
    backup.trusted(output.parent, directory=True)
    if output.exists() or output.is_symlink() or output.suffix != ".img":
        raise ValueError("Output must be a new regular .img file")
    location = backup.destination(data, [])
    with tempfile.TemporaryDirectory(prefix="opiarch-recovered-", dir=output.parent) as temp:
        outer = Path(temp)
        with backup.repo(data, location) as handle:
            rows = {row["id"]: row for row in backup.listing(handle)}
            if ident not in rows or "complete" not in rows[ident]["tags"]:
                raise ValueError("A Complete backup with a system checkpoint is required")
            backup.invoke(handle, "restore", f"{ident}:{backup.WORK}", "--target", str(outer), "--verify")
        extracted = outer
        if any(path.is_symlink() for path in (extracted, *extracted.parents)):
            raise ValueError("Unsafe extracted checkpoint path")
        meta = extracted / "checkpoint.json"
        if meta.is_symlink() or not meta.is_file() or meta.stat().st_size > 4 * 1024**2:
            raise ValueError("Missing or invalid checkpoint manifest")
        record = json.loads(meta.read_text())
        if (record.get("schema"), record.get("profile"), record.get("root_volume")) != (1, "complete", "@"):
            raise ValueError("A standard OpiArch root checkpoint is required")
        for name in ("root", "boot", "home"):
            part = extracted / name
            if not part.is_dir() or part.is_symlink():
                raise ValueError("Missing or unsafe checkpoint component")
        if backup.boot_files(extracted / "boot") != record.get("boot_files"):
            raise ValueError("Archived boot files do not match the checkpoint")
        identity = {key: record[key] for key in ("root_uuid", "boot_uuid", "root_volume")}
        if not re.fullmatch(r"[a-f0-9-]{36}", identity["root_uuid"]):
            raise ValueError("Invalid source filesystem identity")
        tree = extracted / "tree"
        tree.mkdir(mode=0o700)
        for source, target in (("root", "@"), ("home", "@home")):
            (extracted / source).rename(tree / target)
        for volume in ("@log", "@cache", "@snapshots"):
            (tree / volume).mkdir()
        for name in ("etc/fstab", "var/lib/pacman/local", "usr/share/opiarch/uboot/u-boot-rockchip.bin"):
            path = tree / "@" / name
            if not path.exists() or path.resolve() != path:
                raise ValueError("Checkpoint is missing a trusted system path")
        command = ["/usr/bin/unshare", "--mount", "--propagation", "private", "/usr/bin/bash",
                   str(HERE / "migrate-offline-image.sh"), medium, str(extracted), str(output),
                   str(size), "--confirm-new-image", "--from-backup", "configured",
                   str(boot_mib), backup.s.file_digest(meta)]
        subprocess.run(command, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, check=True)
    return {"output": str(output), "source_snapshot": ident, "sha256": backup.s.file_digest(output),
            "physical_boot_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=backup.CONFIG)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "verify"):
        sub.add_parser(name)
    for name in ("browse", "extract", "image"):
        opts = sub.add_parser(name)
        opts.add_argument("snapshot")
        if name in {"extract", "image"}:
            opts.add_argument("output", type=Path)
        if name == "extract":
            opts.add_argument("path")
        elif name == "image":
            opts.add_argument("--medium", choices=("sd", "nvme", "emmc"), default="sd")
            opts.add_argument("--size", type=int, required=True)
            opts.add_argument("--boot-mib", choices=(512, 1024, 2048), type=int, default=1024)
            opts.add_argument("--confirm-new-image", action="store_true", required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run as administrator on the trusted recovery host")
    backup.CONFIG = args.config.absolute()
    data = backup.settings()
    if args.action == "image":
        result = restore_image(data, args.snapshot, args.output.absolute(), args.medium, args.size, args.boot_mib)
    else:
        with backup.repo(data, backup.destination(data, [])) as handle:
            if args.action == "list":
                result = backup.listing(handle)
            elif args.action == "verify":
                backup.invoke(handle, "check", "--read-data")
                result = {"integrity": "verified"}
            elif args.action == "browse":
                result = [node for node in backup.invoke(handle, "ls", "--json",
                                                           backup.snapshot_id(args.snapshot), lines=True)
                          if node.get("path")][:500]
            else:
                target = args.output.absolute()
                backup.trusted(target.parent, directory=True)
                selected = backup.archive_path(args.path)
                ident = backup.snapshot_id(args.snapshot)
                nodes = backup.invoke(handle, "ls", "--json", ident, selected, lines=True)
                if not any(n.get("path") == selected and n.get("type") in {"file", "dir"} for n in nodes):
                    raise ValueError("Choose an archived file or directory")
                target.mkdir(mode=0o700)
                try:
                    backup.extract(handle, ident, selected, target)
                except BaseException:
                    shutil.rmtree(target)
                    raise
                result = {"output": str(target), "snapshot": ident}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except (Error, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        # Never relay Restic/SSH argv, credentials or internals to the caller.
        if isinstance(exc, Error):
            sys.exit(exc.reason or exc.code)
        sys.exit("Recovery failed. Verify the archive, output path and host tools.")
