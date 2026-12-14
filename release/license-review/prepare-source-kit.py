#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Assemble accepted source/binary links and current staged license evidence.
No package is rebuilt, installed, or declared cleared by this operation.
"""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections import defaultdict

DELTA = {"ghostscript": "10.08.0-1.1", "ijs": "0.35-7.1",
         "gsfonts": "20200910-6.1", "libraw": "0.22.3-1.1"}
PIPEWIRE = ("alsa-card-profiles", "libpipewire", "pipewire", "pipewire-audio", "pipewire-pulse")
LABEL = re.compile(r"GPL|MPL|CDDL|EPL|GFDL|CC-BY-SA|OFL", re.I)
SAFE = re.compile(r"[A-Za-z0-9_.+@:-]+")

def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")

def fields(data):
    result = defaultdict(list)
    for line in data.decode().splitlines():
        if " = " in line and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            result[key].append(value)
    return result

def scalar(data, key):
    assert len(data[key]) == 1, key
    return data[key][0]

def inventory(data):
    rows = [line.split() for line in data.decode().splitlines()]
    result = dict(rows)
    assert len(result) == len(rows)
    return result

def source_recipe(path):
    with tarfile.open(path, "r:gz") as tf:
        matches = [m for m in tf.getmembers() if m.isfile()
                   and PurePosixPath(m.name).name == "PKGBUILD"
                   and len(PurePosixPath(m.name).parts) <= 2 and m.size <= 1048576]
        assert len(matches) == 1, path
        return tf.extractfile(matches[0]).read()

def notices(blob, dest):
    dest.write_bytes(blob)
    paths = {}
    directories = set()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        for m in tf:
            p = PurePosixPath(m.name)
            assert not p.is_absolute() and ".." not in p.parts
            assert p.parts[:3] == ("usr", "share", "licenses")
            if len(p.parts) >= 4:
                directories.add(p.parts[3])
            if m.isfile():
                assert m.name not in paths
                paths[m.name] = sha_bytes(tf.extractfile(m).read())
    return directories, paths

def receipt(name, pkg, src, expected_version, dest, verified_hash=None, archive_id=None):
    assert pkg.is_file() and src.is_file()
    if verified_hash:
        assert sha(pkg) == verified_hash[0] and sha(src) == verified_hash[1]
    meta = subprocess.check_output(["bsdtar", "-xOf", str(pkg), ".PKGINFO"])
    build = subprocess.check_output(["bsdtar", "-xOf", str(pkg), ".BUILDINFO"])
    info = fields(meta)
    assert scalar(info, "pkgname") == name
    assert scalar(info, "pkgver") == expected_version
    recipe = source_recipe(src)
    assert scalar(fields(build), "pkgbuild_sha256sum") == sha_bytes(recipe), name
    (dest / (name + ".PKGINFO")).write_bytes(meta)
    (dest / (name + ".BUILDINFO")).write_bytes(build)
    source_dest = dest / src.name
    if source_dest.exists():
        assert sha(source_dest) == sha(src)
    else:
        shutil.copyfile(src, source_dest)
    return {"name": name, "version": expected_version, "binary_sha256": sha(pkg),
            "source_archive": "accepted/" + src.name, "source_sha256": sha(src),
            "recipe_sha256": sha_bytes(recipe), "source_artifact": archive_id,
            "source_pair_verified": True, "redistribution_review_complete": False}

def main():
    pinned, out = map(Path, sys.argv[1:])
    out.mkdir()
    accepted = out / "accepted"
    accepted.mkdir()
    with zipfile.ZipFile(pinned / "register.zip") as z:
        rows = json.loads(z.read("final-package-register.json"))
    with zipfile.ZipFile(pinned / "base.zip") as z:
        base = inventory(z.read("stage-output/packages.txt"))
        b_notice = z.read("stage-output/installed-license-notices.tar.gz")
    with zipfile.ZipFile(pinned / "integration.zip") as z:
        status = json.loads(z.read("integration-output/STATUS.json"))
        assert status["exact_delta"] == DELTA and status["runtime_smoke_passed"] and status["boot_unchanged"]
        assert not status["release_approved"] and not status["libxml2_candidate_installed"]
        before = inventory(z.read("integration-output/packages-before.txt"))
        touch = inventory(z.read("integration-output/packages-after.txt"))
        t_notice = z.read("integration-output/installed-license-notices.tar.gz")
    assert touch == before | DELTA
    assert len(base) == 224 and len(touch) == 672
    assert not set(DELTA) & base.keys()
    assert base["libxml2"] == touch["libxml2"] == "2.15.4-1"
    assert {p["name"]: p["version"] for p in rows if "base" in p["variants"]} == base
    assert {p["name"]: p["version"] for p in rows if "touch" in p["variants"]} == before
    bdirs, bfiles = notices(b_notice, out / "base-installed-license-notices.tar.gz")
    tdirs, tfiles = notices(t_notice, out / "touch-installed-license-notices.tar.gz")
    whence = "usr/share/licenses/linux-firmware-whence/WHENCE"
    assert bfiles[whence] == tfiles[whence]
    fw = {k: v for k, v in bfiles.items() if k.startswith("usr/share/licenses/linux-firmware-")}
    assert fw == {k: v for k, v in tfiles.items() if k.startswith("usr/share/licenses/linux-firmware-")}
    write(out / "firmware-notices.json", {"version": base["linux-firmware-whence"],
          "whence_sha256": bfiles[whence], "notice_files": fw,
          "exact_staged_notices_retained": True, "redistribution_review_complete": False})
    for variant, inv in (("base", base), ("touch", touch)):
        (out / (variant + "-packages.txt")).write_text("".join(f"{n} {v}\n" for n, v in sorted(inv.items())))
    receipts = []
    for name, version in DELTA.items():
        rdir = pinned / name / "result"
        review = pinned / "review" / name
        s = json.loads((review / "STATUS.json").read_text())
        assert s["name"] == name and s["version"] == version and s["build_artifact_verified"]
        assert s["recipe_matches_buildinfo"] and s["metadata_check_passed"]
        assert not s["release_approved"]
        pkg, = rdir.glob(name + "-*.pkg.tar.zst")
        src, = rdir.glob(name + "-*.src.tar.gz")
        hashes = {Path(line.split(maxsplit=1)[1]).name: line.split()[0]
                  for line in (review / "accepted-files.sha256").read_text().splitlines()}
        ids = {"ghostscript": 16785112136, "ijs": 16785021481,
               "gsfonts": 16784737111, "libraw": 16786365078}
        receipts.append(receipt(name, pkg, src, version, accepted,
                       (hashes[pkg.name], hashes[src.name]), ids[name]))
    for name in ("wget", *PIPEWIRE):
        version = "1.25.0-6.1" if name == "wget" else "1:1.6.12-1.1"
        filename = name + "-" + version.replace(":", "-") + "-aarch64.pkg.tar.zst"
        pkg = pinned / "verified" / filename
        src = pinned / "verified" / ("wget-1.25.0-6.1.src.tar.gz" if name == "wget"
                                      else "pipewire-1-1.6.12-1.1.src.tar.gz")
        staged = pinned / "stage-inputs" / "engineering-packages" / "third-party" / filename
        assert sha(pkg) == sha(staged)
        receipts.append(receipt(name, pkg, src, version, accepted, archive_id=16766504815))
    covered = {r["name"]: r for r in receipts}
    assert len(covered) == 10
    groups = defaultdict(list)
    for row in rows:
        name = row["name"]
        row["version"] = DELTA.get(name, row["version"])
        assert all(SAFE.fullmatch(row[k]) for k in ("name", "base", "version", "arch"))
        dirs = bdirs if "base" in row["variants"] else tdirs
        row["notice_directories"] = sorted(dirs & {name, row["base"]})
        row["source_archive"] = covered.get(name)
        row["source_review"] = "VERIFIED_NEW_SOURCE_PAIR_REVIEW_PENDING" if name in covered else "PENDING"
        row["notice_review"] = "PENDING"
        row["redistribution_approved"] = False
        if name in covered:
            assert covered[name]["version"] == row["version"]
        # OpiArch package sources have their own pinned source kit. Do not
        # replace them with Arch sourceballs. Firmware has a separate notice
        # track; its source and redistribution review is not marked complete.
        if name in covered or name.startswith("opiarch-") or name in ("linux-opiarch", "uboot-opiarch") or row["base"] == "linux-firmware":
            continue
        if any(LABEL.search(x) for x in row["licenses"]):
            groups[(row["base"], row["version"])].append(name)
    # Group split packages by package base and version; Base first.
    by_name = {r["name"]: r for r in rows}
    plan = [{"base": b, "version": v, "packages": sorted(names),
             "base_priority": any("base" in by_name[n]["variants"] for n in names)}
            for (b, v), names in sorted(groups.items())]
    plan.sort(key=lambda x: (not x["base_priority"], x["base"], x["version"]))
    write(out / "package-register.json", rows)
    write(out / "accepted-source-receipts.json", receipts)
    write(out / "source-acquisition-plan.json", plan)
    write(out / "STATUS.json", {"base_packages": len(base), "touch_packages": len(touch),
          "verified_new_source_pairs": len(receipts), "new_source_archives": len(list(accepted.glob("*.src.tar.gz"))),
          "remaining_source_groups": len(plan), "firmware_notices_retained": len(fw),
          "security_review_complete": False, "source_review_complete": False, "release_approved": False})
    print((out / "STATUS.json").read_text())

if __name__ == "__main__":
    main()
