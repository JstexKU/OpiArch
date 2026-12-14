#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Create an exact inventory/receipt review plan; no source or release approval."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import zipfile
from collections import Counter, defaultdict

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "source-receipts/acceptance-pins.json").read_text())
def sha(data):
    return hashlib.sha256(data).hexdigest()
def pin(root, label):
    path = root / (label + ".zip")
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == PINS[label]["sha256"]
    z = zipfile.ZipFile(path)
    assert len(z.namelist()) == len(set(z.namelist()))
    return z
def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
def fields(data):
    return dict(line.split(" = ", 1) for line in data.decode().splitlines()
                if " = " in line and not line.startswith("#"))
def notice_index(data):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        for member in t:
            p = PurePosixPath(member.name)
            assert not p.is_absolute() and ".." not in p.parts
            assert p.parts[:3] == ("usr", "share", "licenses")
            if member.isfile():
                files[member.name] = sha(t.extractfile(member).read())
    return files
def source_recipe(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        m, = [m for m in t if m.isfile() and PurePosixPath(m.name).name == "PKGBUILD"
              and len(PurePosixPath(m.name).parts) <= 2]
        return t.extractfile(m).read()

def main():
    root, out = map(Path, sys.argv[1:])
    out.mkdir()
    with pin(root, "catalogue") as z:
        cat = json.loads(z.read("catalogue.json"))
    with pin(root, "kit") as z:
        reg = json.loads(z.read("package-register.json"))
        plan = json.loads(z.read("source-acquisition-plan.json"))
        pairs = json.loads(z.read("accepted-source-receipts.json"))
        inventory = {v: dict(line.split() for line in z.read(v+"-packages.txt").decode().splitlines())
                     for v in ("base","touch")}
        notices = {v: notice_index(z.read(v+"-installed-license-notices.tar.gz")) for v in inventory}
        fw = json.loads(z.read("firmware-notices.json"))
        # Verify the retained source bytes and recipe of the ten accepted pairs.
        for row in pairs:
            data = z.read(row["source_archive"])
            assert sha(data) == row["source_sha256"]
            assert sha(source_recipe(data)) == row["recipe_sha256"]
    assert len(reg) == 672 and len(inventory["base"]) == 224 and len(inventory["touch"]) == 672
    assert len({r["name"] for r in reg}) == 672
    for v, inv in inventory.items():
        assert inv == {r["name"]: r["version"] for r in reg if v in r["variants"]}
    assert len(pairs) == 10 and len(cat["sources"]) == 335 and len(cat["outstanding"]) == 1
    assert cat["outstanding"][0]["base"] == "libnewt"
    assert cat["accepted_source_kit"]["sha256"] == PINS["kit"]["sha256"]
    identity = lambda r: (r["base"], r["version"], tuple(r["packages"]))
    assert {identity(r) for r in cat["sources"] + cat["outstanding"]} == {identity(r) for r in plan}
    assert len(plan) == 336
    assert not cat["release_approved"]
    with pin(root,"newt") as z:
        status = json.loads(z.read("result/STATUS.json"))
        assert all(status[x] for x in ("build_passed","source_pair_verified","metadata_check_passed",
                    "exported_symbols_retained","original_files_retained","runtime_smoke_passed","notice_files_retained"))
        assert not status["runtime_integration_verified"] and not status["release_approved"]
        newt_source = z.read("result/libnewt-0.52.25-2.1.src.tar.gz")
        newt_binary = z.read("result/libnewt-0.52.25-2.1-aarch64.pkg.tar.zst")
        build = fields(z.read("result/BUILDINFO"))
        assert sha(source_recipe(newt_source)) == build["pkgbuild_sha256sum"]
        assert z.read("result/missing-files.txt") == z.read("result/missing-symbols.txt") == b""
        newt = {"name":"libnewt","old_version":"0.52.25-2","version":"0.52.25-2.1",
                "source_sha256":sha(newt_source),"binary_sha256":sha(newt_binary),
                "recipe_sha256":build["pkgbuild_sha256sum"],"artifact":PINS["newt"],
                "artifact_member":"result/libnewt-0.52.25-2.1.src.tar.gz",
                "source_pair_verified":True,"runtime_integration_verified":False}
    by_name = {r["name"]:r for r in reg}
    group_by_package = {}
    for r in cat["sources"]:
        for name in r["packages"]:
            assert name not in group_by_package
            assert (by_name[name]["base"],by_name[name]["version"]) == (r["base"],r["version"])
            group_by_package[name] = r
    pair_by_name = {r["name"]:r for r in pairs}
    # Labels are triage signals, not licensing conclusions. Preserve every
    # original label and every actual notice path for later obligation review.
    classifications = Counter()
    review = []
    for row in reg:
        name = row["name"]
        labels = row["licenses"]
        if name == "libnewt":
            track = "REPLACEMENT_SOURCE_PAIR_PENDING_INTEGRATION"
        elif name in pair_by_name:
            track = "EXISTING_VERIFIED_SOURCE_PAIR"
        elif name in group_by_package:
            track = "SOURCE_CANDIDATE_ARM_COMPARISON_REQUIRED"
        elif name.startswith("opiarch-") or name in ("linux-opiarch","uboot-opiarch"):
            track = "OPIARCH_SEPARATE_SOURCE_TRACK"
        elif row["base"] == "linux-firmware":
            track = "FIRMWARE_SEPARATE_NOTICE_TRACK"
        else:
            track = "OTHER_LICENSE_OBLIGATION_REVIEW"
        paths = {}
        for variant in row["variants"]:
            paths[variant] = [p for p in notices[variant] if PurePosixPath(p).parts[3:4]
                              and PurePosixPath(p).parts[3] in (name,row["base"])]
        review.append({**row,"review_track":track,"notice_paths":paths,
                       "licence_labels":labels,"redistribution_approved":False})
        classifications[track] += 1
    # Assign complete artifact groups greedily, each artifact fetched once.
    groups = defaultdict(list)
    for row in cat["sources"]:
        groups[row["artifact"]["id"]].append(row)
    shards = [{"shard":i,"artifact_bytes":0,"groups":[]} for i in range(10)]
    for entries in sorted(groups.values(), key=lambda v:v[0]["artifact"]["size"],reverse=True):
        sh = min(shards,key=lambda v:v["artifact_bytes"])
        artifact = entries[0]["artifact"]
        assert all(r["artifact"] == artifact for r in entries)
        assert re.fullmatch("[0-9a-f]{64}",artifact["sha256"])
        sh["artifact_bytes"] += artifact["size"]
        sh["groups"].append({"artifact":artifact,"sources":[{**r,"package_rows":[by_name[n] for n in r["packages"]]} for r in entries]})
    assert sum(len(g["sources"]) for s in shards for g in s["groups"]) == 335
    for s in shards:
        write(out / f"shard-{s['shard']}.json",s)
    write(out/"package-obligation-register.json",review)
    write(out/"newt-replacement.json",newt)
    write(out/"catalogue.json",cat)
    write(out/"verified-pairs.json",pairs)
    write(out/"notice-inventory.json",notices)
    write(out/"firmware-notices.json",fw)
    write(out/"STATUS.json",{"package_count":len(reg),"base":224,"touch":672,
            "candidate_archives":335,"verified_existing_pairs":10,"newt_candidate_pairs":1,
            "tracks":dict(classifications),"release_approved":False,"source_review_complete":False})
    print((out/"STATUS.json").read_text())
if __name__ == "__main__":
    main()
