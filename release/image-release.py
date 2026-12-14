#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Stage and verify release image assets. No flash, network or publication."""
import argparse
import hashlib
import os
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from channels import Verifier, regular, sha, write_json

LIMIT = 2 * 1024**3
PART = 1024**3
CHUNK = 4 * 1024**2
HISTORICAL_COMMIT = "a18d0cbac7a2d441cb135e2efddad6a0348d7aed"
ROOT = Path(__file__).resolve().parent
INPUTS = ROOT / "alpha-inputs.json"


def source(variant):
    data = json.loads(INPUTS.read_text())
    rows = [v for v in data["images"] if v["variant"] == variant]
    if len(rows) != 1:
        raise ValueError("No explicitly pinned image receipt for this candidate")
    release = data["release"]
    row, = rows
    if "accepted_candidate" in data:
        candidate = data["accepted_candidate"]
        if row["commit"] != candidate["commit"] or row["run_id"] != candidate["run"]:
            raise ValueError("Image receipt does not match the accepted candidate")
    return release, row


def sign(home, fp, path, output):
    subprocess.run(["gpg", "--homedir", str(home), "--batch", "--local-user", fp,
                    "--detach-sign", "--output", str(output), str(path)], check=True)


def asset_names(name, size, limit=LIMIT, part=PART):
    if size <= 0 or not 0 < part < limit:
        raise ValueError("invalid image size or split policy")
    return [name] if size < limit else [
        f"{name}.part{i:03d}" for i in range(1, (size+part-1)//part+1)]


def stage(variant, archive, out, home, fp, mode):
    release, row = source(variant)
    if not re.fullmatch(r"[0-9A-F]{40}", fp):
        raise ValueError("full signing fingerprint required")
    if sha(regular(archive)) != row["zip_sha256"]:
        raise ValueError("source ZIP digest mismatch")
    commit = row.get("commit", HISTORICAL_COMMIT)
    name = f"opiarch-{variant}-aarch64.img.zst"
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        image = Path(temp)/name
        with zipfile.ZipFile(archive) as z:
            if len(z.namelist()) != len(set(z.namelist())):
                raise ValueError("duplicate ZIP entries")
            sums = {}
            for line in z.read("SHA256SUMS").decode().splitlines():
                m = re.fullmatch(r"([0-9a-f]{64}) [ *]([A-Za-z0-9_.-]+)",line)
                if not m or m[2] in sums:
                    raise ValueError("invalid checksum inventory")
                sums[m[2]] = m[1]
            if z.read("git-commit.txt").decode().strip() != commit:
                raise ValueError("unexpected image build commit")
            for item, digest in sums.items():
                with z.open(item) as f:
                    if item == name:
                        with image.open("xb") as dest:
                            shutil.copyfileobj(f,dest,CHUNK)
                        actual = sha(image)
                    else:
                        actual = hashlib.file_digest(f,"sha256").hexdigest()
                    if actual != digest:
                        raise ValueError("inner checksum mismatch: "+item)
            if name not in sums or "git-commit.txt" not in sums:
                raise ValueError("missing required checksum")
            if "image_sha256" in row and sums[name] != row["image_sha256"]:
                raise ValueError("Image digest differs from the accepted receipt")
            if "commit" in row:
                if sums.get("firmware-mode.txt") is None or z.read("firmware-mode.txt").decode().strip() != "public":
                    raise ValueError("Image is not a public firmware build")
                if sums.get("packages.txt") is None or any(
                    line.split(maxsplit=1)[0].startswith("opiarch-firmware-ap6256")
                    for line in z.read("packages.txt").decode().splitlines() if line.strip()
                ):
                    raise ValueError("Image has an invalid public package inventory")
        subprocess.run(["zstd","-t",str(image)],check=True)
        size=image.stat().st_size
        names=asset_names(name,size)
        records=[]
        with image.open("rb") as f:
            for n in names:
                remaining=size if len(names)==1 else PART
                dest=out/n
                with dest.open("xb") as d:
                    while remaining:
                        b=f.read(min(CHUNK,remaining))
                        if not b:
                            break
                        d.write(b)
                        remaining-=len(b)
                records.append({"name":n,"bytes":dest.stat().st_size,"sha256":sha(dest)})
            if f.read(1):
                raise ValueError("incomplete split")
        sign(home,fp,image,out/(name+".sig"))
        manifest={"schema":1,"release":release,"mode":mode,"variant":variant,
                  "fingerprint":fp,"source":row,"commit":commit,
                  "image":{"name":name,"bytes":size,"sha256":sums[name]},
                  "assets":records,"image_signature_sha256":sha(out/(name+".sig"))}
        write_json(out/"image-manifest.json",manifest)
        sign(home,fp,out/"image-manifest.json",out/"image-manifest.json.sig")
    print("PASS: verified source archive; signed exact compressed image and asset inventory")


def verify(variant, directory, key, fp, mode, output=None):
    release,row=source(variant)
    with tempfile.TemporaryDirectory() as temp:
        verifier=Verifier(Path(temp)/"gpg",key,fp)
        p=directory/"image-manifest.json"
        verifier.verify(p,directory/"image-manifest.json.sig")
        m=json.loads(p.read_text())
        name=f"opiarch-{variant}-aarch64.img.zst"
        image=m["image"]
        if (m["schema"]!=1 or m["release"]!=release or m["mode"]!=mode
            or m["variant"]!=variant or m["fingerprint"]!=fp or m["source"]!=row
            or m["commit"] != row.get("commit", HISTORICAL_COMMIT) or image["name"] != name
            or image["sha256"] != row.get("image_sha256", image["sha256"])):
            raise ValueError("release identity mismatch")
        if [x["name"] for x in m["assets"]]!=asset_names(name,image["bytes"]):
            raise ValueError("asset order or names mismatch")
        sig=regular(directory/(name+".sig"))
        if sha(sig)!=m["image_signature_sha256"]:
            raise ValueError("image signature digest mismatch")
        expected={"image-manifest.json","image-manifest.json.sig",name+".sig"}
        expected.update(x["name"] for x in m["assets"])
        if {p.name for p in directory.iterdir()}!=expected:
            raise ValueError("unexpected or missing release assets")
        # No writes to output until all signatures/checksums pass.
        reconstructed=Path(temp)/name
        with reconstructed.open("xb") as d:
            for item in m["assets"]:
                part=regular(directory/item["name"])
                if not 0<item["bytes"]<LIMIT or part.stat().st_size!=item["bytes"] or sha(part)!=item["sha256"]:
                    raise ValueError("asset digest/size mismatch: "+item["name"])
                with part.open("rb") as f:
                    shutil.copyfileobj(f,d,CHUNK)
        if reconstructed.stat().st_size!=image["bytes"] or sha(reconstructed)!=image["sha256"]:
            raise ValueError("reconstructed image mismatch")
        verifier.verify(reconstructed,sig)
        subprocess.run(["zstd","-t",str(reconstructed)],check=True)
        if output is not None:
            # Regular fresh file only, not a device or existing destination.
            with output.open("xb") as d, reconstructed.open("rb") as f:
                shutil.copyfileobj(f,d,CHUNK)
        print("PASS: ordered assets, SHA256, exact reconstructed image signature and zstd integrity")


def main():
    global INPUTS
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipts", type=Path, help="Verified official CI release-inputs.json")
    p.add_argument("--historical-opi008", action="store_true", help="Allow the archived image signing exercise")
    sub=p.add_subparsers(dest="action",required=True)
    s=sub.add_parser("stage")
    s.add_argument("variant",choices=("base","touch"))
    s.add_argument("archive",type=Path);s.add_argument("output",type=Path)
    s.add_argument("gnupghome",type=Path);s.add_argument("fingerprint")
    s.add_argument("--mode",choices=("engineering","release"),required=True)
    v=sub.add_parser("verify")
    v.add_argument("variant",choices=("base","touch"))
    v.add_argument("directory",type=Path);v.add_argument("public_key",type=Path)
    v.add_argument("fingerprint");v.add_argument("--mode",choices=("engineering","release"),required=True)
    v.add_argument("--output",type=Path)
    s.add_argument("--owner-stage", action="store_true",
                   help="Stage local signatures with the pinned Alpha owner key")
    a=p.parse_args()
    contract = json.loads(INPUTS.read_text())
    if a.receipts:
        receipts = json.loads(regular(a.receipts).read_text())
        if a.historical_opi008 or receipts["release"] != contract["release"] or receipts["target_branch"] != "main":
            p.error("Expected the current official main CI receipts")
        INPUTS = a.receipts
    if a.mode == "release":
        owner = contract["owner_fingerprint"]
        if a.historical_opi008 or a.fingerprint != owner:
            p.error("Release mode requires the current candidate and its pinned owner key")
        if a.action == "stage" and (not a.owner_stage or os.environ.get("GITHUB_ACTIONS") == "true"):
            p.error("Release signatures require explicit local --owner-stage")
    if a.historical_opi008:
        INPUTS = ROOT / "history/alpha-inputs-opi008.json"
    if a.action=="stage":
        stage(a.variant,a.archive,a.output,a.gnupghome,a.fingerprint,a.mode)
    else:
        verify(a.variant,a.directory,a.public_key,a.fingerprint,a.mode,a.output)


if __name__=="__main__":
    main()
