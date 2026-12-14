#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Extend the accepted source catalogue with the 14 final recovery candidates."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent / "source-receipts"
PINS = json.loads((HERE / "final-pins.json").read_text())

def key(row):
    return row["base"], row["version"]

def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")

def main():
    archive, out = map(Path, sys.argv[1:])
    with archive.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == PINS["catalogue"]["sha256"]
    with zipfile.ZipFile(archive) as z:
        catalogue = json.loads(z.read("catalogue.json"))
        retry = json.loads(z.read("missing.json"))
    assert len(catalogue["sources"]) == 320
    assert retry == catalogue["outstanding"] and len(retry) == 16
    assert not catalogue["release_approved"]
    rows = json.loads((HERE / "final-results.json").read_text())
    assert [r["shard"] for r in rows] == list(range(8))
    pending = []
    entries = list(catalogue["sources"])
    for batch in rows:
        shard = batch["shard"]
        expected = retry[shard::8]
        assert len(expected) == len(batch["results"])
        for i, (row, result) in enumerate(zip(expected, batch["results"])):
            assert all(result[k] == v for k, v in row.items())
            if result["status"] == "VERSIONED_SOURCE_ARCHIVE_OBTAINED_REVIEW_REQUIRED":
                assert re.fullmatch(r"[a-f0-9]{64}", result["sha256"])
                assert 0 < result["bytes"] < 2 * 1024**3
                entries.append({**result, "artifact": PINS[f"final-{shard}"],
                    "artifact_member": f"{i:03d}-{row['base']}/{result['filename']}",
                    "release_asset_name": f"{row['base']}-{row['version'].replace(':', '_epoch_')}.src.tar.gz",
                    "catalogue_evidence": "CI_LOG_AND_ARTIFACT_METADATA", "release_approved": False})
            else:
                assert result["status"] == "SOURCE_ACQUISITION_FAILED"
                pending.append(row)
    assert len(entries) == 334 and len(pending) == 2
    assert len({key(r) for r in entries + pending}) == 336
    assert len({r["release_asset_name"] for r in entries}) == 334
    # Put the three largest jobs on distinct runners, then distribute the
    # remaining groups without changing the pinned source recipe.
    pending.sort(key=lambda r: (r["base"] not in ("gcc", "systemd", "texlive-bin"),
                               not r["base_priority"], r["base"], r["version"]))
    out.mkdir()
    catalogue.update(sources=sorted(entries, key=key), candidate_count=334, outstanding=pending)
    write(out / "catalogue.json", catalogue)
    write(out / "missing.json", pending)
    write(out / "STATUS.json", {"retained": 334, "remaining": 2, "release_approved": False})
    print((out / "STATUS.json").read_text())

if __name__ == "__main__":
    main()
