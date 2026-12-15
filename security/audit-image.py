#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Read-only inventory of a verified, mounted engineering image. No secrets emitted."""
import argparse
import errno
import json
import os
from pathlib import Path
import stat
import re

def desc_fields(path):
    fields = {}
    key = None
    for line in path.read_text().splitlines():
        if line.startswith("%") and line.endswith("%"):
            key = line[1:-1]
            fields[key] = []
        elif line and key:
            fields[key].append(line)
    return fields

def packages(root):
    result = []
    for path in sorted((root/"var/lib/pacman/local").glob("*/desc")):
        d=desc_fields(path)
        row={k.lower():d.get(k,[""])[0] for k in ("NAME","VERSION","BASE","ARCH")}
        if not row["name"] or not row["version"]:
            raise ValueError("invalid Pacman metadata")
        row["licenses"]=d.get("LICENSE",[])
        row["depends"]=d.get("DEPENDS",[])
        # Pacman omits REASON for explicitly installed packages (default 0).
        row["reason"]=d.get("REASON",["0"])[0]
        result.append(row)
    if not result or len({p["name"] for p in result})!=len(result):
        raise ValueError("missing or duplicate package metadata")
    return result

def desktop_policy(pkg, variant):
    """Allow only documented required GNOME dependencies in Touch, not explicit installs."""
    by_name={p["name"]:p for p in pkg}
    names=set(by_name)
    findings=[]
    evidence=[]
    for name in sorted(names & {"plasma-meta","plasma-desktop","xfce4-session","xfwm4"}):
        findings.append("UNEXPECTED_DESKTOP_PREINSTALLED:"+name)
    phosh_deps={re.split(r"[<>=]",d,1)[0] for d in by_name.get("phosh",{}).get("depends",[])}
    for name in sorted(names & {"gnome-shell","gnome-session"}):
        p=by_name[name]
        if variant=="touch" and name in phosh_deps and p.get("reason")=="1":
            evidence.append({"name":name,"version":p["version"],"required_by":"phosh","reason":"dependency"})
        else:
            findings.append("UNEXPECTED_DESKTOP_PREINSTALLED:"+name)
    if variant=="base":
        for name in sorted(names & {"phosh","phoc","gdm","sddm","lightdm"}):
            findings.append("UNEXPECTED_DESKTOP_PREINSTALLED:"+name)
    return findings,evidence


def kernel_package_findings(names, policy):
    if policy not in {"engineering", "official-alpha"}:
        raise ValueError("unsupported image kernel policy")
    required = {"linux-opiarch", "opiarch-kernel-hooks", "uboot-opiarch",
                "openssh", "networkmanager"}
    findings = [] if required <= names else ["MANDATORY_PACKAGE_MISSING"]
    if policy == "official-alpha" and "linux-aarch64" in names:
        findings.append("FORBIDDEN_STOCK_KERNEL")
    return findings


def audit(root, variant, kernel_policy="engineering"):
    findings=[]
    def check(ok, code):
        if not ok:
            findings.append(code)
    check(root.is_dir(), "ROOT_MISSING")
    pkg=packages(root)
    names={p["name"] for p in pkg}
    findings.extend(kernel_package_findings(names, kernel_policy))
    check(variant!="touch" or {"phosh","phoc"} <= names,"TOUCH_PACKAGE_MISSING")
    desktop_findings, desktop_dependencies=desktop_policy(pkg,variant)
    findings.extend(desktop_findings)
    default=(root/"usr/share/opiarch/default-desktop").read_text().strip()
    check(default==("cli" if variant=="base" else "phosh"),"UNEXPECTED_DEFAULT_PROFILE")
    sessions=sorted(str(p.relative_to(root)) for folder in ("usr/share/wayland-sessions","usr/share/xsessions")
                    for p in (root/folder).glob("*.desktop") if p.is_file())
    check(variant!="touch" or "usr/share/wayland-sessions/phosh.desktop" in sessions,
          "PHOSH_SESSION_MISSING")
    for p in pkg:
        check(p["arch"] in ("aarch64","any"),"UNEXPECTED_ARCH:"+p["name"])
    passwd=(root/"etc/passwd").read_text().splitlines()
    accounts=[x.split(":") for x in passwd]
    check(sum(x[2]=="0" for x in accounts)==1,"EXTRA_UID_ZERO")
    check(not any(1000<=int(x[2])<65534 for x in accounts),"PRECONFIGURED_USER")
    shadow=[x.split(":") for x in (root/"etc/shadow").read_text().splitlines()]
    check(len([x for x in shadow if x[0]=="root" and x[1]=="!"])==1,"ROOT_NOT_LOCKED")
    check(all(x[1].startswith(("!","*")) for x in shadow),"UNLOCKED_OR_EMPTY_PASSWORD")
    check((root/"etc/machine-id").is_file() and (root/"etc/machine-id").stat().st_size==0,"MACHINE_ID_PRESENT")
    for rel in ("etc/pacman.d/gnupg","root/.ssh","root/.gnupg","root/.bash_history",
                "var/lib/systemd/random-seed","var/lib/opiarch/admin-ready","var/lib/opiarch/pending-admin",
                "var/lib/opiarch/setup-complete","var/lib/opiarch/bootstrap-attempted",
                "boot/opiarch-bootstrap.hash","boot/opiarch-bootstrap.pub","boot/opiarch-bootstrap.allow-shared",
                "var/lib/opiarch/bootstrap-authorized-key",
                "etc/opiarch/backup.json","etc/opiarch/backup-credentials",
                "etc/opiarch/repository-owner.asc","etc/opiarch/repository-owner.fingerprint",
                "var/lib/opiarch/backup","var/lib/opiarch-backup-status.json"):
        p=root/rel
        check(not p.exists() and not p.is_symlink(),"IDENTITY_OR_SECRET_PATH:"+rel)
    check(not list((root/"etc/ssh").glob("ssh_host_*")),"SSH_HOST_KEY_PRESENT")
    for rel in ("home","etc/NetworkManager/system-connections","var/lib/NetworkManager","var/lib/bluetooth"):
        p=root/rel
        if p.is_dir():
            check(not any(p.iterdir()),"NONEMPTY_PRIVATE_STATE:"+rel)
    for rel in ("usr/bin/opiarch-firstboot","usr/lib/opiarch/firstboot-core.py",
                "usr/bin/opiarch-desktop","usr/bin/opiarch-storage","usr/bin/opiarch-install",
                "usr/bin/opiarch-boot","usr/share/opiarch/packages.json","usr/share/opiarch/desktop-profiles.json",
                "etc/systemd/system/opiarch-bootstrap.service"):
        p=root/rel
        if p.is_file() and not p.is_symlink():
            s=p.stat()
            check(s.st_uid==0 and s.st_gid==0 and not s.st_mode & 0o022,"UNSAFE_PRIVILEGED_FILE:"+rel)
        else:
            check(False,"MISSING_PRIVILEGED_FILE:"+rel)
    sudo=(root/"usr/bin/sudo").stat()
    check(sudo.st_uid==0 and sudo.st_gid==0 and stat.S_IMODE(sudo.st_mode)==0o4755,"SUDO_MODE")
    sh=(root/"etc/shadow").stat()
    check(sh.st_uid==0 and not sh.st_mode & 0o007,"SHADOW_PERMISSIONS")
    check((root/"etc/systemd/system/sshd.service.d/opiarch.conf").is_file(),"SSH_BOOTSTRAP_DEPENDENCY_MISSING")
    check(not (root/"etc/systemd/system/display-manager.service").is_symlink(),"DISPLAY_MANAGER_BEFORE_SETUP")
    capabilities=[]; privileged=[]; writable=[]
    for base,dirs,fnames in os.walk(root/"usr",followlinks=False):
        for name in fnames:
            p=Path(base)/name
            s=p.lstat()
            if not stat.S_ISREG(s.st_mode):
                continue
            rel=str(p.relative_to(root))
            if s.st_mode & (stat.S_ISUID|stat.S_ISGID):
                privileged.append({"path":rel,"mode":oct(stat.S_IMODE(s.st_mode)),"uid":s.st_uid,"gid":s.st_gid})
                check(not s.st_mode & 0o022,"WRITABLE_PRIVILEGED_FILE:"+rel)
            if s.st_mode & 0o002:
                writable.append(rel)
            try:
                cap=os.getxattr(p,"security.capability",follow_symlinks=False)
                capabilities.append({"path":rel,"xattr_hex":cap.hex()})
            except OSError as e:
                if e.errno not in (errno.ENODATA,errno.ENOTSUP):
                    raise
    logs=[p for p in (root/"var/log").rglob("*") if not p.is_symlink() and p.is_file()]
    # Only counts, never read/log credentials or personal contents.
    return {"schema":1,"variant":variant,"kernel_policy":kernel_policy,"package_count":len(pkg),"packages":pkg,
            "license_metadata_missing":[p["name"] for p in pkg if not p["licenses"]],
            "default_desktop":default,"desktop_dependencies":desktop_dependencies,"available_session_descriptors":sessions,
            "license_directories":sorted(p.name for p in (root/"usr/share/licenses").iterdir()) if (root/"usr/share/licenses").is_dir() else [],
            "setid_files":privileged,"file_capabilities":capabilities,"world_writable_usr_files":writable,
            "nonempty_log_count":sum(p.stat().st_size>0 for p in logs),
            "blocking_findings":findings,
            "limitations":["license labels are not redistribution approval",
                           "capability inventory is not proof of original package metadata preservation",
                           "physical service exposure and historical secret scan not assessed"]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path);p.add_argument("variant",choices=("base","touch"))
    p.add_argument("output",type=Path)
    p.add_argument("--kernel-policy", choices=("engineering", "official-alpha"), default="engineering")
    a=p.parse_args()
    result=audit(a.root,a.variant,a.kernel_policy)
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:result[k] for k in ("variant","package_count","license_metadata_missing","nonempty_log_count","default_desktop","desktop_dependencies","available_session_descriptors","blocking_findings")},indent=2))
    print("Inventory produced; release not authorized.")
    return int(bool(result["blocking_findings"]))

if __name__=="__main__":
    raise SystemExit(main())
