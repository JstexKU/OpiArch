#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test -d kernel-input
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp -a branding "$work/"
rsvg-convert -w 96 -h 86 "$work/branding/logo.svg" -o "$work/branding/gdm/logo.png"
rsvg-convert -w 180 -h 162 "$work/branding/logo.svg" -o "$work/branding/plymouth/logo.png"
rsvg-convert "$work/branding/plymouth/indicator.svg" -o "$work/branding/plymouth/indicator.png"
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$work/branding,dst=/branding,readonly" \
  --mount "type=bind,src=$repo/packaging/opiarch-branding,dst=/recipe,readonly" \
  --mount "type=bind,src=$repo/kernel-input,dst=/out" \
  opiarch-uboot-ready:ci /bin/bash -euxo pipefail -c '
    useradd -m -s /bin/bash opiarch-packager
    cd /home/opiarch-packager
    cp /recipe/PKGBUILD .
    cp -a /branding .
    cp /etc/makepkg.conf ci-makepkg.conf
    printf "\nPKGDEST=/home/opiarch-packager\nPKGEXT=.pkg.tar.zst\n" >> ci-makepkg.conf
    chown -R opiarch-packager:opiarch-packager /home/opiarch-packager
    runuser -u opiarch-packager -- env HOME=/home/opiarch-packager makepkg --config ./ci-makepkg.conf --noconfirm --nodeps
    pkg=opiarch-branding-0.1.0-6-any.pkg.tar.zst
    test "$(pacman -Qp "$pkg")" = "opiarch-branding 0.1.0-6"
    install -m644 "$pkg" /out/"$pkg"
  '
