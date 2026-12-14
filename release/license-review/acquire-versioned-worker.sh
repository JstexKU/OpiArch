#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Disposable unprivileged container; never build, install or execute packaged code.
# PKGBUILD is shell code, so even metadata and source acquisition stay here.
set -euo pipefail
export LC_ALL=C HOME=/tmp/home GNUPGHOME=/tmp/gnupg
umask 022
test "$(id -u)" = 1000
test "$(uname -m)" = aarch64
test "$#" = 3
base=$1
version=$2
packages=$3
mkdir -m700 "$HOME" "$GNUPGHOME"
mkdir /tmp/recipe /tmp/downloads /tmp/build /tmp/pkg
cd /tmp/recipe
bsdtar -xf /input/recipe.tar.gz
test -f PKGBUILD && test ! -L PKGBUILD
timeout 25 makepkg --printsrcinfo > /output/SRCINFO
python3 - "$base" "$version" "$packages" <<'PY'
import sys
from pathlib import Path
base, version, packages = sys.argv[1:]
fields = {}
names = set()
for line in Path("/output/SRCINFO").read_text().splitlines():
    key, sep, value = line.strip().partition(" = ")
    if not sep:
        continue
    if key == "pkgname":
        names.add(value)
    elif key in ("pkgbase", "pkgver", "pkgrel", "epoch"):
        fields.setdefault(key, value)
epoch = fields.get("epoch", "0")
actual = (epoch + ":" if epoch != "0" else "") + fields.get("pkgver", "") + "-" + fields.get("pkgrel", "")
if fields.get("pkgbase") != base or actual != version or not set(packages.split(",")).issubset(names):
    print("RECIPE_IDENTITY_MISMATCH", fields, sorted(names), flush=True)
    raise SystemExit(41)
PY
while read -r fingerprint; do
    [[ "$fingerprint" =~ ^[a-fA-F0-9]{40}$ ]] || exit 42
    for server in hkps://keyserver.ubuntu.com hkps://keys.openpgp.org hkps://pgp.mit.edu; do
        if timeout 25 gpg --batch --keyserver "$server" --recv-keys "$fingerprint"; then
            if gpg --batch --with-colons --fingerprint "$fingerprint" | grep -iF ":$fingerprint:"; then break; fi
        fi
    done
    # makepkg will still verify every declared signature and checksum.
done < <(awk '$1=="validpgpkeys" && $2=="=" {print $3}' /output/SRCINFO | sort -u)
export SRCDEST=/tmp/downloads SRCPKGDEST=/output BUILDDIR=/tmp/build PKGDEST=/tmp/pkg
# Prevent unbounded output files and do not use --skipchecksums or --skippgpcheck.
ulimit -f 786432
makepkg --allsource --nodeps --noconfirm --ignorearch
