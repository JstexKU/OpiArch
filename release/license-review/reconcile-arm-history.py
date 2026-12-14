#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Reconcile previously verified evidence; inspect pinned ALARM history without running recipes."""
import collections
import difflib
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import zipfile

HERE = Path(__file__).resolve().parent
INPUTS = json.loads((HERE / "source-receipts/arm-history-pins.json").read_text())
PINS = INPUTS["artifacts"]
ARM = INPUTS["arm_commit"]
KEY = "68B3537F39A313B3E574D06777193F152BDBE6A6"

def sha(b):
    return hashlib.sha256(b).hexdigest()

def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")

def pinned(root, label):
    p = root / (label + ".zip")
    with p.open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest() == PINS[label]["sha256"]
    z = zipfile.ZipFile(p)
    assert len(set(z.namelist())) == len(z.namelist())
    return z

def git(repo, *args):
    return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL)

def field(text, name):
    values = [line.split(" = ",1)[1] for line in text.splitlines() if line.startswith(name+" = ")]
    assert len(values)==1, name
    return values[0]

def verify_base(root,row):
    assert row["base"] == "base" and row["version"] == "3-3"
    with pinned(root,"base-source") as z:
        blob=z.read(row["artifact_member"])
    assert sha(blob)==row["sha256"]
    with tarfile.open(fileobj=io.BytesIO(blob),mode="r:gz") as t:
        regular = {m.name:t.extractfile(m).read() for m in t if m.isfile()}
    assert set(regular)=={"base/PKGBUILD","base/.SRCINFO"}
    assert sha(regular["base/PKGBUILD"])==row["recipe_sha256"]
    info = regular["base/.SRCINFO"].decode()
    assert field(info,"pkgbase")=="base"
    info = "\n".join(line.strip() for line in info.splitlines())
    assert field(info,"pkgver")=="3" and field(info,"pkgrel")=="3"
    assert field(info,"pkgname")=="base" and field(info,"arch")=="any"
    assert not re.search(r"(?m)^\s*source(?:_\w+)?\s*=",info)
    ev,=row["binary_evidence"]
    assert field(ev["PKGINFO"],"size")=="0"
    return {"archive_sha256_verified":True,"recipe_sha256_verified":True,
            "source_metadata":"SOURCELESS_METAPACKAGE_VERIFIED","regular_payload_members":0}

def alarm_recipes(repo,base):
    # Include deleted/moved recipes reachable from the pinned master. Record
    # actual recipe bytes and the complete containing tree identity.
    found = []
    for section in ("core","extra","community","alarm","aur"):
        path=f"{section}/{base}/PKGBUILD"
        revs=git(repo,"log","--full-history","--format=%H",ARM,"--",path).decode().splitlines()
        for commit in revs:
            try:
                blob=git(repo,"show",f"{commit}:{path}")
                tree=git(repo,"rev-parse",f"{commit}:{section}/{base}").decode().strip()
            except subprocess.CalledProcessError:
                continue
            found.append((commit,path,tree,sha(blob)))
    return found

def compare_recipes(root, candidate, arm_recipe, out, label):
    """Only classify literal, narrowly scoped diffs; never execute PKGBUILD."""
    from urllib.parse import quote
    base=candidate["base"]
    if base=="base":
        with pinned(root,"base-source") as z:
            with tarfile.open(fileobj=io.BytesIO(z.read(candidate["artifact_member"])),mode="r:gz") as t:
                original=t.extractfile("base/PKGBUILD").read()
    else:
        refs=[candidate.get("recipe_commit"),candidate.get("recipe_tag"),
              candidate["version"].replace(":","-"),candidate["version"].split(":",1)[-1]]
        original=None
        for ref in dict.fromkeys(x for x in refs if x):
            url=f"https://gitlab.archlinux.org/archlinux/packaging/packages/{quote(base,safe='')}/-/raw/{quote(ref,safe='')}/PKGBUILD"
            p=subprocess.run(["curl","-fsSL","--connect-timeout","8","--max-time","20",
                              "--max-filesize","1048576","--proto","=https","--proto-redir","=https",url],
                             capture_output=True)
            if p.returncode==0 and sha(p.stdout)==candidate["recipe_sha256"]:
                original=p.stdout
                break
        if original is None:
            return "CANDIDATE_RECIPE_BYTES_UNAVAILABLE_FOR_DIFF"
    assert sha(original)==candidate["recipe_sha256"]
    if original==arm_recipe:
        return "IDENTICAL_RECIPE_BYTES"
    before=original.decode("utf-8",errors="replace").splitlines(keepends=True)
    after=arm_recipe.decode("utf-8",errors="replace").splitlines(keepends=True)
    (out/(label+".diff")).write_text("".join(difflib.unified_diff(before,after,fromfile="Arch",tofile="ARM")))
    # Only literal single-line arch declarations can be excluded. Changes to
    # sources, patches, dependencies, functions or comments remain visible.
    arch=re.compile(r"^arch=\((?:[ '\"A-Za-z0-9_+-]+)\)\s*$")
    def omit_arch(lines):
        matched=[line for line in lines if arch.fullmatch(line)]
        if len(matched)!=1:
            return None
        return [line for line in lines if not arch.fullmatch(line)]
    a,b=omit_arch(before),omit_arch(after)
    if a is not None and b is not None and a==b:
        return "ONLY_LITERAL_ARCH_DECLARATION_DIFFERS"
    return "OTHER_RECIPE_DIFFERENCES_REQUIRE_REVIEW"

def classify_licences(labels):
    # These flags drive human review only, including mixed/dual expressions.
    combined=" ".join(labels)
    flags=[]
    if re.search(r"(?i)(?<![A-Za-z])(?:AGPL|GPL|LGPL|GFDL)(?![A-Za-z])",combined):
        flags.append("GNU_COPYLEFT_OR_DOCUMENTATION")
    if re.search(r"(?i)\b(?:MPL|CDDL|EPL)\b",combined):
        flags.append("FILE_OR_COMPONENT_COPYLEFT")
    if re.search(r"(?i)\b(?:OFL|CC-BY-SA)\b",combined):
        flags.append("FONT_OR_SHAREALIKE")
    if re.search(r"(?i)\b(?:MIT|BSD|ISC|Apache|Zlib|0BSD|BSL|Unlicense)\b",combined):
        flags.append("PERMISSIVE_NOTICE_REVIEW")
    if re.search(r"(?i)custom|proprietary|unknown|LicenseRef",combined) or not labels:
        flags.append("CUSTOM_OR_UNSPECIFIED_REVIEW")
    if not flags:
        flags.append("OTHER_TERMS_REVIEW")
    return flags

def main():
    root, repo, out = map(Path,sys.argv[1:])
    assert git(repo,"rev-parse","HEAD").decode().strip()==ARM
    assert git(repo,"rev-parse","--is-shallow-repository").strip()==b"false"
    out.mkdir()
    recipes=out/"arm-recipe-trees"
    recipes.mkdir()
    diffs=out/"recipe-diffs"
    diffs.mkdir()
    with pinned(root,"plan") as z:
        reg=json.loads(z.read("package-obligation-register.json"))
        cat=json.loads(z.read("catalogue.json"))
        expected_shards=[json.loads(z.read(f"shard-{i}.json")) for i in range(10)]
        newt=json.loads(z.read("newt-replacement.json"))
    assert len(reg)==672 and len(cat["sources"])==335
    assert not cat["release_approved"]
    by_name={r["name"]:r for r in reg}
    catalogue={(r["base"],r["version"]):r for r in cat["sources"]}
    all_rows=[]
    for i,sh in enumerate(expected_shards):
        expected={(r["base"],r["version"]):r for g in sh["groups"] for r in g["sources"]}
        with pinned(root,"review-"+str(i)) as z:
            report=json.loads(z.read("RESULTS.json"))
        assert report["shard"]==i and not report["release_approved"]
        assert len(report["results"])==len(expected)
        assert {(r["base"],r["version"]) for r in report["results"]}==set(expected)
        for row in report["results"]:
            candidate=expected[(row["base"],row["version"])]
            assert all(row[k]==candidate[k] for k in ("sha256","recipe_sha256","artifact_member"))
            assert row["artifact_id"]==candidate["artifact"]["id"]
            assert {e["name"] for e in row["binary_evidence"]}==set(candidate["packages"])
            for e in row["binary_evidence"]:
                assert e["version"]==by_name[e["name"]]["version"]
                if e["status"] in ("SIGNED_BINARY_RECIPE_MATCH","SIGNED_BINARY_RECIPE_DIFFERS"):
                    assert KEY in e["signature_status"] and "[GNUPG:] VALIDSIG " in e["signature_status"]
                    assert field(e["BUILDINFO"],"pkgbuild_sha256sum")==e["signed_recipe_sha256"]
                    assert e["candidate_recipe_sha256"]==row["recipe_sha256"]
            if not row["archive_sha256_verified"]:
                row.update(verify_base(root,row))
            assert row["archive_sha256_verified"] and row["recipe_sha256_verified"]
            all_rows.append(row)
    assert len(all_rows)==335 and len({(r["base"],r["version"]) for r in all_rows})==335
    counts=collections.Counter(e["status"] for r in all_rows for e in r["binary_evidence"])
    assert counts=={"SIGNED_BINARY_RECIPE_MATCH":2,"SIGNED_BINARY_RECIPE_DIFFERS":342,
                    "EXACT_SIGNED_BINARY_UNAVAILABLE":47}
    results=[]
    for row in sorted(all_rows,key=lambda r:(r["base"],r["version"])):
        base=row["base"]; version=row["version"]
        assert re.fullmatch(r"[A-Za-z0-9_.+@-]+",base)
        # No speculative transformations of the recipe. A match must be to
        # an actual historical ALARM blob and the signed binary hash.
        history=alarm_recipes(repo,base)
        by_hash=collections.defaultdict(list)
        for commit,path,tree,digest in history:
            by_hash[digest].append((commit,path,tree))
        entries=[]
        for e in row["binary_evidence"]:
            status=e["status"]; matched=[]
            if status=="SIGNED_BINARY_RECIPE_MATCH":
                disposition="ARCHIVE_RECIPE_MATCH_SOURCE_INPUT_REVIEW"
            elif status=="EXACT_SIGNED_BINARY_UNAVAILABLE":
                disposition="HISTORICAL_BINARY_EVIDENCE_MISSING"
            else:
                matched=by_hash.get(e["signed_recipe_sha256"],[])
                if matched:
                    disposition="EXACT_ARM_RECIPE_RECOVERED_SOURCE_INPUT_REVIEW"
                elif history:
                    disposition="ARM_OVERRIDE_HISTORY_EXISTS_EXACT_RECIPE_UNRESOLVED"
                else:
                    disposition="NO_PUBLIC_ARM_OVERRIDE_HISTORY_EXACT_RECIPE_UNRESOLVED"
            tree_receipts=[]
            diff_status=None
            # Save one archive per distinct tree, rather than selecting a
            # potentially wrong patch set just because PKGBUILD is identical.
            seen=set()
            if matched:
                commit,path,_=matched[0]
                arm_recipe=git(repo,"show",f"{commit}:{path}")
                assert sha(arm_recipe)==e["signed_recipe_sha256"]
                diff_status=compare_recipes(root,catalogue[(base,version)],arm_recipe,diffs,base+"-"+e["name"])
            for commit,path,tree in matched:
                if tree in seen: continue
                seen.add(tree)
                dest=recipes/(tree+".tar.gz")
                if not dest.exists():
                    dest.write_bytes(git(repo,"archive","--format=tar.gz",f"{commit}:{PurePosixPath(path).parent}"))
                tree_receipts.append({"commit":commit,"path":path,"tree":tree,
                     "archive":dest.name,"sha256":sha(dest.read_bytes())})
            entries.append({**e,"disposition":disposition,"arm_recipe_trees":tree_receipts,
                 "arm_history_recipe_count":len({h[3] for h in history}),
                 "literal_recipe_diff_class":diff_status,
                 "source_input_equivalence_proven":False,"redistribution_approved":False})
        result={"base":base,"version":version,"source_archive_verified":True,
                "artifact_id":row["artifact_id"],"source_sha256":row["sha256"],
                "candidate_recipe_sha256":row["recipe_sha256"],"binary_review":entries}
        results.append(result)
        print(json.dumps({"base":base,"packages":{e["name"]:e["disposition"] for e in entries}},
                         sort_keys=True),flush=True)
    evidence={e["name"]:e for r in results for e in r["binary_review"]}
    assert len(evidence)==391
    obligations=[]
    for row in reg:
        e=evidence.get(row["name"])
        flags=classify_licences(row["licenses"])
        if row["base"]=="linux-firmware":
            flags.append("FIRMWARE_WHENCE_AND_BLOB_TERMS")
        obligations.append({**row,"license_review_flags":flags,
            "notice_paths_present":{v:bool(p) for v,p in row["notice_paths"].items()},
            "arm_recipe_disposition":e["disposition"] if e else None,
            "redistribution_approved":False})
    totals=collections.Counter(e["disposition"] for e in evidence.values())
    flag_counts=collections.Counter(f for r in obligations for f in r["license_review_flags"])
    write(out/"arm-provenance.json",results)
    write(out/"obligation-register.json",obligations)
    write(out/"newt-replacement.json",newt)
    write(out/"STATUS.json",{"verified_source_archives":335,"binary_evidence":391,
          "package_count":672,"arm_history_commit":ARM,"dispositions":dict(totals),
          "license_review_flags":dict(flag_counts),
          "archive_recipe_tree_count":len(list(recipes.glob("*.tar.gz"))),
          "source_review_complete":False,"release_approved":False})
    print((out/"STATUS.json").read_text())
if __name__=="__main__":
    main()
