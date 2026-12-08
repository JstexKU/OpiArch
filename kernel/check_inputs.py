# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import argparse
import hashlib
import re
import sys

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--require-tarball", action="store_true")
args = parser.parse_args()
names = ["linux-7.3.8.tar.xz", "config-final", "rockchip-pcie-fix.patch", "linux-opiarch.preset"]
reference_names = [names[0], "config-original", names[1], names[2]]

def read_manifest(filename, expected):
    rows = (root / filename).read_text().splitlines()
    if len(rows) != len(expected):
        sys.exit("Wrong manifest length: " + filename)
    result = {}
    for row, name in zip(rows, expected):
        if not re.fullmatch(r"[a-f0-9]{64}  " + re.escape(name), row):
            sys.exit("Invalid manifest entry: " + name)
        result[name] = row[:64]
    return result

sources = read_manifest("sources.sha256", names)
reference = read_manifest("reference.sha256", reference_names)
for name in set(sources) & set(reference):
    if sources[name] != reference[name]:
        sys.exit("Reference/source hash mismatch: " + name)
for name, digest in {**sources, **reference}.items():
    path = root / name
    if name == names[0] and not path.exists() and not args.require_tarball:
        print("Linux tarball absent: source archive not verified in this run")
        continue
    if not path.is_file():
        sys.exit("Missing input: " + name)
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != digest:
        sys.exit("Checksum mismatch: " + name)
    print("SHA256 OK: " + name)

recipe = (root / "PKGBUILD").read_text()
match = re.search(r"^sha256sums=\(([^)]*)\)", recipe, re.M | re.S)
if not match or re.findall(r"'([a-f0-9]{64})'", match[1]) != list(sources.values()):
    sys.exit("PKGBUILD hashes differ from manifest")
if "CONFIG_LOCALVERSION=\"-opiarch-pciefix\"" not in (root / "config-final").read_text().splitlines():
    sys.exit("Unexpected kernel local version")
print("Local input checks passed; upstream signature verification remains a separate gate")
