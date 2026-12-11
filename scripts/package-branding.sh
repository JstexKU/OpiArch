#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test -d kernel-input
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$repo/branding,dst=/branding,readonly" \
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
    runuser -u opiarch-packager -- env HOME=/home/opiarch-packager makepkg --config ./ci-makepkg.conf --noconfirm
    pkg=opiarch-branding-0.1.0-1-any.pkg.tar.zst
    test "$(pacman -Qp "$pkg")" = "opiarch-branding 0.1.0-1"
    install -m644 "$pkg" /out/"$pkg"
  '
