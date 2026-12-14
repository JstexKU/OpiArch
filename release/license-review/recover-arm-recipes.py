#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Recover byte-identical ARM recipes from pinned prior evidence, without running them."""
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

def digest(data):
    return hashlib.sha256(data).hexdigest()

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL)

def variants(original):
    yield "unmodified", original
    # Only test explicit architecture declarations; no semantic inference from
    # a candidate. The signed BUILDINFO hash is the acceptance criterion.
    pattern = rb"(?m)^arch=([^\r\n]+)$"
    if len(re.findall(pattern, original)) != 1:
        return
    for names in itertools.chain(
        [("aarch64",), ("armv7h", "aarch64"), ("armv6h", "armv7h", "aarch64"),
         ("x86_64", "aarch64"), ("x86_64", "armv7h", "aarch64"),
         ("x86_64", "armv6h", "armv7h", "aarch64")],
        itertools.permutations(("armv7h", "aarch64")),
        itertools.permutations(("x86_64", "armv7h", "aarch64")),
        itertools.permutations(("x86_64", "armv6h", "armv7h", "aarch64")),
    ):
        for quote in ("", "'", '"'):
            for sep in (" ", "  "):
                replacement = ("arch=(" + sep.join(quote + n + quote for n in names) + ")").encode()
                yield replacement.decode(), re.sub(pattern, lambda m: replacement, original)

def main():
    source, alarm, output = map(Path, sys.argv[1:])
    output.mkdir()
    results = []
    for name in ("ghostscript", "ijs", "gsfonts", "libraw", "libxml2"):
        prior = source / name
        record = json.loads((prior / "result.json").read_text())
        expected = record["expected_recipe_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError("Invalid expected recipe hash")
        dest = output / name
        dest.mkdir()
        row = {"name": name, "version": record["version"], "expected_recipe_sha256": expected,
               "status": "UNRESOLVED", "source_review_complete": False}
        # First look for an exact historical ARM override, not just master.
        paths = [f"{r}/{name}/PKGBUILD" for r in ("core", "extra", "community", "alarm", "aur")]
        for path in paths:
            revisions = git(alarm, "log", "--all", "--format=%H", "--", path).decode().splitlines()
            for commit in revisions:
                try:
                    data = git(alarm, "show", f"{commit}:{path}")
                except subprocess.CalledProcessError:
                    continue
                if digest(data) == expected:
                    (dest / "PKGBUILD").write_bytes(data)
                    (dest / "recipe-tree.tar.gz").write_bytes(git(alarm, "archive", "--format=tar.gz", commit, str(Path(path).parent)))
                    row.update(status="EXACT_ARM_RECIPE", commit=commit, path=path)
                    break
            if row["status"] != "UNRESOLVED":
                break
        if row["status"] == "UNRESOLVED" and (prior / "recipe.tar.gz").is_file():
            with tarfile.open(prior / "recipe.tar.gz", "r:gz") as t:
                data = t.extractfile("PKGBUILD").read()
            if digest(data) != record["candidate_recipe_sha256"]:
                raise ValueError("Versioned recipe hash mismatch")
            for label, candidate in variants(data):
                if digest(candidate) == expected:
                    (dest / "PKGBUILD").write_bytes(candidate)
                    row.update(status="EXACT_RECIPE_BYTES", transformation=label,
                               upstream_recipe_commit=record["recipe_commit"])
                    break
        # Even an exact recipe must be reconciled with all source/build inputs.
        (dest / "result.json").write_text(json.dumps(row, indent=2) + "\n")
        print(json.dumps(row), flush=True)
        results.append(row)
    (output / "STATUS.json").write_text(json.dumps({"release_approved": False,
        "source_review_complete": False, "results": results}, indent=2) + "\n")

if __name__ == "__main__":
    main()
