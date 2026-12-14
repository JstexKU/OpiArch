#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Verify archived source bytes and compare signed ARM build metadata.
A recipe match is evidence of provenance, not an automatic legal conclusion.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

KEY = "68B3537F39A313B3E574D06777193F152BDBE6A6"
MIRRORS = ("https://mirror.math.princeton.edu/pub/archlinuxarm",
           "https://mirror.ufscar.br/archlinux-arm")
SAFE = re.compile(r"[A-Za-z0-9_.+@:-]+")
def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
def write(path,data):
    path.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
def curl(url,dest,limit):
    timeout = "20" if url.endswith(".sig") else "120"
    rc = subprocess.run(["curl","-fsSL","--connect-timeout","8","--max-time",timeout,
          "--retry","0","--max-filesize",str(limit),"--proto","=https","--proto-redir","=https",
          "-o",str(dest),url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
    if rc:
        dest.unlink(missing_ok=True)
    return rc == 0
def fields(blob):
    return dict(line.split(" = ",1) for line in blob.decode().splitlines()
                if " = " in line and not line.startswith("#"))
def source_check(z,row,tmp):
    member = row["artifact_member"]
    p = PurePosixPath(member)
    assert not p.is_absolute() and ".." not in p.parts
    assert z.namelist().count(member)==1
    assert z.getinfo(member).file_size==row["bytes"]
    path=tmp/"source.tar.gz"
    h=hashlib.sha256()
    with z.open(member) as src,path.open("wb") as out:
        while chunk:=src.read(1024*1024):
            h.update(chunk)
            out.write(chunk)
    assert h.hexdigest()==row["sha256"]
    recipes=[]; infos=[]; payload=0
    with tarfile.open(path,"r:gz") as t:
        for m in t:
            q=PurePosixPath(m.name)
            assert not q.is_absolute() and ".." not in q.parts
            if m.isfile():
                if len(q.parts)<=2 and q.name in ("PKGBUILD",".SRCINFO"):
                    assert m.size<=1024*1024
                    data=t.extractfile(m).read()
                    (recipes if q.name=="PKGBUILD" else infos).append(data)
                else:
                    payload+=1
    recipe,=recipes
    assert hashlib.sha256(recipe).hexdigest()==row["recipe_sha256"]
    assert payload>0
    assert len(infos)<=1
    metadata="SRCINFO_NOT_PRESENT"
    if infos:
        text=infos[0].decode()
        f=fields("\n".join(line.strip() for line in text.splitlines()).encode())
        ver=f["pkgver"]+"-"+f["pkgrel"]
        if f.get("epoch","0")!="0":
            ver=f["epoch"]+":"+ver
        assert f["pkgbase"]==row["base"] and ver==row["version"]
        names=set(re.findall(r"(?m)^\s*pkgname = (.+)$",text))
        assert set(row["packages"])<=names
        metadata="SRCINFO_MATCH"
    path.unlink()
    return {"archive_sha256_verified":True,"recipe_sha256_verified":True,
            "source_metadata":metadata,"regular_payload_members":payload}

def package_evidence(row,recipe_sha,home,tmp):
    name,version,arch=(row[k] for k in ("name","version","arch"))
    assert all(SAFE.fullmatch(x) for x in (name,version,arch))
    result={"name":name,"version":version,"arch":arch,
            "correspondence_review_complete":False}
    package=tmp/"binary.pkg"; sig=tmp/"binary.sig"
    for mirror in MIRRORS:
        for repo in ("core","extra","alarm","aur"):
            for ext in ("xz","zst"):
                filename=f"{name}-{version.split(':',1)[-1]}-{arch}.pkg.tar.{ext}"
                url=f"{mirror}/aarch64/{repo}/{filename}"
                if not curl(url+".sig",sig,1024*1024):
                    continue
                if not curl(url,package,1024**3):
                    continue
                check=subprocess.run(["gpg","--homedir",str(home),"--batch","--status-fd","1",
                    "--verify",str(sig),str(package)],capture_output=True,text=True)
                valid=[x.split() for x in check.stdout.splitlines() if x.startswith("[GNUPG:] VALIDSIG ")]
                if check.returncode or len(valid)!=1 or KEY not in (valid[0][2],valid[0][-1]) or re.search(r"(?m)^\[GNUPG:\] (BADSIG|ERRSIG|REVKEYSIG|EXPKEYSIG|EXPSIG) ",check.stdout):
                    return {**result,"status":"SIGNED_BINARY_VERIFICATION_FAILED","url":url}
                def meta(member):
                    p=subprocess.run(["bsdtar","-xOf",str(package),member],capture_output=True,check=True)
                    assert len(p.stdout)<=4*1024**2
                    return p.stdout
                pkginfo=meta(".PKGINFO"); buildinfo=meta(".BUILDINFO")
                info,build=fields(pkginfo),fields(buildinfo)
                if (info.get("pkgname"),info.get("pkgver"),info.get("arch"))!=(name,version,arch):
                    return {**result,"status":"SIGNED_BINARY_IDENTITY_MISMATCH","url":url}
                expected=build.get("pkgbuild_sha256sum","")
                status="SIGNED_BINARY_RECIPE_MATCH" if expected==recipe_sha else "SIGNED_BINARY_RECIPE_DIFFERS"
                if not re.fullmatch("[0-9a-f]{64}",expected):
                    status="SIGNED_BINARY_RECIPE_HASH_UNAVAILABLE"
                return {**result,"status":status,"url":url,
                    "binary_sha256":digest(package),"signature_sha256":digest(sig),
                    "signed_recipe_sha256":expected,"candidate_recipe_sha256":recipe_sha,
                    "PKGINFO":pkginfo.decode(),"BUILDINFO":buildinfo.decode(),
                    "signature_status":check.stdout}
    return {**result,"status":"EXACT_SIGNED_BINARY_UNAVAILABLE"}

def main():
    shard, inputs, home, out=map(Path,sys.argv[1:])
    plan=json.loads(shard.read_text())
    out.mkdir()
    results=[]
    for group in plan["groups"]:
        artifact=group["artifact"]
        path=inputs/(str(artifact["id"])+".zip")
        assert digest(path)==artifact["sha256"]
        with zipfile.ZipFile(path) as z:
            assert len(z.namelist())==len(set(z.namelist()))
            for row in group["sources"]:
                with tempfile.TemporaryDirectory() as t:
                    tmp=Path(t)
                    try:
                        checked=source_check(z,row,tmp)
                    except (AssertionError,ValueError,KeyError,OSError,tarfile.TarError,zipfile.BadZipFile) as exc:
                        checked={"archive_sha256_verified":False,"recipe_sha256_verified":False,
                                 "source_metadata":"SOURCE_ARCHIVE_REVIEW_ERROR","error":str(exc)}
                    evidence=[]
                    for pkg in row["package_rows"]:
                        try:
                            evidence.append(package_evidence(pkg,row["recipe_sha256"],home,tmp))
                        except (AssertionError,OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
                            evidence.append({"name":pkg["name"],"version":pkg["version"],
                                "status":"BINARY_METADATA_REVIEW_ERROR","error":str(exc),
                                "correspondence_review_complete":False})
                        finally:
                            for f in ("binary.pkg","binary.sig"):
                                (tmp/f).unlink(missing_ok=True)
                    r={"base":row["base"],"version":row["version"],"sha256":row["sha256"],
                       "artifact_id":artifact["id"],"artifact_member":row["artifact_member"],
                       "recipe_sha256":row["recipe_sha256"],**checked,"binary_evidence":evidence,
                       "correspondence_review_complete":False,"release_approved":False}
                    results.append(r)
                    print(json.dumps({"base":r["base"],"version":r["version"],
                          "archive_verified":checked["archive_sha256_verified"],"binary_statuses":{x["name"]:x["status"] for x in evidence}},
                          sort_keys=True),flush=True)
                    write(out/"RESULTS.json",{"shard":plan["shard"],"results":results,
                        "release_approved":False})
        path.unlink()
    assert len(results)==sum(len(g["sources"]) for g in plan["groups"])
if __name__=="__main__":
    main()
