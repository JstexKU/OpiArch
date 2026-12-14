#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read-only local fingerprint comparison. No fetch, copy, upload, or license approval."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

MANIFEST = Path(__file__).with_name("ap6256-provenance.json")
NAMES = {"brcmfmac43456-sdio.bin", "brcmfmac43456-sdio.clm_blob",
         "brcmfmac43456-sdio.txt", "BCM4345C5.hcd"}


def validate(m):
    if m["schema"] != 1 or m["decision"] != "NO-GO":
        raise ValueError("review manifest must remain explicitly blocked")
    if len(m["files"]) != 4 or {f["name"] for f in m["files"]} != NAMES:
        raise ValueError("unexpected firmware inventory")
    for s in m["sources"].values():
        if not re.fullmatch(r"[a-f0-9]{40}", s["revision"]):
            raise ValueError("unpinned revision")
    for f in m["files"]:
        if f["redistribution"] != "blocked" or f["local_match"] != "unverified":
            raise ValueError("unapproved release claim")
        for c in f["candidates"]:
            if c["source"] not in m["sources"] or c["size"] <= 0 or not re.fullmatch(r"[a-f0-9]{64}", c["sha256"]):
                raise ValueError("invalid candidate")
            if not re.fullmatch(r"[a-f0-9]{40}", c["git_blob"]):
                raise ValueError("invalid blob ID")
    return m


def compare(directory, m):
    results = []
    for f in m["files"]:
        p = directory / f["name"]
        if p.is_symlink() or not p.is_file():
            results.append({"name": f["name"], "status": "missing_or_symlink", "matches": []})
            continue
        with p.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        size = p.stat().st_size
        matches = [c["source"] for c in f["candidates"]
                   if c["size"] == size and c["sha256"] == digest]
        results.append({"name": f["name"], "size": size, "sha256": digest,
                        "status": "matched" if matches else "unknown", "matches": matches})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--check-manifest", action="store_true")
    args = parser.parse_args()
    m = validate(json.loads(MANIFEST.read_text()))
    if args.check_manifest:
        print("PASS: pinned firmware evidence; public redistribution remains blocked")
        return 0
    if args.directory is None:
        parser.error("provide a firmware directory")
    result = compare(args.directory, m)
    print(json.dumps({"redistribution": "blocked", "files": result}, indent=2))
    return 0 if all(r["status"] == "matched" for r in result) else 1


if __name__ == "__main__":
    sys.exit(main())
