#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Collect signed-package and recipe evidence without executing package code."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "inputs.json").read_text())
MIRRORS = (
    "https://mirror.math.princeton.edu/pub/archlinuxarm",
    "https://mirror.ufscar.br/archlinux-arm",
)
SAFE = re.compile(r"[A-Za-z0-9_.+@-]+")


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(p, data):
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def fields(text):
    result = {}
    for line in text.splitlines():
        if line.startswith("#") or " = " not in line:
            continue
        key, value = line.split(" = ", 1)
        result.setdefault(key, []).append(value)
    return result


def scalar(data, key):
    values = data.get(key, [])
    if len(values) != 1:
        raise ValueError("missing/ambiguous field: " + key)
    return values[0]


def inventory(directory):
    combined = {}
    advisories = {}
    for variant, expected in MANIFEST["reports"].items():
        archive = directory / (variant + ".zip")
        if sha(archive) != expected["sha256"]:
            raise ValueError("audit report ZIP mismatch: " + variant)
        with zipfile.ZipFile(archive) as z:
            if len(z.namelist()) != len(set(z.namelist())):
                raise ValueError("duplicate report members")
            data = json.loads(z.read("audit-output/inventory.json"))
            screen = json.loads(z.read("audit-output/advisory-screen.json"))
        if data["variant"] != variant or data["blocking_findings"] or len(data["packages"]) != expected["count"]:
            raise ValueError("wrong or unaccepted inventory")
        for p in data["packages"]:
            key = p["name"]
            if not all(SAFE.fullmatch(p[k].split(":", 1)[-1]) for k in ("name", "base", "version", "arch")):
                raise ValueError("invalid package identity")
            row = {k:p[k] for k in ("name","base","version","arch","licenses")}
            if key not in combined:
                combined[key] = {**row, "variants":[], "review":"OPEN",
                    "source_archive_verified":False, "notice_reviewed":False,
                    "redistribution_approved":False}
            elif any(combined[key][k] != v for k,v in row.items()):
                raise ValueError("candidate versions/licenses differ; separate review required")
            combined[key]["variants"].append(variant)
        for hit in screen["potential_findings"]:
            for cve in hit["issues"]:
                key = (hit["package"], cve)
                if key not in advisories:
                    advisories[key] = {"package":hit["package"], "version":hit["version"],
                                      "cve":cve,"group":hit["group"],"variants":[],
                                      "disposition":"OPEN_EXACT_SOURCE_REVIEW"}
                advisories[key]["variants"].append(variant)
    if len(combined) != 611:
        raise ValueError("unexpected union of inventories")
    return list(sorted(combined.values(),key=lambda x:x["name"])), list(sorted(advisories.values(),key=lambda x:(x["package"],x["cve"])))


def fetch(url, dest):
    # HTTPS only, bounded downloads, never execute retrieved files.
    result = subprocess.run(["curl","--fail","--silent","--show-error","--location",
        "--proto","=https","--proto-redir","=https","--connect-timeout","10",
        "--max-time","60","--retry","0","--max-filesize","268435456",
        "--output",str(dest),url],capture_output=True,text=True)
    if result.returncode:
        dest.unlink(missing_ok=True)
        return False
    return True


def member(tar, name):
    item = tar.getmember(name)
    if not item.isfile() or item.size > 4*1024*1024:
        raise ValueError("unsafe metadata member")
    return tar.extractfile(item).read()


def signed_package(row, home, dest):
    version = row["version"].split(":",1)[-1]
    filename = f'{row["name"]}-{version}-{row["arch"]}.pkg.tar.xz'
    package = dest / filename
    signature = dest / (filename+".sig")
    for mirror in MIRRORS:
        for repo in ("core","extra","alarm","aur"):
            url = f'{mirror}/aarch64/{repo}/{filename}'
            if not fetch(url+".sig",signature):
                continue
            if not fetch(url,package):
                continue
            check = subprocess.run(["gpg","--homedir",str(home),"--batch",
                "--status-fd","1","--verify",str(signature),str(package)],
                capture_output=True,text=True)
            valid=[line.split() for line in check.stdout.splitlines()
                   if line.startswith("[GNUPG:] VALIDSIG ")]
            if (check.returncode or len(valid)!=1 or
                MANIFEST["alarm_fingerprint"] not in (valid[0][2],valid[0][-1]) or
                any(line.startswith(("[GNUPG:] EXPKEYSIG ","[GNUPG:] REVKEYSIG ",
                                     "[GNUPG:] EXPSIG ")) for line in check.stdout.splitlines())):
                raise ValueError("package signature verification failed: "+row["name"])
            return package, signature, url, check.stdout
    return None


def inspect(row, home, out):
    name=row["name"]
    dest=out/name
    dest.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        signed=signed_package(row,home,Path(temp))
        if signed is None:
            return {"name":name,"status":"EXACT_SIGNED_ARCHIVE_UNAVAILABLE"}
        package,sig,url,status=signed
        with tarfile.open(package,"r:xz") as tar:
            info=member(tar,".PKGINFO")
            build=member(tar,".BUILDINFO")
            pkg=fields(info.decode())
            buildinfo=fields(build.decode())
            for key,actual in (("pkgname",name),("pkgver",row["version"]),("arch",row["arch"])):
                if scalar(pkg,key)!=actual:
                    raise ValueError("signed archive identity mismatch: "+name)
            digest=scalar(buildinfo,"pkgbuild_sha256sum")
            if not re.fullmatch(r"[a-f0-9]{64}",digest):
                raise ValueError("invalid buildinfo recipe hash")
            (dest/"PKGINFO.txt").write_bytes(info)
            (dest/"BUILDINFO.txt").write_bytes(build)
            # Store only regular package notice text, never unpack paths or follow links.
            notices=[]
            for item in tar.getmembers():
                path=PurePosixPath(item.name)
                if (not item.isfile() or item.size>4*1024*1024 or
                    path.is_absolute() or ".." in path.parts or
                    path.parts[:3]!=("usr","share","licenses")):
                    continue
                content=tar.extractfile(item).read()
                label=f'notice-{len(notices):04d}.txt'
                (dest/label).write_bytes(content)
                notices.append({"path":item.name,"file":label,"sha256":hashlib.sha256(content).hexdigest()})
            write(dest/"notices.json",notices)
        (dest/"signature-status.txt").write_text(status)
        (dest/"package.sig").write_bytes(sig.read_bytes())
        # Public packaging repo tag and ARM override candidate are discovery
        # locations, not trusted evidence until BUILDINFO hash matches.
        base=row["base"]
        version=row["version"].replace(":","%3A")
        recipe_urls=[
            f"https://gitlab.archlinux.org/archlinux/packaging/packages/{base}/-/raw/{version}/PKGBUILD",
            f"https://gitlab.archlinux.org/archlinux/packaging/packages/{base}/-/raw/{row['version'].split(':',1)[-1]}/PKGBUILD",
        ]
        for repo in ("core","extra","alarm","aur"):
            recipe_urls.append(f"https://raw.githubusercontent.com/archlinuxarm/PKGBUILDs/master/{repo}/{base}/PKGBUILD")
        matched=None
        attempts=[]
        candidate=dest/"recipe.tmp"
        for recipe in dict.fromkeys(recipe_urls):
            if not fetch(recipe,candidate):
                attempts.append({"url":recipe,"status":"unavailable"})
                continue
            actual=sha(candidate)
            attempts.append({"url":recipe,"sha256":actual,"match":actual==digest})
            if actual==digest:
                candidate.rename(dest/"PKGBUILD")
                matched=recipe
                break
        candidate.unlink(missing_ok=True)
        write(dest/"recipe-attempts.json",attempts)
        return {"name":name,"version":row["version"],
                "status":"RECIPE_HASH_MATCH" if matched else "RECIPE_NOT_RESOLVED",
                "package_url":url,"package_sha256":sha(package),
                "signature_sha256":sha(sig),"pkgbuild_sha256sum":digest,
                "matched_recipe_url":matched,"notice_count":len(notices),
                "limitations":["same signed package identity is not proof of byte-identical installed files",
                               "PKGBUILD hash match does not establish all patch/source inputs",
                               "no CVE or redistribution approval from this step"]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--gnupghome",type=Path)
    args=parser.parse_args()
    args.output.mkdir(exist_ok=False)
    rows,cves=inventory(args.reports)
    write(args.output/"license-register.json",rows)
    write(args.output/"cve-register.json",cves)
    print(f"PASS: {len(rows)} exact package identities; {len(cves)} package/CVE rows; all clearance flags false")
    if args.gnupghome is None:
        return
    by_name={r["name"]:r for r in rows}
    evidence=[]
    for name in MANIFEST["priority"]:
        try:
            row=inspect(by_name[name],args.gnupghome,args.output)
        except (ValueError, KeyError, tarfile.TarError, OSError) as exc:
            row={"name":name,"status":"EVIDENCE_ERROR","error":str(exc)}
        evidence.append(row)
        print(json.dumps(row,sort_keys=True),flush=True)
        write(args.output/"priority-evidence.json",evidence)
    write(args.output/"STATUS.json",{"release_approved":False,"source_review_complete":False,
        "recipe_matches":sum(x["status"]=="RECIPE_HASH_MATCH" for x in evidence),
        "unresolved":sum(x["status"]!="RECIPE_HASH_MATCH" for x in evidence),
        "note":"Evidence collection only; review fixes, source archives, license obligations and installed metadata separately."})
    if any(x["status"]=="EVIDENCE_ERROR" for x in evidence):
        raise SystemExit("Evidence validation error; review logs before relying on results")


if __name__=="__main__":
    main()
