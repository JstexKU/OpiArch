#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Publisher only. Stage the resulting directory under /usr/share/opiarch/uboot.
set -euo pipefail
test "$#" = 2
root=$(dirname "$(realpath "$0")")/..
image=$(realpath -e "$1")
out=$2
key=A30BF37012B0B7661B338760BE1435946A58BC9B
mkdir "$out"
install -m644 "$root/release/spi-policy.json" "$out/"
install -m644 "$image" "$out/u-boot-rockchip-spi.bin"
cd "$out"
echo '4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12  u-boot-rockchip-spi.bin' | sha256sum -c -
sha256sum spi-policy.json u-boot-rockchip-spi.bin > SHA256SUMS
for file in spi-policy.json u-boot-rockchip-spi.bin SHA256SUMS; do
    gpg --local-user "$key" --detach-sign "$file"
    gpg --status-fd 1 --verify "$file.sig" "$file" | awk -v key="$key" '$2=="VALIDSIG" && ($3==key || $NF==key){ok=1} END{exit !ok}'
done
