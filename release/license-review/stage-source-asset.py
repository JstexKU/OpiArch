#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Verify candidate bytes for private release staging; never upload or approve.
Usage: stage-source-asset.py catalogue.json BASE VERSION artifact.zip output-dir
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import zipfile

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def main():
    catalog, base, version, archive, out = sys.argv[1:]
    data = json.loads(Path(catalog).read_text())
    row, = [r for r in data["sources"] if r["base"] == base and r["version"] == version]
    archive, out = Path(archive), Path(out)
    assert sha(archive) == row["artifact"]["sha256"]
    member = PurePosixPath(row["artifact_member"])
    assert not member.is_absolute() and ".." not in member.parts
    name = row["release_asset_name"]
    assert re.fullmatch(r"[A-Za-z0-9_.+@-]+\.src\.tar\.gz", name)
    assert 0 < row["bytes"] < 2 * 1024**3
    out.mkdir(exist_ok=True, parents=True)
    dest = out / name
    assert not dest.exists()
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp = Path(temp) / name
        with zipfile.ZipFile(archive) as z:
            assert z.namelist().count(str(member)) == 1
            assert z.getinfo(str(member)).file_size == row["bytes"]
            with z.open(str(member)) as source, tmp.open("wb") as target:
                shutil.copyfileobj(source, target)
        assert sha(tmp) == row["sha256"]
        tmp.rename(dest)
    print(f"Private staging only: {row['sha256']}  {dest.name}")

if __name__ == "__main__":
    main()
