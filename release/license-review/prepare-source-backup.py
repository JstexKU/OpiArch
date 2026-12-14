#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Plan and materialize a local candidate-source backup; never publish releases."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections import defaultdict

PINS = json.loads((Path(__file__).resolve().parent / "source-receipts/storage-pins.json").read_text())
REPO = "JstexKU/OpiArch"
SAFE_NAME = re.compile(r"[A-Za-z0-9_.+@-]+")
HEX = re.compile(r"[a-f0-9]{64}")
LIMIT = 2 * 1024**3

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def write(path,obj):
    path.write_text(json.dumps(obj,sort_keys=True,indent=2)+"\n")

def check_pin(pin):
    assert type(pin["id"]) is int and type(pin["run"]) is int
    assert re.fullmatch(r"[a-f0-9]{40}",pin["commit"])
    assert HEX.fullmatch(pin["sha256"])
    assert type(pin["size"]) is int and pin["size"]>0

def check_asset(row):
    check_pin(row["artifact"])
    name = row["name"]
    assert SAFE_NAME.fullmatch(name) and name not in (".","..")
    p = PurePosixPath(row["member"])
    assert not p.is_absolute() and ".." not in p.parts
    assert HEX.fullmatch(row["sha256"])
    assert type(row["bytes"]) is int and 0 < row["bytes"] < LIMIT

def open_zip(path,pin):
    check_pin(pin)
    assert path.stat().st_size == pin["size"] and sha(path)==pin["sha256"]
    z=zipfile.ZipFile(path)
    assert len(z.namelist())==len(set(z.namelist()))
    return z

def extra(z, label, member, name, kind, expected=None):
    info=z.getinfo(member)
    with z.open(info) as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if expected is not None:
        assert digest==expected
    return {"name":name,"member":member,"artifact":PINS[label],"sha256":digest,
            "bytes":info.file_size,"kind":kind}

def plan(pinned,out):
    out.mkdir()
    with open_zip(pinned/"catalogue.zip",PINS["catalogue"]) as z:
        cat=json.loads(z.read("catalogue.json"))
    with open_zip(pinned/"plan.zip",PINS["plan"]) as z:
        inventory=json.loads(z.read("package-obligation-register.json"))
        pairs=json.loads(z.read("verified-pairs.json"))
        newt=json.loads(z.read("newt-replacement.json"))
    with open_zip(pinned/"reconciliation.zip",PINS["reconciliation"]) as z:
        status=json.loads(z.read("STATUS.json"))
        provenance=json.loads(z.read("arm-provenance.json"))
        assert status["verified_source_archives"]==335 and status["binary_evidence"]==391
        assert status["dispositions"]=={
            "ARCHIVE_RECIPE_MATCH_SOURCE_INPUT_REVIEW":2,
            "ARM_OVERRIDE_HISTORY_EXISTS_EXACT_RECIPE_UNRESOLVED":189,
            "NO_PUBLIC_ARM_OVERRIDE_HISTORY_EXACT_RECIPE_UNRESOLVED":153,
            "HISTORICAL_BINARY_EVIDENCE_MISSING":47}
        assert not status["release_approved"] and not status["source_review_complete"]
        assets=[extra(z,"reconciliation",m,"review-"+m,"REVIEW_EVIDENCE_NOT_CLEARANCE")
                for m in ("STATUS.json","arm-provenance.json","obligation-register.json","newt-replacement.json")]
    assert len(inventory)==672 and len(pairs)==10 and len(cat["sources"])==335
    assert len(cat["outstanding"])==1 and cat["outstanding"][0]["base"]=="libnewt"
    assert newt["source_pair_verified"] and not newt["runtime_integration_verified"]
    expected={(r["base"],r["version"]):r for r in provenance}
    assert len(expected)==335
    for row in cat["sources"]:
        e=expected[(row["base"],row["version"])]
        assert e["source_archive_verified"] and e["source_sha256"]==row["sha256"]
        assert e["artifact_id"]==row["artifact"]["id"]
        assets.append({"name":row["release_asset_name"],"member":row["artifact_member"],
             "artifact":row["artifact"],"sha256":row["sha256"],"bytes":row["bytes"],
             "kind":"THIRD_PARTY_SOURCE_CANDIDATE","base":row["base"],"version":row["version"]})
    with open_zip(pinned/"kit.zip",PINS["kit"]) as z:
        accepted={}
        for p in pairs:
            path=p["source_archive"]
            if path in accepted:
                assert accepted[path]==p["source_sha256"]
            else:
                accepted[path]=p["source_sha256"]
        assert len(accepted)==6
        for path,digest in accepted.items():
            assets.append(extra(z,"kit",path,PurePosixPath(path).name,"VERIFIED_SOURCE_PAIR",digest))
        for m in ("base-installed-license-notices.tar.gz","touch-installed-license-notices.tar.gz",
                  "base-packages.txt","touch-packages.txt","package-register.json",
                  "accepted-source-receipts.json","firmware-notices.json"):
            assets.append(extra(z,"kit",m,"staged-"+m,"HISTORICAL_STAGED_INVENTORY_OR_NOTICE"))
    with open_zip(pinned/"newt.zip",PINS["newt"]) as z:
        path=newt["artifact_member"]
        assets.append(extra(z,"newt",path,PurePosixPath(path).name,
                            "REPLACEMENT_SOURCE_PAIR_PENDING_INTEGRATION",newt["source_sha256"]))
        for m in ("STATUS.json","PKGBUILD","BUILDINFO","PKGINFO","recipe-changes.diff"):
            assets.append(extra(z,"newt","result/"+m,"newt-"+m,"REPLACEMENT_BUILD_EVIDENCE"))
    for r in assets:
        check_asset(r)
    assert len({r["name"] for r in assets})==len(assets)
    assert sum(r["kind"]=="THIRD_PARTY_SOURCE_CANDIDATE" for r in assets)==335
    assert len(assets)<1000
    by_id={}
    for r in assets:
        pin=r["artifact"]
        old=by_id.setdefault(pin["id"],pin)
        assert pin==old
    manifest={"schema":1,"repository":REPO,"purpose":"UNPUBLISHED_LOCAL_CANDIDATE_BACKUP",
              "release_approved":False,"source_review_complete":False,
              "source_archive_count":342,"assets":sorted(assets,key=lambda r:r["name"]),
              "asset_bytes":sum(r["bytes"] for r in assets),
              "artifact_bytes":sum(p["size"] for p in by_id.values()),
              "artifact_count":len(by_id)}
    assert sum(r["kind"] in ("THIRD_PARTY_SOURCE_CANDIDATE","VERIFIED_SOURCE_PAIR",
               "REPLACEMENT_SOURCE_PAIR_PENDING_INTEGRATION") for r in assets)==342
    write(out/"backup-manifest.json",manifest)
    write(out/"STATUS.json",{k:v for k,v in manifest.items() if k!="assets"})
    (out/"SHA256SUMS").write_text(f"{sha(out/'backup-manifest.json')}  backup-manifest.json\n"
                                 f"{sha(out/'STATUS.json')}  STATUS.json\n")
    print((out/"STATUS.json").read_text())

def materialize(z,row,out):
    check_asset(row)
    assert z.namelist().count(row["member"])==1
    assert z.getinfo(row["member"]).file_size==row["bytes"]
    dest=out/row["name"]
    assert not dest.is_symlink()
    if dest.exists():
        if not dest.is_file() or dest.stat().st_size!=row["bytes"] or sha(dest)!=row["sha256"]:
            raise ValueError(f"Existing file differs: {dest}")
        return
    with tempfile.TemporaryDirectory(dir=out) as temp:
        tmp=Path(temp)/"asset"
        with z.open(row["member"]) as f,tmp.open("wb") as g:
            shutil.copyfileobj(f,g,1024*1024)
        assert tmp.stat().st_size==row["bytes"] and sha(tmp)==row["sha256"]
        # Hard link is atomic and fails if another writer created dest.
        dest.hardlink_to(tmp)

def api_metadata(pin):
    check_pin(pin)
    base=f"repos/{REPO}/actions/artifacts/{pin['id']}"
    x=json.loads(subprocess.check_output(["gh","api",base]))
    assert x["id"]==pin["id"] and not x["expired"]
    assert x["digest"]=="sha256:"+pin["sha256"] and x["size_in_bytes"]==pin["size"]
    assert x["workflow_run"]["id"]==pin["run"] and x["workflow_run"]["head_sha"]==pin["commit"]
    return base

def backup(manifest_path,out):
    data=json.loads(manifest_path.read_text())
    assert data["schema"]==1 and data["repository"]==REPO
    assert data["purpose"]=="UNPUBLISHED_LOCAL_CANDIDATE_BACKUP" and not data["release_approved"]
    out.mkdir(parents=True,exist_ok=True)
    groups=defaultdict(list)
    names=set()
    for row in data["assets"]:
        check_asset(row)
        assert row["name"] not in names
        names.add(row["name"])
        groups[row["artifact"]["id"]].append(row)
    for rows in groups.values():
        pin=rows[0]["artifact"]
        assert all(r["artifact"]==pin for r in rows)
        missing=[]
        for r in rows:
            dest=out/r["name"]
            assert not dest.is_symlink()
            if dest.exists():
                assert dest.is_file() and dest.stat().st_size==r["bytes"] and sha(dest)==r["sha256"]
            else:
                missing.append(r)
        if not missing:
            continue
        endpoint=api_metadata(pin)
        with tempfile.TemporaryDirectory(dir=out) as temp:
            path=Path(temp)/"artifact.zip"
            with path.open("wb") as f:
                subprocess.run(["gh","api",endpoint+"/zip"],stdout=f,check=True)
            with open_zip(path,pin) as z:
                for r in missing:
                    materialize(z,r,out)
                    print(f"Verified {r['name']}",flush=True)
    # Store the manifest alongside the verified files, never silently replace it.
    for name,payload in (("backup-manifest.json",manifest_path.read_bytes()),
                         ("SHA256SUMS","".join(f"{r['sha256']}  {r['name']}\n" for r in sorted(data["assets"],key=lambda r:r["name"])).encode())):
        p=out/name
        assert not p.is_symlink()
        if p.exists():
            assert p.read_bytes()==payload
        else:
            with p.open("xb") as f:
                f.write(payload)
    print("Local candidate backup complete; nothing published.")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("plan"); p.add_argument("pinned",type=Path); p.add_argument("out",type=Path)
    p=sub.add_parser("backup"); p.add_argument("manifest",type=Path); p.add_argument("out",type=Path)
    args=parser.parse_args()
    if args.command=="plan": plan(args.pinned,args.out)
    else: backup(args.manifest,args.out)
