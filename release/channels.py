#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Immutable local channel staging; never uploads, installs trust or publishes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

PACKAGES = (
    "linux-opiarch-7.3.8-1-aarch64.pkg.tar.zst",
    "opiarch-kernel-hooks-1-1-any.pkg.tar.zst",
    "uboot-opiarch-2026.01-1-aarch64.pkg.tar.zst",
)
DATABASES = ("opiarch.db.tar.gz", "opiarch.files.tar.gz")
ALIASES = {"opiarch.db": DATABASES[0], "opiarch.files": DATABASES[1],
           "opiarch.db.sig": DATABASES[0]+".sig", "opiarch.files.sig": DATABASES[1]+".sig"}
PAYLOAD = tuple(sorted((*PACKAGES, *DATABASES,
                        *(n+".sig" for n in PACKAGES+DATABASES), *ALIASES)))
GATES = ("physical_acceptance", "security_license_acceptance", "upgrade_rollback_acceptance",
         "owner_release_approval")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"not a regular file: {path}")
    return path


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2)+"\n")


def gpg(home, *args):
    return subprocess.check_output(["gpg", "--homedir", str(home), "--batch", *args], text=True)


class Verifier:
    def __init__(self, home, key, fingerprint):
        if not re.fullmatch(r"[0-9A-F]{40}", fingerprint):
            raise ValueError("full uppercase fingerprint required")
        self.home, self.fp = home, fingerprint
        self.home.mkdir(mode=0o700)
        key = regular(key)
        rows = gpg(home, "--with-colons", "--show-keys", str(key)).splitlines()
        primaries = [row for row in rows if row.startswith("pub:")]
        fprs = [row.split(":")[9] for row in rows if row.startswith("fpr:")]
        if len(primaries) != 1 or not fprs or fprs[0] != fingerprint:
            raise ValueError("external public key fingerprint mismatch")
        gpg(home, "--import", str(key))

    def verify(self, path, sig):
        result = gpg(self.home, "--status-fd", "1", "--verify", str(regular(sig)), str(regular(path)))
        valid = [s.split() for s in result.splitlines() if s.startswith("[GNUPG:] VALIDSIG ")]
        if len(valid) != 1 or self.fp not in (valid[0][2], valid[0][-1]):
            raise ValueError("unexpected signature identity")
        if any(s.startswith(("[GNUPG:] EXPKEYSIG ", "[GNUPG:] REVKEYSIG ",
                             "[GNUPG:] EXPSIG ")) for s in result.splitlines()):
            raise ValueError("expired or revoked signature")


def payload_hashes(path):
    return {n: sha(regular(path/n)) for n in PAYLOAD}


def verify_payload(path, verifier):
    for name in PACKAGES+DATABASES:
        verifier.verify(path/name, path/(name+".sig"))
    for name, actual in ALIASES.items():
        if sha(regular(path/name)) != sha(regular(path/actual)):
            raise ValueError("alias mismatch")
    return payload_hashes(path)


def prepare(stage, output, fingerprint, release, mode):
    """Prepare a fresh testing snapshot. Owner must sign inventory afterwards."""
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.]+)?", release):
        raise ValueError("invalid release identifier")
    if mode not in ("engineering", "release"):
        raise ValueError("invalid mode")
    if not re.fullmatch(r"[0-9A-F]{40}", fingerprint):
        raise ValueError("invalid fingerprint")
    output.mkdir(parents=False, exist_ok=False)
    for name in PACKAGES+DATABASES:
        for suffix in ("", ".sig"):
            shutil.copyfile(regular(stage/(name+suffix)), output/(name+suffix))
    # Materialize aliases as real files for object storage, not symlinks.
    for name, actual in ALIASES.items():
        shutil.copyfile(output/actual, output/name)
    write_json(output/"snapshot.json", {"schema":1,"release":release,"mode":mode,
               "fingerprint":fingerprint,"files":payload_hashes(output)})


def verify_snapshot(path, verifier):
    meta = regular(path/"snapshot.json")
    verifier.verify(meta, path/"snapshot.json.sig")
    m = json.loads(meta.read_text())
    if (m.get("schema") != 1 or m.get("fingerprint") != verifier.fp
            or m.get("mode") not in ("engineering","release")
            or m.get("files") != verify_payload(path, verifier)):
        raise ValueError("snapshot metadata or payload mismatch")
    expected = set(PAYLOAD) | {"snapshot.json","snapshot.json.sig"}
    if {p.name for p in path.iterdir()} != expected:
        raise ValueError("unexpected files in snapshot")
    return m


def approval_data(path, mode):
    m = json.loads(regular(path/"snapshot.json").read_text())
    if m["mode"] != mode:
        raise ValueError("approval mode mismatch")
    return {"schema":1,"action":"promote-testing-to-stable","mode":mode,
            "release":m["release"],"snapshot_sha256":sha(path/"snapshot.json"),
            "gates":{k:False for k in GATES}}


def promote(source, output, approval, verifier, mode):
    m = verify_snapshot(source, verifier)
    verifier.verify(approval, approval.with_name(approval.name+".sig"))
    expected = approval_data(source, mode)
    expected["gates"] = {k:True for k in GATES}
    if json.loads(regular(approval).read_text()) != expected:
        raise ValueError("signed approval does not authorize this exact snapshot and all gates")
    if m["mode"] != mode:
        raise ValueError("mode mismatch")
    # New generation only, never overwrite a prior stable generation.
    if output.exists() or output.is_symlink():
        raise ValueError("destination generation already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".opiarch-stage-", dir=output.parent) as temp:
        candidate = Path(temp)/"snapshot"
        shutil.copytree(source, candidate)
        verify_snapshot(candidate, verifier)
        # mkdir claim avoids replacing an existing generation. No live endpoint
        # is served by this tool; the caller must publish only after success.
        output.mkdir(exist_ok=False)
        for p in candidate.iterdir():
            shutil.copyfile(p, output/p.name)
        verify_snapshot(output, verifier)
    print("PASS: authorized snapshot copied byte-for-byte; no publication")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    p=sub.add_parser("prepare")
    p.add_argument("stage",type=Path);p.add_argument("output",type=Path)
    p.add_argument("fingerprint");p.add_argument("release");p.add_argument("--mode",choices=("engineering","release"),required=True)
    a=sub.add_parser("approval-template")
    a.add_argument("snapshot",type=Path);a.add_argument("output",type=Path)
    a.add_argument("--mode",choices=("engineering","release"),required=True)
    for action in ("verify","promote"):
        p=sub.add_parser(action)
        p.add_argument("snapshot",type=Path)
        p.add_argument("public_key",type=Path);p.add_argument("fingerprint")
        if action=="promote":
            p.add_argument("approval",type=Path);p.add_argument("output",type=Path)
            p.add_argument("--mode",choices=("engineering","release"),required=True)
    args=parser.parse_args()
    if args.action=="prepare":
        prepare(args.stage,args.output,args.fingerprint,args.release,args.mode)
    elif args.action=="approval-template":
        with args.output.open("x") as f:
            json.dump(approval_data(args.snapshot,args.mode),f,indent=2,sort_keys=True)
            f.write("\n")
    else:
        with tempfile.TemporaryDirectory() as temp:
            verifier=Verifier(Path(temp)/"gpg",args.public_key,args.fingerprint)
            if args.action=="verify":
                print(json.dumps(verify_snapshot(args.snapshot,verifier),indent=2))
            else:
                promote(args.snapshot,args.output,args.approval,verifier,args.mode)


if __name__=="__main__":
    main()
