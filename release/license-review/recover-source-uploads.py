#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Recover only archives from failed uploads, with hashes recorded by original CI."""
import importlib.util
import json
import hashlib
from pathlib import Path
import re
import sys
from urllib.parse import quote

spec = importlib.util.spec_from_file_location("acquire", Path(__file__).with_name("acquire-sourceballs.py"))
acquire = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acquire)

def main():
    plan, evidence, output = map(Path, sys.argv[1:4])
    shard = int(sys.argv[4])
    assert shard in (4, 5)
    data, = [r for r in json.loads(evidence.read_text()) if r["shard"] == shard]
    expected = json.loads(plan.read_text())[shard::6]
    assert len(expected) == len(data["results"]) == 56
    output.mkdir()
    for row, prior in zip(expected, data["results"]):
        assert all(prior[k] == v for k,v in row.items())
        assert not prior["corresponding_arm_source_proven"]
        if prior["status"] == "NOT_INDEXED":
            continue
        assert prior["status"] == "ARCH_SOURCEBALL_OBTAINED_REVIEW_REQUIRED"
        original = prior["filename"]
        assert acquire.SAFE.fullmatch(original)
        assert original.endswith(".src.tar.gz")
        assert prior["url"] in [m + quote(original, safe=".+-") for m in acquire.MIRRORS]
        assert re.fullmatch(r"[a-f0-9]{64}", prior["sha256"])
        assert 0 < prior["bytes"] <= acquire.MAX_ONE
        dest = output / original.replace(":", "_epoch_")
        assert not dest.exists()
        if not acquire.curl(prior["url"], dest, prior["bytes"]):
            raise RuntimeError("Previously observed archive unavailable: " + original)
        with dest.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        assert digest == prior["sha256"] and dest.stat().st_size == prior["bytes"]
        detail = acquire.inspect(dest, row["base"], row["version"])
        assert all(prior[k] == v for k,v in detail.items())
        prior.update(filename=dest.name, original_filename=original)
        print("Recovered exact archive:", dest.name, digest, flush=True)
    (output / "RESULTS.json").write_text(json.dumps(data, indent=2) + "\n")

if __name__ == "__main__":
    main()
