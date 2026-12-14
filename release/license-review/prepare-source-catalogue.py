#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a candidate catalogue from observed CI receipts, not legal clearance."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent / "source-receipts"
PINS = json.loads((HERE / "artifact-pins.json").read_text())
SUCCESS = "VERSIONED_SOURCE_ARCHIVE_OBTAINED_REVIEW_REQUIRED"

def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")

def load_plan(root, name, filename):
    archive = root / (name + ".zip")
    with archive.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == PINS[name]["sha256"]
    with zipfile.ZipFile(archive) as z:
        return json.loads(z.read(filename))

def key(r):
    return r["base"], r["version"]

def compare(expected, actual):
    assert len(expected) == len(actual)
    for a, b in zip(expected, actual):
        assert all(b[k] == v for k, v in a.items())

def source_entry(row, label, member):
    assert re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
    assert 0 < row["bytes"] < 2 * 1024**3
    return {**row, "artifact": PINS[label], "artifact_member": member,
            "release_asset_name": f"{row['base']}-{row['version'].replace(':', '_epoch_')}.src.tar.gz",
            "catalogue_evidence": "CI_LOG_AND_ARTIFACT_METADATA",
            "release_approved": False}

def main():
    pinned, out = map(Path, sys.argv[1:])
    plan = load_plan(pinned, "plan", "source-acquisition-plan.json")
    missing = load_plan(pinned, "missing-plan", "missing.json")
    old = json.loads((HERE / "sourceballs.json").read_text())
    versioned = sum((json.loads((HERE / f"versioned-{n}.json").read_text()) for n in range(3)), [])
    assert len(plan) == 336 and len(missing) == 306
    assert [x["shard"] for x in old] == list(range(6))
    assert [x["shard"] for x in versioned] == list(range(12))
    entries, retry, unindexed = [], [], []
    for shard in old:
        n = shard["shard"]
        compare(plan[n::6], shard["results"])
        for row, result in zip(plan[n::6], shard["results"]):
            if result["status"] == "NOT_INDEXED":
                unindexed.append(row)
            else:
                assert result["status"] == "ARCH_SOURCEBALL_OBTAINED_REVIEW_REQUIRED"
                filename = result["filename"]
                if n >= 4:
                    filename = filename.replace(":", "_epoch_")
                entries.append(source_entry(result, f"sourceball-{n}", filename))
    assert sorted(unindexed, key=key) == sorted(missing, key=key)
    for shard in versioned:
        n = shard["shard"]
        compare(missing[n::12], shard["results"])
        for i, (row, result) in enumerate(zip(missing[n::12], shard["results"])):
            if result["status"] == SUCCESS:
                entries.append(source_entry(result, f"versioned-{n}", f"{i:03d}-{row['base']}/{result['filename']}"))
            else:
                assert result["status"] in {"SOURCE_ACQUISITION_FAILED", "SOURCE_TIMEOUT", "SOURCE_SIZE_LIMIT", "RECIPE_TAG_UNAVAILABLE"}
                next_row = {**row, "prior_status": result["status"]}
                if result["status"] != "RECIPE_TAG_UNAVAILABLE":
                    for field in ("recipe_commit", "recipe_tag", "recipe_sha256"):
                        next_row["prior_" + field] = result[field]
                retry.append(next_row)
    assert len(entries) == 293 and len(retry) == 43
    assert len({key(r) for r in entries + retry}) == 336
    assert len({r["release_asset_name"] for r in entries}) == len(entries)
    retry.sort(key=lambda x: (not x["base_priority"], x["base"], x["version"]))
    out.mkdir()
    write(out / "catalogue.json", {"sources": sorted(entries, key=key),
          "accepted_source_kit": PINS["kit"], "candidate_count": len(entries),
          "outstanding": retry, "source_review_complete": False,
          "release_approved": False, "publication": "NOT_AUTHORIZED",
          "note": "Before any release, verify ZIP SHA256 and every referenced member SHA256 and complete source/notice review."})
    write(out / "missing.json", retry)
    write(out / "STATUS.json", {"retained": len(entries), "remaining": len(retry),
          "release_approved": False})
    print((out / "STATUS.json").read_text())

if __name__ == "__main__":
    main()
