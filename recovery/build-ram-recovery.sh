#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
out="$repo/ram-recovery-candidate"
test ! -e "$out" || { echo "Refusing to overwrite existing candidate" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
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
merger=tools/boot_merger
test "$(git -C "$work/rkbin" hash-object "$ddr")" = 0c5ae55592c64c04df4742e5815171a023c94d7e
test "$(git -C "$work/rkbin" hash-object "$bl31")" = b1cc01b881582d9fde65aaee675cad10821661a8
test "$(git -C "$work/rkbin" hash-object "$merger")" = a896f8f34a3d5686f81afee0d5c26df75b2e3b43
export ROCKCHIP_TPL="$work/rkbin/$ddr" BL31="$work/rkbin/$bl31"
export CROSS_COMPILE=aarch64-linux-gnu-
export SOURCE_DATE_EPOCH=$(git -C "$work/u-boot" show -s --format=%ct HEAD)
export LC_ALL=C
revision=$(git -C "$repo" rev-parse HEAD)
marker="-opiarch-ram-recovery-$(git -C "$repo" rev-parse --short=12 HEAD)"
cd "$work/u-boot"
make orangepi-3b-rk3566_defconfig
scripts/config --enable ROCKCHIP_MASKROM_IMAGE --disable ROCKCHIP_SPI_IMAGE \
    --enable SPL_RAM_DEVICE --enable BOOTSTD --enable BOOTSTD_FULL \
    --enable CMD_BOOTFLOW --enable CMD_BOOTFLOW_FULL \
    --enable USE_BOOTCOMMAND --set-str BOOTCOMMAND 'bootflow scan -b mmc1' \
    --set-val BOOTDELAY 3 --set-str LOCALVERSION "$marker" --disable LOCALVERSION_AUTO \
    --enable ENV_IS_NOWHERE --disable CMD_SAVEENV --disable BOOTCOUNT_LIMIT
# Disable every persistent environment backend enabled by this defconfig.
while IFS= read -r option; do
    scripts/config --disable "$option"
done < <(sed -n 's/^CONFIG_\(ENV_IS_IN_[A-Z0-9_]*\)=y$/\1/p' .config)
make olddefconfig
for option in TARGET_ORANGEPI_3B_RK3566 ROCKCHIP_MASKROM_IMAGE ROCKCHIP_EXTERNAL_TPL SPL_RAM_DEVICE SPL_LOAD_FIT SPL_ATF ENV_IS_NOWHERE CMD_BOOTFLOW_FULL BOOTSTD_FULL USE_BOOTCOMMAND; do
    grep -qx "CONFIG_$option=y" .config
done
! grep -Eq '^CONFIG_(ENV_IS_IN_.*|ROCKCHIP_SPI_IMAGE|CMD_SAVEENV|BOOTCOUNT_LIMIT)=y$' .config
grep -Fx 'CONFIG_BOOTCOMMAND="bootflow scan -b mmc1"' .config
grep -F 'rk3566-orangepi-3b-v2.1' .config
make -j"$(nproc)"
for image in u-boot-rockchip-usb471.bin u-boot-rockchip-usb472.bin; do
    test -s "$image"
done
# The upstream USB471 image is the unmodified external DDR/TPL input.
cmp u-boot-rockchip-usb471.bin "$ROCKCHIP_TPL"
test -s simple-bin-usb471.map
test -s simple-bin-usb472.map
# Package for the already installed rkdeveloptool. No USB device is accessed.
cp "$repo/recovery/RK3566-RAM.ini" .
"$work/rkbin/$merger" RK3566-RAM.ini
test -s opiarch-rk3566-ram-loader.bin
mkdir "$out"
cp u-boot-rockchip-usb471.bin u-boot-rockchip-usb472.bin opiarch-rk3566-ram-loader.bin "$out/"
cp simple-bin-usb471.map simple-bin-usb472.map "$out/"
cp .config "$out/uboot.config"
cp "$repo/recovery/RK3566-RAM.ini" "$repo/recovery/build-ram-recovery.sh" "$repo/recovery/check-ram-recovery.py" "$out/"
cp "$repo/docs/ram-recovery.md" "$repo/docs/ram-recovery.ru.md" "$out/"
cp "$work/rkbin/LICENSE.TXT" "$out/rkbin-LICENSE.TXT"
cp Licenses/README "$out/uboot-Licenses-README"
git archive --format=tar.gz --prefix=u-boot/ HEAD > "$out/uboot-source.tar.gz"
(cd "$work/rkbin"; sha256sum "$ddr" "$bl31" "$merger") > "$out/firmware-inputs.sha256"
printf '%s\n' "$uboot" > "$out/uboot-commit.txt"
printf '%s\n' "$rkbin" > "$out/rkbin-commit.txt"
printf '%s\n' "$revision" > "$out/opiarch-commit.txt"
printf '%s\n' "$marker" > "$out/version-marker.txt"
aarch64-linux-gnu-gcc --version > "$out/compiler.txt"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
python3 "$repo/recovery/check-ram-recovery.py" "$out"
echo "RAM recovery engineering candidate built; no device boot or flash tested"
