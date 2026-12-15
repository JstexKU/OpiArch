# SPDX-License-Identifier: GPL-3.0-only
"""Check the shipped wallpaper catalogue and branding package payload."""
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

wallpapers = Path(__file__).resolve().parent
collection = wallpapers / "collection"
catalog = json.loads((collection / "catalog.json").read_text())
assert len(catalog) == 12
assert {p.stem for p in collection.glob("*.webp")} == catalog.keys()
assert {p.stem for p in (collection / "previews").glob("*.webp")} == catalog.keys()
assert sum(p.stat().st_size for p in collection.rglob("*.webp")) < 4 * 1024**2
target = "usr/share/backgrounds/opiarch"
xml = ElementTree.parse(wallpapers.parent / "gnome-background.xml")
gallery = {entry.text for entry in xml.findall(".//filename")}
assert {f"/{target}/collection/{stem}.webp" for stem in catalog} <= gallery
if len(sys.argv) == 2:
    members = set(subprocess.check_output(["bsdtar", "-tf", sys.argv[1]], text=True).splitlines())
    expected = {f"{target}/{p.relative_to(wallpapers)}" for p in wallpapers.glob("*.svg")}
    expected |= {f"{target}/collection/{p.relative_to(collection)}"
                 for p in collection.rglob("*") if p.is_file()}
    assert expected <= members, sorted(expected - members)
print("PASS: stock wallpaper files, 12 gallery entries, 12 previews and package size")
