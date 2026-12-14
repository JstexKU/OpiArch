#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Stage and verify signed OpiArch Pacman generations locally."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from channels import ALIASES, DATABASES, GATES, Verifier, gpg, regular, sha, write_json

TYPES = {
    "linux-opiarch": "kernel", "opiarch-kernel-hooks": "kernel",
    "uboot-opiarch": "bootloader", "opiarch-management": "system",
    "opiarch-control-center": "control-center", "opiarch-branding": "desktop",
    "opiarch-firmware-ap6256": "firmware",
}
BASE = "https://github.com/JstexKU/OpiArch/releases/download"
PRIVATE = "opiarch-firmware-ap6256"
PRIVATE_SHA = "9ce15c3f015a377d3e93ab139972166e1fb85a2399a4affac48690359593ce7c"
ALPHA_BRANDING_RECEIPT = Path(__file__).parent / "history/alpha-branding-build-opi023-local.json"
DB_FILES = {*DATABASES, *(name + ".sig" for name in DATABASES), *ALIASES}


def match(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def package_filename(name, row):
    version, arch = row.get("version"), row.get("arch")
    if name not in TYPES or not match(r"[0-9A-Za-z._+:]+-[0-9]+(?:\.[0-9]+)?", version):
        raise ValueError(f"Package identity is invalid: {name}")
    if arch not in {"any", "aarch64"}:
        raise ValueError(f"Unsupported architecture: {arch}")
    return f"{name}-{version}-{arch}.pkg.tar.zst"


def tag(channel, generation):
    if channel not in {"testing", "stable", "private"} or type(generation) is not int or not 1 <= generation <= 999999999:
        raise ValueError("Invalid channel or generation")
    return f"opiarch-{channel}-{generation:09d}"


def package_metadata(path):
    raw = subprocess.check_output(["bsdtar", "-xOf", str(regular(path)), ".PKGINFO"], text=True)
    metadata = {}
    for line in raw.splitlines():
        if " = " in line and not line.startswith("#"):
            key, value = line.split(" = ", 1)
            metadata.setdefault(key, []).append(value)
    return metadata


def verify_package(name, row, package, channel):
    if (name == PRIVATE) != (channel == "private"):
        raise ValueError(f"Distribution mismatch for {name}")
    if package.name != package_filename(name, row) or sha(regular(package)) != row.get("sha256"):
        raise ValueError(f"Unverified package bytes: {package.name}")
    metadata = package_metadata(package)
    for key, expected in (("pkgname", name), ("pkgver", row["version"]), ("arch", row["arch"])):
        if metadata.get(key) != [expected]:
            raise ValueError(f"Package metadata mismatch: {package.name} {key}")
    if sorted(metadata.get("depend", [])) != row.get("depends"):
        raise ValueError(f"Package dependencies differ from catalog: {name}")
    if not match(r"[0-9a-f]{40}", row.get("source_commit")):
        raise ValueError(f"Invalid source commit: {name}")
    if row.get("provenance") == "local-alpha-branding-build":
        receipt = json.loads(regular(ALPHA_BRANDING_RECEIPT).read_text())
        if name != "opiarch-branding" or row != receipt["package"]:
            raise ValueError("Local Branding differs from the pinned Alpha receipt")
    elif channel != "private":
        if not match(r"[0-9a-f]{64}", row.get("artifact_sha256")):
            raise ValueError(f"Missing artifact digest: {name}")
        for key in ("ci_run_id", "artifact_id"):
            if not match(r"[1-9][0-9]*", row.get(key)):
                raise ValueError(f"Missing verified provenance field {key}: {name}")
    elif row["sha256"] != PRIVATE_SHA or row["version"] != "0.1.d1d1061dc4275766-1":
        raise ValueError("Private package differs from the accepted AP6256 archive")
    if (row.get("type") != TYPES[name] or row.get("private") is not (name == PRIVATE)
            or type(row.get("reboot")) is not bool
            or row.get("technical_acceptance") not in {"ci", "verified", "engineering"}
            or row.get("physical_acceptance") not in {"pending", "accepted"}
            or not isinstance(row.get("changelog"), str)):
        raise ValueError(f"Incomplete catalog entry: {name}")


def check_dependencies(packages):
    for name, row in packages.items():
        for dependency in row["depends"]:
            own, operation, version = re.fullmatch(r"([^<> =]+)([<>=]*)(.*)", dependency).groups()
            if own not in TYPES:
                continue  # Official dependencies are resolved by Pacman in the complete transaction.
            if own not in packages:
                raise ValueError(f"{name} requires missing OpiArch package {own}")
            if operation:
                comparison = int(subprocess.check_output(["vercmp", packages[own]["version"], version], text=True))
                if (comparison < 0 and "<" not in operation or comparison == 0 and "=" not in operation
                        or comparison > 0 and ">" not in operation):
                    raise ValueError(f"{name} requires {dependency}")


def sign(home, fingerprint, path):
    gpg(home, "--local-user", fingerprint, "--output", str(path) + ".sig", "--detach-sign", str(path))


def check_database(folder, filename, packages):
    seen = set()
    with tarfile.open(folder / filename, "r:gz") as archive:
        for member in archive:
            if member.isdir() or member.name.endswith("/files"):
                continue
            if not member.isfile() or not member.name.endswith("/desc"):
                raise ValueError(f"Unexpected Pacman database entry: {member.name}")
            data = archive.extractfile(member).read().decode()
            fields = {}
            for block in data.strip().split("\n\n"):
                key, *values = block.splitlines()
                fields[key] = values
            name, = fields["%NAME%"]
            if name in seen or name not in packages:
                raise ValueError(f"Unexpected package in database: {name}")
            row = packages[name]
            expected = {"%VERSION%": row["version"], "%ARCH%": row["arch"],
                        "%FILENAME%": package_filename(name, row), "%SHA256SUM%": row["sha256"],
                        "%PGPSIG%": base64.b64encode((folder / (package_filename(name, row) + ".sig")).read_bytes()).decode()}
            if any(fields.get(key) != [value] for key, value in expected.items()):
                raise ValueError(f"Database entry does not match package: {name}")
            if sorted(fields.get("%DEPENDS%", [])) != row["depends"]:
                raise ValueError(f"Database dependencies do not match package: {name}")
            seen.add(name)
    if seen != set(packages):
        raise ValueError("Incomplete Pacman database")


def verify(folder, verifier):
    manifest = folder / "snapshot.json"
    verifier.verify(manifest, folder / "snapshot.json.sig")
    data = json.loads(manifest.read_text())
    channel = data["channel"]
    tag(channel, data["generation"])
    if data["schema"] != 2 or data["fingerprint"] != verifier.fp:
        raise ValueError("Unexpected generation schema or signing key")
    packages = data["packages"]
    if not packages:
        raise ValueError("Empty generations are forbidden")
    expected = set(DB_FILES)
    for name, row in packages.items():
        pkg = package_filename(name, row)
        verify_package(name, row, folder / pkg, channel)
        expected.update((pkg, pkg + ".sig"))
        verifier.verify(folder / pkg, folder / (pkg + ".sig"))
    check_dependencies(packages)
    if set(data["files"]) != expected:
        raise ValueError("Incomplete or unexpected asset manifest")
    for filename in expected:
        path = regular(folder / filename)
        if data["files"][filename] != {"sha256": sha(path), "bytes": path.stat().st_size}:
            raise ValueError(f"Asset mismatch: {filename}")
    for alias, actual in ALIASES.items():
        if data["files"][alias] != data["files"][actual]:
            raise ValueError(f"Pacman alias differs: {alias}")
    for name in DATABASES:
        verifier.verify(folder / name, folder / (name + ".sig"))
        check_database(folder, name, packages)
    pointer = folder / "channel.json"
    verifier.verify(pointer, folder / "channel.json.sig")
    if json.loads(pointer.read_text()) != pointer_data(data, manifest):
        raise ValueError("Signed channel pointer does not identify this manifest")
    if {p.name for p in folder.iterdir()} != expected | {"snapshot.json", "snapshot.json.sig",
                                                          "channel.json", "channel.json.sig"}:
        raise ValueError("Unexpected release assets")
    return data


def pointer_data(data, manifest):
    return {"schema": 1, "channel": data["channel"], "generation": data["generation"],
            "fingerprint": data["fingerprint"], "snapshot_sha256": sha(manifest)}


def approval_template(previous, generation):
    return {"schema": 1, "action": "promote-testing-to-stable", "generation": generation,
            "testing_snapshot_sha256": sha(regular(previous / "snapshot.json")),
            "gates": dict.fromkeys(GATES, False)}


def stage(args, verifier):
    tag(args.channel, args.generation)
    prior = verify(args.previous, verifier) if args.previous else None
    if args.channel == "stable":
        if not prior or prior["channel"] != "testing" or args.catalog or not args.approval:
            raise ValueError("Stable requires a verified testing generation and an exact signed approval")
        verifier.verify(args.approval, args.approval.with_name(args.approval.name + ".sig"))
        desired = approval_template(args.previous, args.generation)
        desired["gates"] = dict.fromkeys(GATES, True)
        if json.loads(args.approval.read_text()) != desired:
            raise ValueError("Approval does not authorize this exact testing generation")
    elif prior and (prior["channel"] != args.channel or prior["generation"] >= args.generation):
        raise ValueError("Previous generation must be older and from the same channel")
    packages = dict(prior["packages"]) if prior else {}
    new = json.loads(regular(args.catalog).read_text())["packages"] if args.catalog else {}
    if args.channel != "stable" and not new:
        raise ValueError("Provide at least one pinned catalog entry")
    packages.update(new)
    check_dependencies(packages)
    home = Path(os.environ["GNUPGHOME"]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix=".opiarch-", dir=args.output.parent) as temp:
        folder = Path(temp)
        archives = []
        for name, row in packages.items():
            filename = package_filename(name, row)
            source = (args.inputs if name in new else args.previous) / filename
            verify_package(name, row, source, args.channel)
            target = folder / filename
            shutil.copyfile(source, target)
            if name in new:
                sign(home, verifier.fp, target)
            else:
                shutil.copyfile(args.previous / (filename + ".sig"), folder / (filename + ".sig"))
            archives.append(filename)
        subprocess.run(["repo-add", "--include-sigs", DATABASES[0], *archives], cwd=folder, check=True)
        for name in DATABASES:
            sign(home, verifier.fp, folder / name)
        for alias, actual in ALIASES.items():
            path = folder / alias
            path.unlink(missing_ok=True)
            shutil.copyfile(folder / actual, path)
        assets = {p.name: {"sha256": sha(regular(p)), "bytes": p.stat().st_size} for p in folder.iterdir()}
        manifest = folder / "snapshot.json"
        write_json(manifest, {"schema": 2, "channel": args.channel, "generation": args.generation,
                              "fingerprint": verifier.fp, "packages": packages, "files": assets,
                              "parent_sha256": sha(args.previous / "snapshot.json") if prior else None})
        sign(home, verifier.fp, manifest)
        pointer = folder / "channel.json"
        write_json(pointer, pointer_data(json.loads(manifest.read_text()), manifest))
        sign(home, verifier.fp, pointer)
        verify(folder, verifier)
        args.output.mkdir()
        for path in folder.iterdir():
            shutil.copyfile(path, args.output / path.name)


def publication(folder, data):
    if data["channel"] == "private":
        raise ValueError("Private generation cannot be published")
    name = tag(data["channel"], data["generation"])
    assets = sorted(p.name for p in folder.iterdir())
    if any((folder / asset).stat().st_size >= 2 * 1024**3 for asset in assets):
        raise ValueError("Release asset reaches the 2 GiB limit")
    result = subprocess.run(["gh", "api", f"repos/JstexKU/OpiArch/releases/tags/{name}"],
                            capture_output=True, text=True)
    if result.returncode == 0:
        raise ValueError("Generation already exists")
    if "HTTP 404" not in result.stderr:
        raise ValueError(f"Cannot establish publication state: {result.stderr.strip()}")
    existing = subprocess.run(["git", "ls-remote", "--exit-code", "--tags",
                               "https://github.com/JstexKU/OpiArch.git", f"refs/tags/{name}"],
                              capture_output=True, text=True)
    if existing.returncode != 2:
        raise ValueError("Tag already exists or could not be checked")
    return {"tag": name, "assets": assets, "base_url": f"{BASE}/{name}",
            "snapshot_sha256": sha(folder / "snapshot.json"), "published": False}


def verify_published(folder, data, verifier):
    if data["channel"] == "private":
        raise ValueError("Private generation cannot be published")
    name = tag(data["channel"], data["generation"])
    subprocess.run(["gh", "release", "verify", name, "--repo", "JstexKU/OpiArch"], check=True)
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["gh", "release", "download", name, "--repo", "JstexKU/OpiArch",
                        "--dir", work], check=True)
        remote = Path(work)
        verify(remote, verifier)
        if {p.name: sha(p) for p in remote.iterdir()} != {p.name: sha(p) for p in folder.iterdir()}:
            raise ValueError("Published assets differ from locally verified generation")
    return {"tag": name, "snapshot_sha256": sha(folder / "snapshot.json"), "verified": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--fingerprint", required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    for command in ("verify", "publication-plan", "verify-published", "approval-template"):
        sub.add_parser(command).add_argument("folder", type=Path)
    sub.choices["approval-template"].add_argument("generation", type=int)
    s = sub.add_parser("stage")
    s.add_argument("channel", choices=("testing", "stable", "private"))
    s.add_argument("generation", type=int)
    s.add_argument("output", type=Path)
    s.add_argument("--inputs", type=Path)
    s.add_argument("--catalog", type=Path)
    s.add_argument("--previous", type=Path)
    s.add_argument("--approval", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        verifier = Verifier(Path(temp) / "gpg", args.public_key.resolve(), args.fingerprint)
        if args.action == "stage":
            if bool(args.catalog) != bool(args.inputs):
                parser.error("--catalog and --inputs are required together")
            stage(args, verifier)
            result = verify(args.output, verifier)
        else:
            result = verify(args.folder, verifier)
            if args.action == "approval-template":
                if result["channel"] != "testing":
                    raise ValueError("Approval requires a testing generation")
                result = approval_template(args.folder, args.generation)
            elif args.action == "publication-plan":
                result = publication(args.folder, result)
            elif args.action == "verify-published":
                result = verify_published(args.folder, result, verifier)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        raise SystemExit(str(err))
