#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Bind a successful Actions artifact and exact Git commit to a package catalog."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from channels import regular, sha, write_json
from generations import PRIVATE, TYPES, package_filename, package_metadata, verify_package

REPO = "repos/JstexKU/OpiArch/actions"


def gh(path):
    return json.loads(subprocess.check_output(["gh", "api", f"{REPO}/{path}"], text=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("commit")
    parser.add_argument("run")
    parser.add_argument("artifact")
    parser.add_argument("output", type=Path)
    parser.add_argument("--package", action="append", required=True, choices=sorted(TYPES.keys() - {PRIVATE}))
    args = parser.parse_args()
    if (not re.fullmatch(r"[0-9a-f]{40}", args.commit)
            or not all(re.fullmatch(r"[1-9][0-9]*", value) for value in (args.run, args.artifact))
            or sha(regular(args.zip)) != args.sha256):
        raise ValueError("Artifact archive digest or provenance is invalid")
    artifact = gh(f"artifacts/{args.artifact}")
    run = gh(f"runs/{args.run}")
    if (artifact.get("digest") != "sha256:" + args.sha256 or artifact.get("expired")
            or str(artifact["workflow_run"]["id"]) != args.run
            or artifact["workflow_run"]["head_sha"] != args.commit
            or run["head_sha"] != args.commit or run["conclusion"] != "success"):
        raise ValueError("Artifact is not from the specified successful run and commit")
    with ZipFile(args.zip) as source, tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        target = Path(temp)
        rows = {}
        for member in source.infolist():
            file = Path(member.filename).name
            name = next((name for name in sorted(args.package, key=len, reverse=True)
                         if file.startswith(name + "-") and file.endswith(".pkg.tar.zst")), None)
            if name is None:
                continue
            if name in rows or not 1 <= member.file_size < 2 * 1024**3:
                raise ValueError(f"Duplicate or invalid archive for {name}")
            package = target / file
            with source.open(member) as original, package.open("xb") as output:
                shutil.copyfileobj(original, output)
            meta = package_metadata(package)
            row = {"version": meta["pkgver"][0], "arch": meta["arch"][0],
                   "sha256": sha(package), "source_commit": args.commit, "ci_run_id": args.run,
                   "artifact_id": args.artifact, "artifact_sha256": args.sha256,
                   "depends": sorted(meta.get("depend", [])), "type": TYPES[name],
                   "private": False, "reboot": name == "linux-opiarch", "kernel_abi": None,
                   "technical_acceptance": "ci", "physical_acceptance": "pending", "changelog": ""}
            if file != package_filename(name, row):
                raise ValueError(f"Package filename mismatch: {file}")
            verify_package(name, row, package, "testing")
            rows[name] = row
        if rows.keys() != set(args.package):
            raise ValueError("Missing selected package")
        args.output.mkdir()
        for package in target.iterdir():
            shutil.copyfile(package, args.output / package.name)
        write_json(args.output / "catalog.json", {"schema": 1, "packages": rows})


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as err:
        raise SystemExit(str(err))
