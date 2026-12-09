#!/usr/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Local user-supplied bytes only. No network download or redistribution.
set -euo pipefail
umask 077
[[ $# == 1 && "$(id -u)" == 0 ]]
source=$(realpath -e -- "$1")
lib=/usr/lib/opiarch/firmware
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
names=(brcmfmac43456-sdio.bin brcmfmac43456-sdio.clm_blob brcmfmac43456-sdio.txt BCM4345C5.hcd)
for name in "${names[@]}"; do
    test -f "$source/$name" && test ! -L "$source/$name"
    install -m600 -- "$source/$name" "$work/$name"
done
(cd "$work"; sha256sum -c "$lib/confirmed.sha256")
bash "$lib/install-local.sh" "$work"
(cd /usr/lib/firmware/brcm; sha256sum -c "$lib/confirmed.sha256")
echo "Verified physical reference firmware installed. Reboot to activate."
