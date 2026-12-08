#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Conservative screening, not an ARM-specific vulnerability verdict."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

def vercmp(a,b):
    return int(subprocess.check_output(["vercmp",a,b],text=True).strip())

def screen(inventory,feed,compare=vercmp):
    if not isinstance(feed,list) or len(feed)<1:
        raise ValueError("empty or invalid advisory feed")
    index={}
    for entry in feed:
        if not isinstance(entry.get("packages"),list):
            raise ValueError("invalid advisory record")
        for name in entry["packages"]:
            index.setdefault(name,[]).append(entry)
    hits=[]; not_mapped=[]
    for pkg in inventory["packages"]:
        name=pkg["name"]
        # Never infer x86 kernel fixes for either ARM kernel or vendor U-Boot.
        if name in {"linux-opiarch","linux-aarch64","uboot-opiarch","opiarch-kernel-hooks"}:
            not_mapped.append({"name":name,"reason":"custom or ARM-specific; manual upstream review"})
            continue
        groups={e["name"]:e for key in (name,pkg.get("base","")) for e in index.get(key,[])}
        if not groups:
            not_mapped.append({"name":name,"reason":"no matching Arch advisory group; not proof of safety"})
        for e in groups.values():
            fixed=e.get("fixed"); affected=e.get("affected")
            if e.get("status")=="Not affected":
                continue
            if fixed and compare(pkg["version"],fixed)>=0:
                continue
            # Older than the recorded affected version is not proof of safety.
            hits.append({"package":name,"version":pkg["version"],"group":e["name"],
                         "severity":e.get("severity"),"status":e.get("status"),
                         "affected":affected,"fixed":fixed,"issues":e.get("issues",[]),
                         "assessment":"requires ARM/upstream applicability and backport review"})
    return {"schema":1,"source":"https://security.archlinux.org/all.json",
            "scope":"Arch package names/versions only; no ARM-specific guarantee",
            "potential_findings":hits,"unmapped":not_mapped}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inventory",type=Path);p.add_argument("feed",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    feed=a.feed.read_bytes()
    result=screen(json.loads(a.inventory.read_text()),json.loads(feed))
    result["feed_sha256"]=hashlib.sha256(feed).hexdigest()
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(f"Advisory screening: {len(result['potential_findings'])} candidate groups; {len(result['unmapped'])} packages without applicable mapping; manual review required")

if __name__=="__main__":
    main()
