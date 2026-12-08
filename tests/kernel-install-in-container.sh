#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Only run in the disposable ARM64 install test container.
set -euo pipefail
export LC_ALL=C
test -f /.dockerenv
test "$(uname -m)" = aarch64
test "$(id -u)" = 0
test -d /candidate
release=7.3.8-opiarch-pciefix
pkg=/candidate/linux-opiarch-7.3.8-1-aarch64.pkg.tar.zst
image=/boot/Image-opiarch-pciefix
dtb=/boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb
initrd=/boot/initramfs-opiarch-pciefix.img
preset=/etc/mkinitcpio.d/linux-opiarch.preset
modules=/usr/lib/modules/$release
pacman -Q linux-aarch64
stock_version=$(pacman -Q linux-aarch64)
test ! -e "$image"
test ! -e "$modules"
# All stock kernel files that reside in /boot or the module tree, except
# generated initramfs and dependency indexes that hooks may legitimately update.
pacman -Qlq linux-aarch64 | while IFS= read -r p; do
    case "$p" in
      /boot/*|/usr/lib/modules/*)
        if [[ -f "$p" && ! -L "$p" && "$p" != *initramfs* && "$p" != */modules.* ]]; then
            sha256sum "$p"
        fi
        ;;
    esac
done > /tmp/stock.sha256
test -s /tmp/stock.sha256
# Candidate is not release-signed yet: the host verified the pinned ZIP digest
# and all SHA256SUMS. Only permit an unsigned local file in this ephemeral test,
# without modifying repository SigLevel or the installed pacman.conf.
awk '
  /^[[:space:]]*LocalFileSigLevel[[:space:]]*=/ {next}
  {print}
  /^\[options\][[:space:]]*$/ {print "LocalFileSigLevel = Optional TrustedOnly"}
' /etc/pacman.conf > /tmp/opiarch-ci-pacman.conf
# Install the companion first. It intentionally survives removal of the
# kernel; never remove both in one transaction (post-hook must remain).
pacman --config /tmp/opiarch-ci-pacman.conf -U --noconfirm \
    /candidate/opiarch-kernel-hooks-1-1-any.pkg.tar.zst
pacman -Qk opiarch-kernel-hooks
test "$(pacman -Qqo /usr/share/libalpm/hooks/95-opiarch-initramfs-remove.hook)" = opiarch-kernel-hooks
test "$(pacman -Qqo /usr/lib/opiarch/remove-kernel-initramfs)" = opiarch-kernel-hooks
# Avoid autodetect from the runner hardware; require the board PCIe PHY module.
# NVMe, Btrfs and the Rockchip PCIe host are built in to this candidate.
cat > /etc/mkinitcpio.conf <<'EOF'
MODULES=(phy_rockchip_naneng_combphy)
BINARIES=()
FILES=()
HOOKS=(base udev modconf block filesystems fsck)
COMPRESSION="zstd"
EOF
# A manually installed image must not be silently overwritten. A failed
# conflict transaction must leave it untouched and not register the package.
install -Dm644 /dev/null "$image"
printf 'manual-image-fixture\n' > "$image"
sha256sum "$image" > /tmp/manual.sha256
if pacman --config /tmp/opiarch-ci-pacman.conf -U --noconfirm "$pkg" > /tmp/conflict.log 2>&1; then
    cat /tmp/conflict.log
    echo "Expected existing-file conflict" >&2
    exit 1
fi
cat /tmp/conflict.log
grep -F 'exists in filesystem' /tmp/conflict.log
sha256sum -c /tmp/manual.sha256
if pacman -Q linux-opiarch; then exit 1; fi
# Only remove the test fixture, never a real existing installation.
rm "$image"
pacman --config /tmp/opiarch-ci-pacman.conf -U --noconfirm "$pkg"
pacman -Q linux-opiarch
pacman -Qk linux-opiarch
for p in "$image" "$dtb" "$preset" "$modules/pkgbase" "$modules/modules.dep"; do
    test -s "$p"
    test "$(stat -c '%u:%g' "$p")" = 0:0
    test "$(pacman -Qqo "$p")" = linux-opiarch
done
test "$(cat "$modules/pkgbase")" = linux-opiarch
test -s "$modules/modules.dep.bin"
modinfo -k "$release" phy_rockchip_naneng_combphy
# Verify actual post-transaction hook output BEFORE any manual mkinitcpio.
test -s "$initrd" || { echo "Pacman did not generate OpiArch initramfs" >&2; exit 1; }
lsinitcpio "$initrd" > /tmp/opiarch-initramfs.list
grep -E 'phy-rockchip-naneng-combphy\.ko([.]|$)' /tmp/opiarch-initramfs.list
grep -F "$release/" /tmp/opiarch-initramfs.list > /dev/null
# Regeneration through the shipped preset must also succeed.
mkinitcpio -p linux-opiarch
test -s "$initrd"
test "$(pacman -Q linux-aarch64)" = "$stock_version"
sha256sum -c --quiet /tmp/stock.sha256
echo "PASS: package ownership, automatic initramfs, preset and stock coexistence"
# A direct invocation while installed must leave the initramfs unchanged.
sha256sum "$initrd" > /tmp/opiarch-initramfs.sha256
/usr/lib/opiarch/remove-kernel-initramfs
sha256sum -c /tmp/opiarch-initramfs.sha256
# Reinstallation exercises the package transaction / hooks without a rebuild.
pacman --config /tmp/opiarch-ci-pacman.conf -U --noconfirm "$pkg"
test -s "$initrd"
pacman -Qk linux-opiarch
sha256sum -c --quiet /tmp/stock.sha256
# Uninstall must leave the stock kernel intact. Inspect generated files too.
pacman -R --noconfirm linux-opiarch
pacman -Qk opiarch-kernel-hooks
if pacman -Q linux-opiarch; then exit 1; fi
test ! -e "$image"
test ! -e "$dtb"
test ! -e "$modules/pkgbase"
test ! -e "$initrd" && test ! -L "$initrd" || { echo "Stale generated OpiArch initramfs after uninstall" >&2; exit 1; }
test "$(pacman -Q linux-aarch64)" = "$stock_version"
pacman -Qk linux-aarch64
test -s /boot/initramfs-linux.img
# Repeated cleanup is harmless and does not touch the official initramfs.
sha256sum /boot/initramfs-linux.img > /tmp/stock-initramfs.sha256
/usr/lib/opiarch/remove-kernel-initramfs
sha256sum -c /tmp/stock-initramfs.sha256
sha256sum -c --quiet /tmp/stock.sha256
echo "PASS: reinstall, uninstall and stock kernel preservation"
echo "OPI-003d container checks PASS; physical boot, FAT /boot and migration remain untested"
