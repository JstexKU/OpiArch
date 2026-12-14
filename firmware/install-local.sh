#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Explicit private test only, never called by CI/public image builds.
set -euo pipefail
[[ $# == 1 && "$(id -u)" == 0 ]]
source=$(realpath -e -- "$1")
# Refuse ownership conflicts or compressed alternatives before writing anything.
scriptdir=$(cd -- "$(dirname -- "$0")" && pwd)
python3 "$scriptdir/check-pacman-paths.py"
dest=/usr/lib/firmware/brcm
names=(brcmfmac43456-sdio.bin brcmfmac43456-sdio.clm_blob brcmfmac43456-sdio.txt BCM4345C5.hcd)
for name in "${names[@]}"; do
    test -f "$source/$name" && test -s "$source/$name" && test ! -L "$source/$name"
    if [[ -e "$dest/$name" || -L "$dest/$name" ]]; then
        test ! -L "$dest/$name"
        cmp "$source/$name" "$dest/$name"
    fi
done
install -d -m755 "$dest"
for name in "${names[@]}"; do
    if [[ ! -e "$dest/$name" ]]; then
        install -m644 "$source/$name" "$dest/$name"
    fi
    sha256sum "$dest/$name"
done
