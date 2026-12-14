#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Acquire available versioned sourceballs, not executable recipes.
The mirror contains Arch packages, so correspondence to historical ARM binaries
remains subject to review. No success flag constitutes redistribution clearance.
"""
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
from urllib.parse import unquote, urlsplit, quote

MIRRORS = ("https://sources.archlinux.org/sources/packages/",
           "https://eu.edge.kernel.org/archlinux/sources/packages/")
MAX_ONE = 384 * 1024**2
MAX_SHARD = 768 * 1024**2
SAFE = re.compile(r"[A-Za-z0-9_.+@:-]+")

class Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = set()
    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href", "")
        value = unquote(urlsplit(href).path)
        if value.endswith(".src.tar.gz") and SAFE.fullmatch(value):
            self.names.add(value)

def curl(url, destination, limit):
    return subprocess.run(["curl", "-fsSL", "--connect-timeout", "10", "--max-time", "180",
        "--retry", "1", "--max-filesize", str(limit), "--proto", "=https",
        "--proto-redir", "=https", "-o", str(destination), url],
        capture_output=True).returncode == 0

def inspect(path, expected_base, version):
    with tarfile.open(path, "r:gz") as tf:
        recipe = []
        infos = []
        payload = 0
        for member in tf:
            p = PurePosixPath(member.name)
            if p.is_absolute() or ".." in p.parts:
                raise ValueError("unsafe archive member")
            if member.isfile() and len(p.parts) <= 2 and p.name in ("PKGBUILD", ".SRCINFO"):
                if member.size > 1048576:
                    raise ValueError("oversized recipe")
                data = tf.extractfile(member).read()
                (recipe if p.name == "PKGBUILD" else infos).append(data)
            elif member.isfile():
                payload += 1
        if len(recipe) != 1 or len(infos) > 1:
            raise ValueError("ambiguous or missing recipe")
        # .SRCINFO is useful when present. Do not execute PKGBUILD to infer it.
        metadata = "SRCINFO_UNAVAILABLE"
        if infos:
            fields = {}
            for line in infos[0].decode().splitlines():
                k, sep, v = line.strip().partition(" = ")
                if sep and k in ("pkgbase", "pkgver", "pkgrel", "epoch"):
                    fields.setdefault(k, v)
            ver = (fields.get("epoch", "") + ":" if fields.get("epoch", "0") != "0" else "") + fields.get("pkgver", "") + "-" + fields.get("pkgrel", "")
            if fields.get("pkgbase") != expected_base or ver != version:
                raise ValueError("source metadata version/base mismatch")
            metadata = "SRCINFO_MATCH"
        return {"recipe_sha256": hashlib.sha256(recipe[0]).hexdigest(),
                "metadata": metadata, "regular_payload_members": payload}

def main():
    plan, out = map(Path, sys.argv[1:3])
    shard, count = map(int, sys.argv[3:])
    assert 0 <= shard < count
    out.mkdir()
    rows = json.loads(plan.read_text())[shard::count]
    indexes = {}
    for i, mirror in enumerate(MIRRORS):
        dest = out / ("index-" + str(i) + ".html")
        if curl(mirror, dest, 32 * 1024**2):
            index = Index()
            index.feed(dest.read_text(errors="replace"))
            if index.names:
                indexes[mirror] = index.names
        dest.unlink(missing_ok=True)
    if not indexes:
        raise SystemExit("No usable source archive index; cannot claim source availability")
    used = 0
    results = []
    for row in rows:
        base, version = row["base"], row["version"]
        assert SAFE.fullmatch(base) and SAFE.fullmatch(version)
        result = {**row, "status": "NOT_INDEXED", "corresponding_arm_source_proven": False}
        names = list(dict.fromkeys(f"{base}-{v}.src.tar.gz" for v in
                      (version, version.split(":", 1)[-1], version.replace(":", "-"))))
        options = [(mirror, filename) for mirror, files in indexes.items()
                   for filename in names if filename in files]
        if options:
            result["status"] = "DOWNLOAD_UNAVAILABLE_OR_LIMIT"
        for mirror, filename in options:
            budget = min(MAX_ONE, MAX_SHARD - used)
            if budget <= 0:
                result["status"] = "SHARD_SIZE_LIMIT"
                break
            # Escape the epoch separator for portable GitHub artifact paths.
            # The original mirror filename and URL are retained separately.
            dest = out / filename.replace(":", "_epoch_")
            if dest.exists():
                raise ValueError("source archive filename collision")
            if not curl(mirror + quote(filename, safe=".+-"), dest, budget):
                dest.unlink(missing_ok=True)
                continue
            try:
                detail = inspect(dest, base, version)
                size = dest.stat().st_size
                if size > budget:
                    raise ValueError("size limit exceeded")
                with dest.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                used += size
                result.update(detail, status="ARCH_SOURCEBALL_OBTAINED_REVIEW_REQUIRED",
                              filename=dest.name, original_filename=filename, sha256=digest, bytes=size,
                              url=mirror + quote(filename, safe=".+-"))
                break
            except (ValueError, OSError, tarfile.TarError, UnicodeError) as exc:
                dest.unlink(missing_ok=True)
                result.update(status="ARCHIVE_REVIEW_ERROR", error=str(exc))
        print(json.dumps(result, sort_keys=True), flush=True)
        results.append(result)
    (out / "RESULTS.json").write_text(json.dumps({"shard": shard, "shards": count,
        "groups": len(rows), "downloaded_bytes": used, "results": results,
        "source_review_complete": False, "release_approved": False}, indent=2) + "\n")

if __name__ == "__main__":
    main()
