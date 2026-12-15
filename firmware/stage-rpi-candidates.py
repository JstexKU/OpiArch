#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Fetch pinned Wi-Fi/BT alternatives for owner-only validation."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def stage(destination):
    data = json.loads((ROOT / "ap6256-provenance.json").read_text())
    selected = {"brcmfmac43456-sdio.bin": "rpi_wifi", "BCM4345C5.hcd": "rpi_bt"}
    if destination.exists() or destination.is_symlink() or destination.resolve().is_relative_to(ROOT.parent):
        raise ValueError("use a new directory outside the checkout")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        work = Path(tmp)
        rows = []
        for record in data["files"]:
            source = selected.get(record["name"])
            if source is None:
                continue
            candidate = next(item for item in record["candidates"] if item["source"] == source)
            upstream = data["sources"][source]
            base = f'repos/{upstream["repository"]}/contents/'
            ref = upstream["revision"]
            payload = subprocess.check_output(
                ["gh", "api", "-H", "Accept: application/vnd.github.raw+json",
                 f'{base}{candidate["path"]}?ref={ref}'], timeout=60)
            if len(payload) != candidate["size"] or hashlib.sha256(payload).hexdigest() != candidate["sha256"]:
                raise ValueError("candidate failed pinned identity: " + record["name"])
            name = record["name"]
            (work / name).write_bytes(payload)
            notice = upstream["license_evidence"]
            (work / (name + ".copyright")).write_bytes(subprocess.check_output(
                ["gh", "api", "-H", "Accept: application/vnd.github.raw+json",
                 f"{base}{notice}?ref={ref}"], timeout=60))
            rows.append(f'{candidate["sha256"]}  {name}\n')
        (work / "SHA256SUMS").write_text("".join(rows))
        destination.mkdir(mode=0o700)
        for file in work.iterdir():
            file.rename(destination / file.name)


if __name__ == "__main__":
    if len(sys.argv) != 2 or os.environ.get("GITHUB_ACTIONS") == "true":
        sys.exit("usage on owner workstation: stage-rpi-candidates.py NEW_PRIVATE_DIRECTORY")
    stage(Path(sys.argv[1]))
