#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Workstation-only engineering build against the prepared reference kernel tree.
set -euo pipefail
umask 077
[[ $# == 1 && $(uname -m) == x86_64 ]] || {
    echo 'Usage on an x86_64 workstation: build-spi-otp-module.sh PREPARED_KERNEL_TREE' >&2
    exit 2
}
tree=$(realpath -- "$1")
source=$tree/drivers/nvmem/rockchip-otp.c
printf '4d95a6b0448510f283bea182120b2d4335522f7c5629a7b308f6ef399eeb30d9  %s\n' "$source" |
    sha256sum --strict --check --status -
[[ $(cat "$tree/include/config/kernel.release") == 7.3.8-opiarch-pciefix &&
   -s $tree/Module.symvers && -r $tree/include/generated/autoconf.h ]]
for option in ARCH_ROCKCHIP HAS_IOMEM MODULES NVMEM NVMEM_SYSFS; do
    grep -Fxq "CONFIG_$option=y" "$tree/.config"
done
grep -Fxq '# CONFIG_NVMEM_ROCKCHIP_OTP is not set' "$tree/.config"
out=$(mktemp -d "${TMPDIR:-/tmp}/opiarch-otp-module.XXXXXX")
cp -- "$source" "$out/"
printf 'obj-m := nvmem_rockchip_otp.o\nnvmem_rockchip_otp-y := rockchip-otp.o\n' > "$out/Makefile"
make -C "$tree" M="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- modules
modinfo -F vermagic "$out/nvmem_rockchip_otp.ko"
modinfo -F alias "$out/nvmem_rockchip_otp.ko" | grep -F 'rockchip,rk3568-otp'
(cd "$out"; sha256sum nvmem_rockchip_otp.ko > SHA256SUMS)
printf 'Engineering module only, not loaded: %s\n' "$out"
