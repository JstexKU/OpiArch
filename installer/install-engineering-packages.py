#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Run the signed migration inside the isolated, disposable image root."""
import importlib.util
import json
from pathlib import Path
import sys

repo = Path("/run/opiarch-source")
spec = importlib.util.spec_from_file_location("migration", repo / "scripts/migrate-management.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

variant, private = sys.argv[1:]
assert variant in {"base", "touch"} and private in {"public", "private"}
root = Path("/")
directory = root / migration.BACKUPS
expected = json.loads(migration.MANIFEST.read_text())["files"]
packages = sorted(Path("/run/opiarch-packages").glob("*.pkg.tar.zst"))
by_name = {}
pacman = migration.Pacman("/run/opiarch-build-pacman.conf", keyring="/run/opiarch-build-gnupg")
for package in packages:
    name = pacman("-Qp", package).split()[0]
    if name in by_name:
        migration.fail(f"Duplicate engineering package: {name}")
    by_name[name] = package
allowed = migration.ALLOWED | ({migration.FIRMWARE} if private == "private" else set())
if set(by_name) != allowed:
    migration.fail("Invalid engineering package bundle")

with migration.locked(root):
    directory.mkdir(mode=0o700, exist_ok=True)
    names = migration.ALLOWED if variant == "touch" else {"opiarch-management", "opiarch-branding"}
    migration.install(root, pacman, directory, [by_name[name] for name in sorted(names)],
                      expected, set(), console_only=variant == "base")
    if variant == "base":
        _, payload = migration.package_files(root, pacman, [by_name["opiarch-management"],
                                                            by_name["opiarch-control-center"]])
        obsolete = {path: item for path, item in payload.items() if not item[1] and
                    item[0] == "opiarch-control-center"}
        parked = migration.conflicts(root, pacman, obsolete, expected, set())
        if parked:
            snapshot = migration.snapshot_files(root, directory, parked)
            for path, info in parked.items():
                dest = migration.tree_path(root, path)
                if migration.file_info(dest) != info:
                    migration.fail(f"Overlay changed before cleanup: {path}")
                dest.unlink()
            migration.mark(snapshot, "completed")
    if private == "private":
        migration.install(root, pacman, directory, [by_name[migration.FIRMWARE]],
                          migration.firmware_manifest(), set(), firmware=True)
