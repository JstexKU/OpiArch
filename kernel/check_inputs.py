# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import re
import hashlib
import sys
root = Path(__file__).resolve().parent
names = ["linux-7.3.8.tar.xz", "config-final", "rockchip-pcie-fix.patch", "linux-opiarch.preset"]
manifest = root / "sources.sha256"
if not manifest.is_file():
    sys.exit("Reference inputs missing: import and review before build")
rows = manifest.read_text().splitlines()
if len(rows) != len(names):
    sys.exit("Wrong manifest length")
for row, name in zip(rows, names):
    if not re.fullmatch(r"[a-f0-9]{64}  " + re.escape(name), row):
        sys.exit("Invalid manifest entry: " + name)
    path = root / name
    # The upstream tarball may be fetched later by makepkg.
    if name == names[0] and not path.exists():
        continue
    if hashlib.sha256(path.read_bytes()).hexdigest() != row[:64]:
        sys.exit("Checksum mismatch: " + name)
print("Input manifest valid; provenance/signature review still required")
