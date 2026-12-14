#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a private makepkg build from the owner's working AP6256 files."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile

NAMES = ("brcmfmac43456-sdio.bin", "brcmfmac43456-sdio.clm_blob",
         "brcmfmac43456-sdio.txt", "BCM4345C5.hcd")


def prepare(source, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError("destination must be a new directory")
    for name in NAMES:
        p = source / name
        if p.is_symlink() or not p.is_file() or not 0 < p.stat().st_size <= 4 * 1024**2:
            raise ValueError("expected nonempty regular firmware file: " + name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Stage outside the repository by default; no network or firmware execution.
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "build"
        stage.mkdir(mode=0o700)
        hashes = []
        for name in NAMES:
            p = stage / name
            shutil.copyfile(source / name, p)
            p.chmod(0o600)
            hashes.append(hashlib.sha256(p.read_bytes()).hexdigest())
        inventory = "".join(f"{h}  {n}\n" for n, h in zip(NAMES, hashes))
        identity = hashlib.sha256(inventory.encode()).hexdigest()[:16]
        (stage / "SHA256SUMS").write_text(inventory)
        names = " ".join("'" + n + "'" for n in NAMES)
        sums = " ".join("'" + h + "'" for h in hashes)
        recipe = f"""# Local private firmware build; do not publish.
pkgname=opiarch-firmware-ap6256
pkgver=0.1.{identity}
pkgrel=1
pkgdesc='Local AP6256 firmware for Orange Pi 3B v2.1'
arch=('any')
url='https://github.com/JstexKU/OpiArch'
license=('unknown')
depends=('wireless-regdb')
conflicts=('ap6256-firmware' 'opiarch-firmware')
options=('!strip' '!debug')
source=({names})
sha256sums=({sums})

package() {{
    local name
    for name in "${{source[@]}}"; do
        install -Dm644 "$srcdir/$name" "$pkgdir/usr/lib/firmware/brcm/$name"
    done
}}
"""
        (stage / "PKGBUILD").write_text(recipe)
        (stage / ".gitignore").write_text("*\n")
        # No overwrite; directory must be newly created by this invocation.
        destination.mkdir(mode=0o700)
        try:
            for p in stage.iterdir():
                p.rename(destination / p.name)
        except OSError:
            # Leave any staged evidence for the owner, never remove an external path.
            raise
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(prepare(args.source, args.destination), end="")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    print("Private build prepared; run makepkg as your ordinary user in:")
    print(args.destination.resolve())
    print("No files installed or published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
