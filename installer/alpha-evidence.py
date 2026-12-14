#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Bind a verified engineering image inventory to the Alpha freeze."""
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_inventory(inventory, variant, freeze, catalog, kernel_policy):
    if kernel_policy not in freeze["kernel_policy"]:
        raise ValueError("Unknown kernel policy")
    for name, expected in freeze["packages"].items():
        if variant in catalog[name]["variants"] and inventory.get(name, {}).get("version") != expected:
            raise ValueError(f"Image version differs from freeze for {name}")
    for name, expected in freeze["historical_input_packages"].items():
        if not catalog[name]["historical_input"] or catalog[name]["variants"]:
            raise ValueError(f"Inconsistent historical input catalog: {name}")
        if name in inventory and (kernel_policy == "official-alpha" or
                variant not in catalog[name]["engineering_variants"] or
                inventory[name]["version"] != expected):
            raise ValueError(f"Historical kernel violates output policy: {name}")


def evidence(variant, commit, output, kernel_policy="engineering"):
    if variant not in {"base", "touch"} or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Invalid source identity")
    freeze_path = ROOT / "installer/alpha-freeze.json"
    freeze = read(freeze_path)
    catalog = read(ROOT / "release/alpha-catalog.json")["packages"]
    audit = read(output / "inventory-audit.json")
    if audit["blocking_findings"] or any(freeze["gates"].values()):
        raise ValueError("Audit findings or Alpha release gates are inconsistent")
    inventory = {row["name"]: row for row in audit["packages"]}
    if audit.get("kernel_policy") != kernel_policy:
        raise ValueError("Inventory audit kernel policy differs from build policy")
    verify_inventory(inventory, variant, freeze, catalog, kernel_policy)
    restic = inventory["restic"]["version"]
    if tuple(map(int, restic.split("-", 1)[0].split("."))) < (0, 20, 0):
        raise ValueError("Unsupported Restic")
    visibility = (output / "firmware-mode.txt").read_text().strip()
    if visibility == "public" and "opiarch-firmware-ap6256" in inventory:
        raise ValueError("Private package present")
    files = ("image-inputs.json", "packages.txt", "engineering-packages.sha256", "signed-inputs.sha256",
             "repository-databases.sha256", "kernel-input-provenance.json", "inventory-audit.json")
    if (output / "advisory-screen.json").is_file():
        files += ("advisory-screen.json",)
    return {"schema": 1, "version": freeze["version"], "candidate": freeze["candidate"], "variant": variant, "source_commit": commit,
            "freeze_sha256": sha(freeze_path), "visibility": visibility, "kernel_policy": kernel_policy, "gates": freeze["gates"],
            "restic": restic, "evidence": {name: sha(output / name) for name in files}}


if __name__ == "__main__":
    variant, commit, directory, *policy = sys.argv[1:]
    out = Path(directory)
    (out / "candidate-build.json").write_text(json.dumps(evidence(variant, commit, out, *(policy or ["engineering"])), indent=2) + "\n")
