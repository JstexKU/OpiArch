#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Install only FIX-04 frontend files. Backup live files before replacing."""
import argparse
import ast
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

FILES = {
    "config/opiarch-config.py": ("usr/bin/opiarch-config", 0o755),
    "desktop/firstboot-entry.py": ("usr/bin/opiarch-firstboot", 0o755),
    "desktop/setup-tui.py": ("usr/lib/opiarch/setup-tui.py", 0o644),
    "desktop/config-tui.py": ("usr/lib/opiarch/config-tui.py", 0o644),
    "desktop/dialogrc": ("usr/share/opiarch/dialogrc", 0o644),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(root, relative):
    path = root / relative
    for p in (path, *path.parents):
        if p == root:
            break
        if p.is_symlink():
            raise ValueError("symlink in destination: " + str(p))
    return path


def atomic(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".fix04-")
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def restore(root, backup):
    manifest = json.loads((backup / "manifest.json").read_text())
    if set(manifest) != {p for p, _ in FILES.values()}:
        raise ValueError("invalid backup manifest")
    staged = {}
    for rel, item in manifest.items():
        dest = checked(root, rel)
        if item is not None:
            data = (backup / rel).read_bytes()
            if digest(data) != item["sha256"]:
                raise ValueError("backup checksum mismatch")
            staged[rel] = (dest, data, item["mode"])
        else:
            staged[rel] = (dest, None, None)
    for dest, data, mode in staged.values():
        if data is None:
            dest.unlink(missing_ok=True)
        else:
            atomic(dest, data, mode)


def install(root, source, live):
    if not (root / "usr/lib/opiarch/firstboot-core.py").is_file() or not (root / "usr/bin/opiarch-mirrors").is_file():
        raise ValueError("FIX-03 or compatible installed OpiArch required")
    payload = {}
    for rel, (target, mode) in FILES.items():
        src = source / rel
        if src.is_symlink() or not src.is_file():
            raise ValueError("invalid source")
        data = src.read_bytes()
        if rel.endswith(".py"):
            ast.parse(data.decode("utf-8"))
        dest = checked(root, target)
        if dest.exists() and not dest.is_file():
            raise ValueError("not a regular file: " + target)
        payload[target] = (dest, data, mode)
    backup = None
    if live:
        parent = checked(root, "var/lib/opiarch/fix04-backups")
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="update-", dir=parent))
        manifest = {}
        for rel, (dest, _, _) in payload.items():
            if dest.exists():
                data = dest.read_bytes()
                mode = stat.S_IMODE(dest.stat().st_mode)
                saved = backup / rel
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(data)
                manifest[rel] = {"sha256": digest(data), "mode": mode}
            else:
                manifest[rel] = None
        atomic(backup / "manifest.json", json.dumps(manifest).encode(), 0o600)
        print("Backup:", backup, flush=True)
    try:
        for dest, data, mode in payload.values():
            atomic(dest, data, mode)
            if dest.read_bytes() != data:
                raise ValueError("readback mismatch")
    except Exception:
        if backup:
            restore(root, backup)
        raise
    print("PASS: FIX-04 frontend installed; no boot, package or network changes")
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-root", type=Path)
    parser.add_argument("--rollback", type=Path)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("root required")
    root = args.image_root.resolve() if args.image_root else Path("/")
    if args.image_root and (root == Path("/") or os.environ.get("GITHUB_ACTIONS") != "true"):
        parser.error("image mode only in CI, never /")
    if not args.image_root and not args.confirm:
        parser.error("explicit --confirm required")
    if args.rollback:
        parent = Path("/var/lib/opiarch/fix04-backups")
        backup = args.rollback.resolve()
        if args.image_root or backup.parent != parent or not backup.name.startswith("update-"):
            parser.error("invalid rollback directory")
        restore(root, backup)
        print("PASS: frontend rollback")
    else:
        install(root, Path(__file__).resolve().parents[1], not args.image_root)


if __name__ == "__main__":
    main()
