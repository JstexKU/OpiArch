#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Explicit ALARM mirror reachability/latency ranking; never changes signature policy."""
import concurrent.futures
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

SOURCE = Path("/etc/opiarch/mirrors")
DEST = Path("/etc/pacman.d/mirrorlist")
REPOS = ("core", "extra", "alarm", "aur")


def probe(server):
    elapsed = 0.0
    for repo in REPOS:
        url = server.replace("$arch", "aarch64").replace("$repo", repo) + "/" + repo + ".db"
        result = subprocess.run(["curl", "--head", "--fail", "--silent", "--show-error",
                                 "--location", "--proto", "=http,https", "--proto-redir", "=http,https",
                                 "--connect-timeout", "4", "--max-time", "8",
                                 "--output", "/dev/null", "--write-out", "%{time_total}", url],
                                text=True, capture_output=True)
        if result.returncode:
            return None
        try:
            elapsed += float(result.stdout)
        except ValueError:
            return None
    return elapsed, server


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run via sudo")
    servers = [line.strip() for line in SOURCE.read_text().splitlines() if line.strip()]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        ranked = sorted(item for item in pool.map(probe, servers) if item is not None)
    if not ranked:
        raise SystemExit("No complete mirror passed. Existing mirrorlist retained.")
    backup = DEST.with_suffix(".opiarch-backup")
    if not backup.exists():
        shutil.copy2(DEST, backup)
    fd, temp = tempfile.mkstemp(dir=DEST.parent, prefix=".opiarch-mirrors-")
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write("# OpiArch: reachable ALARM mirrors, sorted by database HEAD latency.\n")
            for elapsed, server in ranked:
                print(f"{elapsed:.2f}s {server}")
                stream.write(f"Server = {server}\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, DEST)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("Mirrorlist updated; run a full pacman -Syu. Latency is not package throughput or freshness.")


if __name__ == "__main__":
    main()
