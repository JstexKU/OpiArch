#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Collect actual source candidates from the accepted staged inventories.

No downloaded recipe is executed here. A matching version alone never proves
corresponding-source availability or redistribution clearance.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import quote
import zipfile

PINS = {
    "base": "25a9cd476a323b84c8f3dd5d9da95609213310bc982d7c5a059d6dcece4c378c",
    "touch": "9e776a6cd9fab8072c19c6afb5adf5ce1dcadc032dede3035c22d5a5f12f5d3c",
    "prior": "12e491ed3747d5f8e1d8830d2a10a046caf878154f0bc9d2df4c63fadfeca79c",
}
PRIORITY = ("ghostscript", "ijs", "gsfonts", "libraw", "libxml2")
SOURCE_LABEL = re.compile(r"GPL|MPL|CDDL|EPL|CC-BY-SA", re.I)
SAFE = re.compile(r"[a-zA-Z0-9_.+:-]+")
SOURCEBALL = "https://sources.archlinux.org/sources/packages/"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def pinned_zip(directory, name):
    path = directory / (name + ".zip")
    if sha(path) != PINS[name]:
        raise ValueError("Invalid pinned archive: " + name)
    archive = zipfile.ZipFile(path)
    if len(archive.namelist()) != len(set(archive.namelist())):
        raise ValueError("Duplicate ZIP member")
    return archive


def load_inventory(directory, output):
    combined = {}
    for variant in ("base", "touch"):
        with pinned_zip(directory, variant) as z:
            prefix = "stage-output/"
            data = json.loads(z.read(prefix + "source-review-inventory.json"))
            inventory = dict(line.split() for line in z.read(prefix + "packages.txt").decode().splitlines())
            if data["variant"] != variant or data["release_approved"] is not False:
                raise ValueError("Unexpected staging record")
            if len(inventory) != data["package_count"] or inventory != {p["name"]: p["version"] for p in data["packages"]}:
                raise ValueError("Inventory mismatch")
            if inventory.keys() & {"linux-aarch64", "libfdk-aac", "opiarch-firmware-ap6256"}:
                raise ValueError("Forbidden package")
            if inventory.get("wget") != "1.25.0-6.1" or inventory.get("opiarch-management") != "0.1.0-17":
                raise ValueError("Incorrect accepted versions")
            if variant == "touch":
                for name in ("alsa-card-profiles", "libpipewire", "pipewire", "pipewire-audio", "pipewire-pulse"):
                    if inventory.get(name) != "1:1.6.12-1.1":
                        raise ValueError("Incorrect PipeWire version")
            notice = z.read(prefix + "installed-license-notices.tar.gz")
            (output / (variant + "-installed-license-notices.tar.gz")).write_bytes(notice)
            for p in data["packages"]:
                if not all(SAFE.fullmatch(p[k]) for k in ("name", "base", "version", "arch")):
                    raise ValueError("Invalid package identity")
                key = (p["name"], p["version"], p["arch"])
                identity = {k: p[k] for k in ("name", "base", "version", "arch", "licenses", "notice_directories")}
                row = combined.setdefault(key, {**identity, "variants": [], "source_label": any(SOURCE_LABEL.search(x) for x in p["licenses"]),
                                                "source_review": "pending", "notice_review": "pending"})
                if any(row[k] != v for k, v in identity.items()):
                    raise ValueError("Inconsistent identity")
                row["variants"].append(variant)
    return sorted(combined.values(), key=lambda p: (p["name"], p["version"], p["arch"]))


def download(url, dest, limit="268435456"):
    result = subprocess.run(["curl", "-fsSL", "--retry", "1", "--connect-timeout", "10",
        "--max-time", "180", "--max-filesize", limit, "--proto", "=https",
        "--proto-redir", "=https", "-o", str(dest), url], capture_output=True)
    if result.returncode:
        dest.unlink(missing_ok=True)
        return False
    return True


def recipe_hash(blob):
    fields = [line.split(" = ", 1)[1] for line in blob.decode().splitlines()
              if line.startswith("pkgbuild_sha256sum = ")]
    if len(fields) != 1 or not re.fullmatch(r"[a-f0-9]{64}", fields[0]):
        raise ValueError("Invalid recipe hash")
    return fields[0]


def sourceball_recipe(path):
    with tarfile.open(path, "r:gz") as archive:
        matches = [m for m in archive.getmembers() if m.isfile() and Path(m.name).name == "PKGBUILD"
                   and len(Path(m.name).parts) <= 2 and m.size <= 1024 * 1024]
        if len(matches) != 1:
            raise ValueError("Ambiguous sourceball recipe")
        return hashlib.sha256(archive.extractfile(matches[0]).read()).hexdigest()


def recover_priority(directory, output, rows):
    result = []
    by_name = {p["name"]: p for p in rows}
    with pinned_zip(directory, "prior") as prior:
        for name in PRIORITY:
            p = by_name[name]
            base, version = p["base"], p["version"]
            dest = output / name
            dest.mkdir()
            info = prior.read(name + "/BUILDINFO.txt")
            meta = prior.read(name + "/PKGINFO.txt")
            if ("pkgver = " + version + "\n").encode() not in meta or ("pkgname = " + name + "\n").encode() not in meta:
                raise ValueError("Prior package version mismatch: " + name)
            expected = recipe_hash(info)
            (dest / "BUILDINFO.txt").write_bytes(info)
            (dest / "PKGINFO.txt").write_bytes(meta)
            (dest / "signature-status.txt").write_bytes(prior.read(name + "/signature-status.txt"))
            row = {"name": name, "version": version, "expected_recipe_sha256": expected,
                   "source_review_complete": False, "notice_review_complete": False}
            filename = f"{base}-{version}.src.tar.gz"
            archive = dest / filename
            url = SOURCEBALL + quote(filename, safe=".+-")
            if download(url, archive):
                try:
                    digest = sourceball_recipe(archive)
                    row.update(sourceball_url=url, sourceball_sha256=sha(archive),
                               sourceball_recipe_sha256=digest,
                               sourceball_status="RECIPE_HASH_MATCH" if digest == expected else "RECIPE_HASH_MISMATCH")
                except (ValueError, tarfile.TarError, OSError) as exc:
                    row.update(sourceball_status="UNRECOGNIZED_ARCHIVE", error=str(exc))
            else:
                row["sourceball_status"] = "UNAVAILABLE"
            # Recover the versioned packaging tree for actual source acquisition.
            # This is a new candidate when its recipe hash differs from ARM BUILDINFO.
            origin = f"https://gitlab.archlinux.org/archlinux/packaging/packages/{base}.git"
            with tempfile.TemporaryDirectory() as tmp:
                tree = Path(tmp) / "recipe"
                tag = version.replace(":", "-")
                clone = subprocess.run(["timeout", "120", "git", "clone", "--quiet", "--depth=1", "--branch", tag,
                                        origin, str(tree)], capture_output=True)
                if clone.returncode == 0:
                    commit = subprocess.check_output(["git", "-C", str(tree), "rev-parse", "HEAD"], text=True).strip()
                    actual = sha(tree / "PKGBUILD")
                    subprocess.run(["git", "-C", str(tree), "archive", "--format=tar.gz",
                                    "-o", str((dest / "recipe.tar.gz").resolve()), commit], check=True)
                    row.update(recipe_commit=commit, candidate_recipe_sha256=actual,
                               recipe_status="RECIPE_HASH_MATCH" if actual == expected else "VERSIONED_RECIPE_CANDIDATE")
                else:
                    row["recipe_status"] = "UNAVAILABLE"
            write(dest / "result.json", row)
            print(json.dumps(row), flush=True)
            result.append(row)
    return result


def main():
    directory, output = map(Path, sys.argv[1:])
    output.mkdir()
    rows = load_inventory(directory, output)
    write(output / "final-package-register.json", rows)
    priority = recover_priority(directory, output, rows)
    write(output / "STATUS.json", {"release_approved": False,
          "package_identities": len(rows), "source_label_candidates": sum(p["source_label"] for p in rows),
          "priority": priority, "source_review_complete": False})


if __name__ == "__main__":
    main()
