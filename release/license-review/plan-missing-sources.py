#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Derive the outstanding acquisition plan from six previously accepted shards."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

def main():
    pinned, out = map(Path, sys.argv[1:])
    with zipfile.ZipFile(pinned / "plan.zip") as z:
        plan = json.loads(z.read("source-acquisition-plan.json"))
    assert len(plan) == 336
    found, missing = [], []
    seen = set()
    for shard in range(6):
        with zipfile.ZipFile(pinned / f"shard-{shard}.zip") as z:
            report = json.loads(z.read("RESULTS.json"))
            expected = plan[shard::6]
            assert report["shard"] == shard and report["shards"] == 6
            assert report["groups"] == len(report["results"]) == len(expected)
            assert not report["release_approved"]
            for row, result in zip(expected, report["results"]):
                assert all(result[k] == v for k, v in row.items())
                key = (row["base"], row["version"])
                assert key not in seen
                seen.add(key)
                assert not result["corresponding_arm_source_proven"]
                if result["status"] == "ARCH_SOURCEBALL_OBTAINED_REVIEW_REQUIRED":
                    with z.open(result["filename"]) as f:
                        assert hashlib.file_digest(f, "sha256").hexdigest() == result["sha256"]
                    assert z.getinfo(result["filename"]).file_size == result["bytes"]
                    found.append(row)
                else:
                    assert result["status"] == "NOT_INDEXED"
                    missing.append(row)
    assert len(found) == 30 and len(missing) == 306
    missing.sort(key=lambda row: (not row["base_priority"], row["base"], row["version"]))
    out.mkdir()
    (out / "missing.json").write_text(json.dumps(missing, indent=2) + "\n")
    (out / "STATUS.json").write_text(json.dumps({
        "retained_sourceball_candidates": len(found), "missing_groups": len(missing),
        "source_review_complete": False, "release_approved": False
    }, indent=2) + "\n")
    print((out / "STATUS.json").read_text())

if __name__ == "__main__":
    main()
