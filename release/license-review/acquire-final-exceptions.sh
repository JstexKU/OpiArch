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
# Only two explicitly reviewed exceptions remain. Do not modify PKGBUILD,
# disable signature verification, or accept a different source hash.
export SRCDEST=/tmp/downloads SRCPKGDEST=/output BUILDDIR=/tmp/build PKGDEST=/tmp/pkg
ulimit -f 32768
download() {
    curl -fL --proto '=https' --proto-redir '=https' --connect-timeout 15 \
        --max-time 120 --retry 1 --max-filesize 16777216 "$1" -o "$2"
}
case "$base:$version" in
    libgcrypt:1.12.4-1)
        expected=d77f68f48879510e79a2f65977ccc68981781ea0923e5bdffac2a193ea3d660e
        signer=AC8E115BF73E2D8D47FA9908E98E9B2D19C6C8BD
        name=libgcrypt-1.12.4.tar.bz2
        grep -Fx "	sha256sums = $expected" /output/SRCINFO
        grep -Fx "	validpgpkeys = 6DAA6E64A76D2840571B4902528897B826403ADA" /output/SRCINFO
        download "https://gnupg.org/ftp/gcrypt/libgcrypt/$name" "/tmp/downloads/$name"
        download "https://gnupg.org/ftp/gcrypt/libgcrypt/$name.sig" "/tmp/downloads/$name.sig"
        printf '%s  %s\n' "$expected" "/tmp/downloads/$name" | sha256sum -c -
        download https://gnupg.org/signature_key.asc /tmp/official-signing-keys.asc
        gpg --batch --import /tmp/official-signing-keys.asc
        gpg --batch --with-colons --fingerprint "$signer" | grep -F ":$signer:"
        gpg --batch --status-fd 1 --verify "/tmp/downloads/$name.sig" "/tmp/downloads/$name" > /tmp/verify.status
        cat /tmp/verify.status
        awk -v f="$signer" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==f || $NF==f) {ok=1} END {exit !ok}' /tmp/verify.status
        if grep -E '^\[GNUPG:\] (BADSIG|ERRSIG|REVKEYSIG|EXPKEYSIG|EXPSIG|KEYEXPIRED|SIGEXPIRED) ' /tmp/verify.status; then exit 45; fi
        gpg --batch --armor --export "$signer" > /output/upstream-signing-key.asc
        test -s /output/upstream-signing-key.asc
        # Package source material directly, retaining the exact original
        # recipe tree, not a recipe with a silently widened key allowlist.
        mkdir /tmp/package
        cp -a /tmp/recipe /tmp/package/libgcrypt
        cp /output/SRCINFO /tmp/package/libgcrypt/.SRCINFO
        cp /tmp/downloads/"$name"{,.sig} /tmp/package/libgcrypt/
        tar -C /tmp/package -czf /output/libgcrypt-1.12.4-1.src.tar.gz libgcrypt
        python3 - "$expected" "$signer" <<'PY'
import json, sys
from pathlib import Path
Path("/output/upstream-verification.json").write_text(json.dumps({
    "sha256": sys.argv[1], "signer": sys.argv[2],
    "original_recipe_key_allowlist_passed": False,
    "original_recipe_sha256_check_passed": True,
    "official_upstream_signature_passed": True,
    "official_key_reference": "https://gnupg.org/signature_key.html",
    "release_announcement": "https://lists.gnupg.org/pipermail/gnupg-announce/2026q3/000510.html",
    "gpg_status": Path("/tmp/verify.status").read_text()
}, indent=2) + "\n")
PY
        ;;
    libnewt:0.52.25-2)
        name=newt-r0-52-25.tar.gz
        # The former Pagure project migrated to GitLab. Its release tarball
        # may differ from the old generated tag archive: require recipe checks.
        # Save a candidate separately only if exact verification is impossible.
        release=https://gitlab.com/newt-ui/newt/-/releases/0.52.25/downloads/newt-0.52.25.tar.gz
        for url in \
            https://gitlab.com/newt-ui/newt/-/archive/r0-52-25/newt-r0-52-25.tar.gz \
            https://gitlab.com/newt-ui/newt/-/archive/0.52.25/newt-0.52.25.tar.gz \
            "$release" \
            https://sources.buildroot.net/newt/newt-0.52.25.tar.gz; do
            if download "$url" "/tmp/downloads/$name"; then
                if makepkg --verifysource --nodeps --noconfirm --ignorearch; then
                    makepkg --allsource --nodeps --noconfirm --ignorearch
                    exit 0
                fi
                rm -f "/tmp/downloads/$name"
            fi
        done
        # Try recreating the old Pagure git archive with the exact tag prefix.
        # No substitution of the current branch, no relaxation of checksums.
        git init --bare /tmp/newt.git
        for tag in r0-52-25 0.52.25; do
            if timeout 90 git -C /tmp/newt.git fetch --depth=1 --no-tags \
                https://gitlab.com/newt-ui/newt.git "refs/tags/$tag:refs/tags/$tag"; then
                git -C /tmp/newt.git rev-parse "refs/tags/$tag^{commit}"
                for prefix in newt-r0-52-25/ newt-0.52.25/; do
                    git -C /tmp/newt.git archive --format=tar --prefix="$prefix" "refs/tags/$tag" > /tmp/newt.tar
                    for level in 1 6 9; do
                        gzip -n "-$level" -c /tmp/newt.tar > "/tmp/downloads/$name"
                        if makepkg --verifysource --nodeps --noconfirm --ignorearch; then
                            makepkg --allsource --nodeps --noconfirm --ignorearch
                            exit 0
                        fi
                    done
                done
            fi
        done
        if download "$release" /output/alternate-upstream.tar.gz; then
            python3 - "$release" <<'PY'
import hashlib, json, sys
from pathlib import Path
p = Path("/output/alternate-upstream.tar.gz")
Path("/output/alternate-source.json").write_text(json.dumps({
    "url": sys.argv[1], "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    "historical_recipe_checksum_verified": False,
    "release_approved": False
}, indent=2) + "\n")
PY
        fi
        exit 46
        ;;
    *) exit 47 ;;
esac
