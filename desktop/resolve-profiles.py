#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Repository resolution only; run in a disposable ARM64 container."""
import json
from pathlib import Path
import subprocess

out = {}
for profile in ("cli", "phosh", "plasma", "gnome", "xfce"):
    plan = json.loads(subprocess.check_output(
        ["/usr/bin/opiarch-desktop", "plan", "--profile", profile], text=True))
    packages = plan["packages"]
    if not packages:
        out[profile] = {"resolved": True, "packages": [], "detail": "no additional packages"}
        continue
    proc = subprocess.run(["pacman", "-Sp", "--noconfirm", "--needed",
                           "--print-format", "%n %v", *packages],
                          capture_output=True, text=True, timeout=180)
    out[profile] = {"resolved": proc.returncode == 0, "packages": packages,
                    "detail": (proc.stdout + proc.stderr).strip()}
print(json.dumps(out, indent=2))
if not out["cli"]["resolved"] or not out["phosh"]["resolved"]:
    raise SystemExit("mandatory profile resolution failed")
