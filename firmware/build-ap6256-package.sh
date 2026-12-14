#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# One-time import of the owner's exact AP6256 files into a private package.
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" != true
test "$#" = 2
source_dir=$(realpath -e -- "$1")
out=$(realpath -m -- "$2")
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
[[ "$out/" != "$repo/"* ]]
test ! -e "$out"
(cd "$source_dir"; sha256sum -c "$repo/firmware/confirmed.sha256")
mkdir -m 700 -- "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp /etc/makepkg.conf "$work/makepkg.conf"
printf '\nPKGEXT=.pkg.tar.zst\n' >> "$work/makepkg.conf"
python3 "$repo/firmware/prepare-local-package.py" "$source_dir" "$work/source"
(cd "$work/source"; PKGDEST="$out" makepkg --config "$work/makepkg.conf" --nodeps --noconfirm)
files=("$out"/opiarch-firmware-ap6256-*.pkg.tar.zst)
test "${#files[@]}" = 1
python3 "$repo/firmware/verify-ap6256-package.py" "${files[0]}"
(cd "$out"; sha256sum -- *.pkg.tar.zst > SHA256SUMS)
