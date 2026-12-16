#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Stage or build management packages from the current source.
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
mode=$1
case "$mode" in stage|build) ;; *) exit 2 ;; esac
out=$(realpath -m -- "$2")
mkdir -p "$out"
config=()
if [[ -n ${3:-} ]]; then config=(--config "$(realpath -e -- "$3")"); fi
packages=(opiarch-management opiarch-control-center)
case ${4:-both} in
    both) ;;
    opiarch-management) packages=(opiarch-management) ;;
    opiarch-control-center) packages=(opiarch-control-center) ;;
    *) exit 2 ;;
esac
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for name in "${packages[@]}"; do
    target="$work/$name"
    mkdir "$target"
    cp "$repo/packaging/$name/PKGBUILD" "$target/"
    cp -a --no-preserve=ownership "$repo"/{desktop,config,profiles,docs,branding} "$target/"
    if [[ "$name" == opiarch-management ]]; then
        mkdir "$target/installer" "$target/firmware"
        if commit=$(git -C "$repo" rev-parse --verify HEAD 2>/dev/null); then
            printf '%s\n' "$commit" > "$target/management-build-commit"
        fi
        cp "$repo/firmware/confirmed.sha256" "$target/firmware/"
        cp "$repo/bootloader/opiarch-spi-readonly-qualification.sh" "$repo/bootloader/opiarch-boot.py" "$repo/bootloader/opiarch-spi-evidence.py" "$target/installer/"
        for file in opiarch-storage.py live-migration.py backup-recovery.py migrate-offline-image.sh copy-system.py migration-target.py image-layout.py rebuild-migrated-initramfs.sh; do
            cp "$repo/installer/$file" "$target/installer/$file"
        done
    fi
    (
        cd "$target"
        if [[ "$mode" == stage ]]; then
            startdir=$PWD
            pkgdir="$out/$name"
            # Load only the in-tree package recipe, then run its package() hook.
            source PKGBUILD
            package
        else
            PKGDEST="$out" makepkg "${config[@]}" --nodeps --noconfirm
        fi
    )
done
