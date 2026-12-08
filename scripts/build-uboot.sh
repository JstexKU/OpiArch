#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
out="$repo/uboot-candidate"
mkdir -p "$out"
uboot=127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3
rkbin=98f106532c684c1741c10d027566bfd3662a4698
checkout() {
    git init -q "$2"
    git -C "$2" remote add origin "$1"
    git -C "$2" fetch --no-tags --depth=1 origin "$3"
    git -C "$2" checkout --detach FETCH_HEAD
    test "$(git -C "$2" rev-parse HEAD)" = "$3"
}
checkout https://github.com/u-boot/u-boot.git "$work/u-boot" "$uboot"
checkout https://github.com/armbian/rkbin.git "$work/rkbin" "$rkbin"
ddr=rk35/rk3566_ddr_1056MHz_v1.21.bin
bl31=rk35/rk3568_bl31_v1.44.elf
test "$(git -C "$work/rkbin" hash-object "$ddr")" = 0c5ae55592c64c04df4742e5815171a023c94d7e
test "$(git -C "$work/rkbin" hash-object "$bl31")" = b1cc01b881582d9fde65aaee675cad10821661a8
export ROCKCHIP_TPL="$work/rkbin/$ddr" BL31="$work/rkbin/$bl31"
export CROSS_COMPILE=aarch64-linux-gnu-
export SOURCE_DATE_EPOCH=$(git -C "$work/u-boot" show -s --format=%ct HEAD)
export LC_ALL=C
cd "$work/u-boot"
make orangepi-3b-rk3566_defconfig
# Keep upstream board selection and boot paths; only lengthen menu access.
scripts/config --set-val BOOTDELAY 3
make olddefconfig
for option in CONFIG_TARGET_ORANGEPI_3B_RK3566 CONFIG_ROCKCHIP_SPI_IMAGE CONFIG_NVME_PCI CONFIG_PCIE_DW_ROCKCHIP; do
    grep -qx "$option=y" .config
done
grep -F 'rk3566-orangepi-3b-v2.1' .config
make -j"$(nproc)"
for image in u-boot-rockchip.bin u-boot-rockchip-spi.bin; do
    test -s "$image"
    cp "$image" "$out/"
done
test -s simple-bin.map
test -s simple-bin-spi.map
cp simple-bin.map "$out/u-boot-rockchip.bin.layout.txt"
cp simple-bin-spi.map "$out/u-boot-rockchip-spi.bin.layout.txt"
cp .config "$out/uboot.config"
cp "$work/rkbin/LICENSE.TXT" "$out/rkbin-LICENSE.TXT"
cp Licenses/README "$out/uboot-Licenses-README"
git archive --format=tar.gz --prefix=u-boot/ HEAD > "$out/uboot-source.tar.gz"
(cd "$work/rkbin"; sha256sum "$ddr" "$bl31") > "$out/firmware-inputs.sha256"
printf '%s\n' "$uboot" > "$out/uboot-commit.txt"
printf '%s\n' "$rkbin" > "$out/rkbin-commit.txt"
git -C "$repo" rev-parse HEAD > "$out/opiarch-commit.txt"
aarch64-linux-gnu-gcc --version > "$out/compiler.txt"
python3 "$repo/bootloader/opiarch-boot.py" manifest "$out"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "U-Boot candidate built; no device boot or flash tested"
