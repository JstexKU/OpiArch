# SPDX-License-Identifier: GPL-3.0-only
"""Inspect firmware package without filesystem extraction or script execution."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile

manifest = Path(__file__).with_name("ap6256-provenance.json")
tarpath, out = map(Path, sys.argv[1:])
known = json.loads(manifest.read_text())
entries = []
metadata = {}
seen = set()
with tarfile.open(tarpath, "r:") as archive:
    for m in archive:
        path = PurePosixPath(m.name)
        if path.is_absolute() or ".." in path.parts or str(path) in seen:
            raise ValueError(f"unsafe or duplicate archive path: {m.name}")
        seen.add(str(path))
        row = {"path": str(path), "size": m.size, "mode": oct(m.mode),
               "uid": m.uid, "gid": m.gid, "type": m.type.decode("ascii")}
        if m.issym() or m.islnk():
            row["target"] = m.linkname
        if m.isfile():
            if m.size > 10 * 1024 * 1024:
                raise ValueError("unexpectedly large package member")
            with archive.extractfile(m) as stream:
                data = stream.read()
            row["sha256"] = hashlib.sha256(data).hexdigest()
            if str(path) in {".PKGINFO", ".BUILDINFO", ".INSTALL", ".CHANGELOG"}:
                metadata[str(path)] = data.decode("utf-8", errors="replace")
            if path.name in {f["name"] for f in known["files"]}:
                f = next(f for f in known["files"] if f["name"] == path.name)
                row["matches"] = [c["source"] + ":" + c["path"] for c in f["candidates"]
                                  if c["sha256"] == row["sha256"] and c["size"] == m.size]
        entries.append(row)
info = metadata.get(".PKGINFO", "")
for line in ("pkgname = ap6256-firmware", "pkgver = 2020.02-10", "arch = aarch64"):
    if line not in info.splitlines():
        raise ValueError("unexpected package identity")
(out / "package-info.txt").write_text(info)
(out / "metadata.json").write_text(json.dumps(metadata, indent=2))
(out / "file-inventory.json").write_text(json.dumps(entries, indent=2))
print(info)
for row in entries:
    if row["type"] not in ("5",):
        print(json.dumps(row, ensure_ascii=True))
print("PASS: archive metadata and file fingerprints collected; no installation")
