#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Stage exact accepted package bytes, using an explicitly selected signing key.
# No key generation, trust enrollment, upload or live repository changes here.
set -euo pipefail
umask 022
if [[ ${1:-} == --catalog ]]; then
    shift
    exec python3 "$(dirname -- "$0")/generations.py" "$@"
fi
[[ $# == 4 ]]
kernel=$(realpath -e -- "$1")
uboot=$(realpath -e -- "$2")
out=$(realpath -m -- "$3")
fingerprint="$4"
[[ "$fingerprint" =~ ^[0-9A-F]{40}$ ]]
test -n "$GNUPGHOME"
test -d "$GNUPGHOME"
test ! -e "$out" && test ! -L "$out"
(cd "$kernel"; sha256sum -c SHA256SUMS)
(cd "$uboot"; sha256sum -c SHA256SUMS)
test "$(cat "$kernel/git-commit.txt")" = 7ec4f73f75e6ba593d2071e122308febf1396e47
test "$(cat "$kernel/hooks-build-commit.txt")" = 8e12e6ce23c6403c990ba1cab82f9ab6114080ec
test "$(cat "$uboot/package-build-commit.txt")" = f6ec78807ffbbfcd98257893f0aebe94deb6e228
mkdir -p "$(dirname -- "$out")"
mkdir "$out"
# Exactly the three accepted files, never all arbitrary archives from input.
for record in \
    "$kernel|linux-opiarch|7.3.8-1|aarch64" \
    "$kernel|opiarch-kernel-hooks|1-1|any" \
    "$uboot|uboot-opiarch|2026.01-1|aarch64"; do
    IFS='|' read -r dir name version arch <<< "$record"
    pkg="$name-$version-$arch.pkg.tar.zst"
    test -f "$dir/$pkg" && test ! -L "$dir/$pkg"
    test "$(pacman -Qp "$dir/$pkg")" = "$name $version"
    bsdtar -xOf "$dir/$pkg" .PKGINFO > "$out/.pkginfo"
    grep -Fx "pkgname = $name" "$out/.pkginfo"
    grep -Fx "pkgver = $version" "$out/.pkginfo"
    grep -Fx "arch = $arch" "$out/.pkginfo"
    rm "$out/.pkginfo"
    install -m644 "$dir/$pkg" "$out/$pkg"
    cmp "$dir/$pkg" "$out/$pkg"
    gpg --batch --yes --local-user "$fingerprint" --detach-sign --output "$out/$pkg.sig" "$out/$pkg"
done
(
    cd "$out"
    repo-add --sign --key "$fingerprint" --include-sigs opiarch.db.tar.gz ./*.pkg.tar.zst
    for target in ./*.pkg.tar.zst opiarch.db.tar.gz opiarch.files.tar.gz; do
        test -s "$target.sig"
        gpg --batch --status-fd 1 --verify "$target.sig" "$target" > .verify
        awk -v fp="$fingerprint" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' .verify
    done
    rm .verify
    test -e opiarch.db && test -e opiarch.db.sig
    test -e opiarch.files && test -e opiarch.files.sig
    gpg --batch --armor --export "$fingerprint" > signing-public.asc
    printf '%s\n' "$fingerprint" > signing-fingerprint.txt
    sha256sum -- *.pkg.tar.zst *.pkg.tar.zst.sig opiarch.db.tar.gz opiarch.db.tar.gz.sig opiarch.files.tar.gz opiarch.files.tar.gz.sig signing-public.asc signing-fingerprint.txt > SHA256SUMS
    sha256sum -c SHA256SUMS
)
echo "PASS: exact accepted package bytes and signed repository databases staged"
