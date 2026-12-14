#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check the exact packages used in the official main release job."""
import json
import os
from pathlib import Path
import re
import shutil
import sys

from channels import regular, sha, write_json
from generations import TYPES, package_filename, package_metadata, verify_package

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(regular(path).read_text())


def digest(value):
    value = value.removeprefix("sha256:")
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError(f"Invalid digest: {value}")
    return value


def artifact(prefix, run, commit):
    aid = int(os.environ[f"{prefix}_ID"])
    if aid <= 0:
        raise ValueError("Invalid artifact ID")
    return {"artifact_id": aid, "run_id": run, "commit": commit,
            "zip_sha256": digest(os.environ[f"{prefix}_DIGEST"])}


def manifest(path):
    rows = {}
    for line in regular(path).read_text().splitlines():
        checksum, name = line.split(maxsplit=1)
        if name in rows:
            raise ValueError(f"Duplicate checksum in {path}: {name}")
        rows[name] = digest(checksum)
    return rows


def prepare(evidence, testing, compact, sources, output):
    contract = read(ROOT / "release/alpha-inputs.json")
    freeze = read(ROOT / "installer/alpha-freeze.json")
    inputs = read(ROOT / "release/official-alpha-inputs.json")
    commit, run = os.environ["GITHUB_SHA"], int(os.environ["GITHUB_RUN_ID"])
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or run <= 0 or any(contract["gates"].values()):
        raise ValueError("Invalid official build identity")
    testing_artifact = artifact("TESTING", run, commit)
    compact_artifact = artifact("COMPACT", run, commit)
    sources_artifact = artifact("SOURCES", run, commit)
    reused = inputs["boot"]["packages"] | inputs["hooks"]["packages"]
    expected = TYPES.keys() - {"opiarch-firmware-ap6256"}
    newer = expected - {"linux-opiarch", "uboot-opiarch", "opiarch-kernel-hooks"}
    management = inputs["management"]
    reused |= management["packages"]
    rows, package_files = {}, {}
    testing_sums = manifest(testing / "SHA256SUMS")
    for package in sorted(testing.glob("*.pkg.tar.zst")):
        meta = package_metadata(package)
        name, = meta["pkgname"]
        if name not in expected or name in rows:
            raise ValueError(f"Unexpected testing package: {name}")
        checksum = sha(package)
        if testing_sums.get(package.name) != checksum or (name not in newer and reused.get(package.name) != checksum):
            raise ValueError(f"Unexpected package bytes: {package.name}")
        row = {"version": freeze["packages"][name], "arch": meta["arch"][0],
               "sha256": checksum, "source_commit": commit, "ci_run_id": str(run),
               "artifact_id": str(testing_artifact["artifact_id"]),
               "artifact_sha256": testing_artifact["zip_sha256"],
               "depends": sorted(meta.get("depend", [])), "type": TYPES[name],
               "private": False, "reboot": name == "linux-opiarch", "kernel_abi": None,
               "technical_acceptance": "ci", "physical_acceptance": "pending", "changelog": ""}
        if name == "opiarch-management":
            if management["packages"].get(package.name) != checksum:
                raise ValueError("Management differs from the accepted ARM64 build")
            row["original_artifact"] = {key: management[key] for key in ("artifact", "run", "commit", "zip_sha256")}
        if name not in newer:
            for origin in ("boot", "hooks"):
                if package.name in inputs[origin]["packages"]:
                    row["original_artifact"] = {key: inputs[origin][key] for key in ("artifact", "run", "commit", "zip_sha256")}
        if package.name != package_filename(name, row):
            raise ValueError(f"Package filename mismatch: {package.name}")
        verify_package(name, row, package, "testing")
        rows[name], package_files[name] = row, package.name
    if rows.keys() != expected or set(testing_sums) != set(package_files.values()):
        raise ValueError("The testing set must contain all six exact packages")
    update = read(compact / "build.json")
    if update["source_commit"] != commit or set(update["packages"]) != {"opiarch-management", "opiarch-control-center"}:
        raise ValueError("Unexpected compact update receipt")
    for name, row in update["packages"].items():
        if row["sha256"] != rows[name]["sha256"] or row["filename"] != package_files[name]:
            raise ValueError(f"Compact package differs from the testing package: {name}")
        if sha(compact / row["filename"]) != row["sha256"]:
            raise ValueError(f"Compact archive bytes differ: {name}")
    images = []
    package_hashes = {package_files[name]: rows[name]["sha256"] for name in newer}
    third_party_hashes = None
    third_party_names = {"third-party/wget-1.25.0-6.1-aarch64.pkg.tar.zst"} | {
        f"third-party/{name}-1-1.6.12-1.1-aarch64.pkg.tar.zst" for name in
        ("alsa-card-profiles", "libpipewire", "pipewire", "pipewire-audio", "pipewire-pulse")}
    extra_versions = {"libnewt": "0.52.25-2.1", "ghostscript": "10.08.0-1.1",
                      "ijs": "0.35-7.1", "gsfonts": "20200910-6.1", "libraw": "0.22.3-1.1"}
    third_party_names |= {f"third-party/{name}-{version}-{'any' if name == 'gsfonts' else 'aarch64'}.pkg.tar.zst"
                          for name, version in extra_versions.items()}
    for variant in ("base", "touch"):
        folder = evidence / f"official-image-receipt-{variant}"
        receipt = read(folder / "receipt.json")
        image = read(folder / "candidate-build.json")
        if (receipt["variant"], receipt["commit"], receipt["run_id"]) != (variant, commit, run):
            raise ValueError(f"Unexpected image receipt: {variant}")
        if (image["variant"], image["source_commit"], image["visibility"]) != (variant, commit, "public"):
            raise ValueError(f"Unexpected image build: {variant}")
        supplied = manifest(folder / "engineering-packages.sha256")
        if {name: value for name, value in supplied.items() if name.endswith(".pkg.tar.zst") and "/" not in name} != package_hashes:
            raise ValueError(f"Image package inputs differ from testing: {variant}")
        third = {name: value for name, value in supplied.items() if "/" in name and name.endswith(".pkg.tar.zst")}
        if set(third) != third_party_names or (third_party_hashes is not None and third != third_party_hashes):
            raise ValueError(f"Image third-party package inputs differ: {variant}")
        third_party_hashes = third
        if image.get("kernel_policy") != "official-alpha":
            raise ValueError(f"Image kernel policy differs: {variant}")
        inventory = {row["name"]: row["version"] for row in read(folder / "inventory-audit.json")["packages"]}
        if {"linux-aarch64", "libfdk-aac"} & inventory.keys():
            raise ValueError(f"Forbidden package in image: {variant}")
        if inventory.get("wget") != "1.25.0-6.1":
            raise ValueError(f"Incorrect Wget version: {variant}")
        for name in ("alsa-card-profiles", "libpipewire", "pipewire", "pipewire-audio", "pipewire-pulse"):
            if (variant == "touch" or name in inventory) and inventory.get(name) != "1:1.6.12-1.1":
                raise ValueError(f"Incorrect PipeWire version: {variant}: {name}")
        if inventory.get("libxml2") != "2.15.4-1" or inventory.get("libnewt") != extra_versions["libnewt"]:
            raise ValueError(f"Incorrect baseline library version: {variant}")
        for name in extra_versions.keys() - {"libnewt"}:
            if (variant == "touch" and inventory.get(name) != extra_versions[name]) or (variant == "base" and name in inventory):
                raise ValueError(f"Incorrect Touch replacement: {variant}: {name}")
        receipt["image_sha256"] = digest(receipt["image_sha256"])
        receipt["zip_sha256"] = digest(receipt["zip_sha256"])
        images.append(receipt)
    source_file = regular(sources / "opiarch-alpha.1-opiarch-sources.tar.zst")
    sources_artifact.update(filename=source_file.name, sha256=sha(source_file))
    output.mkdir()
    shutil.copytree(evidence, output / "image-evidence")
    for filename in ("RELEASE_NOTES.md", "RELEASE_NOTES.ru.md", "release/alpha-publication.md",
                     "release/alpha-source-notices.md", "release/official-alpha-inputs.json"):
        shutil.copyfile(ROOT / filename, output / Path(filename).name)
    write_json(output / "catalog.json", {"schema": 1, "packages": rows})
    write_json(output / "release-inputs.json", contract | {
        "accepted_candidate": {"commit": commit, "run": run}, "images": images,
        "testing": testing_artifact, "compact_update": compact_artifact, "source_materials": sources_artifact})
    binary_sums = {row["sha256"]: package_files[name] for name, row in rows.items()}
    for image in images:
        binary_sums[image["image_sha256"]] = f'opiarch-{image["variant"]}-aarch64.img.zst'
    binary_sums[sources_artifact["sha256"]] = source_file.name
    (output / "SHA256SUMS").write_text("".join(f"{h}  {name}\n" for h, name in sorted(binary_sums.items(), key=lambda item: item[1])))
    zip_rows = [(f'{image["variant"]}.zip', image) for image in images]
    zip_rows += [("testing.zip", testing_artifact), ("compact.zip", compact_artifact), ("sources.zip", sources_artifact)]
    (output / "ARTIFACT-SHA256SUMS").write_text("".join(f'{row["zip_sha256"]}  {name}\n' for name, row in zip_rows))


if __name__ == "__main__":
    prepare(*(Path(value) for value in sys.argv[1:]))
