#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# New SD image only. Read the accepted CI image through a read-only loop.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
variant=$1
case "$variant" in base|touch) ;; *) exit 2 ;; esac
work=$(realpath -e -- "$2")
root="$work/root"
output=$(realpath -e -- "$3")
test -f "$work/opiarch-$variant-aarch64.img" && test -d "$root"
test "$work" != / && mountpoint -q "$root"
test ! -e "$root/usr"
input="$PWD/sd-input"
packages="$PWD/kernel-input"
source_root="$work/source-root"
source_image="$work/source.img"
mkdir "$source_root"
read -r expected size < <(python3 -c 'import json,sys; d=json.load(open("installer/ux-inputs.json")); print(d["commit"], d["variants"][sys.argv[1]]["image_gib"])' "$variant")
test "$(cat "$input/git-commit.txt")" = "$expected"
(cd "$input"; sha256sum -c SHA256SUMS)
(cd "$packages"; sha256sum -c SHA256SUMS)
commit=$(git -c safe.directory="$PWD" rev-parse HEAD)
test "$(cat "$packages/validation-commit.txt")" = "$commit"
release=$(cat "$packages/kernelrelease.txt")
test "$release" = 7.3.8-opiarch-pciefix

zstd -dc "$input/opiarch-$variant-aarch64.img.zst" | dd of="$source_image" bs=4M conv=sparse status=none
test "$(stat -c %s "$source_image")" -eq "$((size*1024**3))"
source_loop=$(losetup --find --show --read-only --partscan --sector-size 512 "$source_image")
[[ "$source_loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$source_loop")" = "$source_image"
cleanup() {
    local rc=$?
    if mountpoint -q "$source_root/boot"; then umount "$source_root/boot" || rc=1; fi
    if mountpoint -q "$source_root"; then umount "$source_root" || rc=1; fi
    if [[ -n "$source_loop" ]]; then losetup -d "$source_loop" || rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
udevadm settle
boot="${source_loop}p1"
part="${source_loop}p2"
for p in "$boot" "$part"; do
    test -b "$p" && test "$(lsblk -dn -o PKNAME "$p")" = "${source_loop##*/}"
    test "$(blockdev --getro "$p")" = 1
done
mount -o ro,rescue=nologreplay,subvol=@ "$part" "$source_root"
mount -o ro "$boot" "$source_root/boot"
rsync -aHAX --exclude=/boot/ --exclude=/home/ --exclude=/var/log/ \
    --exclude=/var/cache/ --exclude=/.snapshots/ "$source_root/" "$root/"
mkdir "$root/boot"
rsync -rt "$source_root/boot/" "$root/boot/"
umount "$source_root/boot" "$source_root"
losetup -d "$source_loop"
source_loop=
rm "$source_image"

chroot "$root" /usr/bin/pacman -Q > "$output/packages-before.txt"
cmp "$input/packages.txt" "$output/packages-before.txt"
# The existing inventory is preserved; missing console packages are layered
# from the signed, checksum-bound input bundle in the networkless chroot.
(cd "$root"; sha256sum boot/Image boot/initramfs-linux.img \
    boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb \
    usr/share/opiarch/uboot/u-boot-rockchip{,-spi}.bin) > "$output/stock-and-uboot.sha256"
# The mkinitcpio package hook runs every enabled preset. Keep the known
# stock fallback initramfs since its kernel and modules are unchanged.
cp -a "$root/boot/initramfs-linux.img" "$work/stock-initramfs.img"
bash installer/resolve-image-inputs.sh "$root" "$packages/sync" "$work/signed-inputs" "$variant"
# The builder writes a new fstab for fresh partition UUIDs after installation.
: > "$root/etc/fstab"
rm "$root/boot/initramfs-opiarch-pciefix.img"

unshare --mount --propagation private --pid --fork --net bash -se -- "$root" "$packages" "$release" "$output" "$work/signed-inputs" "$variant" <<'CHROOT'
set -euo pipefail
root=$1
packages=$2
release=$3
output=$4
signed=$5
variant=$6
mount -t proc -o ro,nosuid,nodev,noexec proc "$root/proc"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t tmpfs -o mode=755,nosuid,noexec tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
    read -r name major minor <<< "$spec"
    mknod -m 666 "$root/dev/$name" c "$major" "$minor"
done
ln -s /proc/self/fd "$root/dev/fd"
ln -s /proc/self/fd/0 "$root/dev/stdin"
ln -s /proc/self/fd/1 "$root/dev/stdout"
ln -s /proc/self/fd/2 "$root/dev/stderr"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$root/run"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$root/tmp"
mkdir "$root/run/opiarch-packages"
mount --bind "$packages" "$root/run/opiarch-packages"
mount -o remount,bind,ro "$root/run/opiarch-packages"
mkdir "$root/run/opiarch-signed-inputs"
mount --bind "$signed" "$root/run/opiarch-signed-inputs"
mount -o remount,bind,ro "$root/run/opiarch-signed-inputs"
chroot "$root" /usr/bin/bash -se < installer/install-console-inputs.sh
cp "$root/run/opiarch-console-selected.txt" "$output/console-installed.txt"
awk '
  /^[[:space:]]*LocalFileSigLevel[[:space:]]*=/ {next}
  {print}
  /^\[options\][[:space:]]*$/ {print "LocalFileSigLevel = Optional TrustedOnly"}
' "$root/etc/pacman.conf" > "$root/run/opiarch-build-pacman.conf"
chroot "$root" /usr/bin/bash -se -- "$release" <<'TARGET'
set -euo pipefail
release=$1
export LC_ALL=C
pacman --config /run/opiarch-build-pacman.conf -U --noconfirm \
    /run/opiarch-packages/linux-opiarch-7.3.8-2-aarch64.pkg.tar.zst \
    /run/opiarch-packages/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst \
    /run/opiarch-packages/opiarch-branding-0.1.0-5-any.pkg.tar.zst
pacman -Qk linux-opiarch linux-aarch64 opiarch-kernel-hooks uboot-opiarch opiarch-branding
grep -qx 'NAME="OpiArch"' /etc/os-release
for asset in /usr/share/opiarch/branding/{logo.svg,fastfetch.jsonc} \
    /usr/bin/opiarch-fastfetch /etc/profile.d/opiarch-branding.sh \
    /usr/share/fish/vendor_conf.d/opiarch-branding.fish \
    /usr/share/backgrounds/opiarch/{desktop-dark,desktop-light,touch-portrait,touch-landscape,login}.svg \
    /etc/dconf/db/gdm.d/90-opiarch /usr/share/sddm/themes/breeze/theme.conf.user \
    /etc/lightdm/lightdm-gtk-greeter.conf.d/90-opiarch.conf \
    /etc/xdg/autostart/opiarch-wallpaper.desktop \
    /usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates/opiarch-wallpaper.js \
    /usr/share/plymouth/themes/opiarch/opiarch.plymouth; do
    test "$(pacman -Qqo "$asset")" = opiarch-branding
done
/usr/bin/opiarch-fastfetch --pipe true --format json > /run/opiarch-fastfetch.json
otp=$(modinfo -k "$release" -F filename nvmem-rockchip-otp)
test "$(pacman -Qqo "$otp")" = linux-opiarch
modinfo -F vermagic "$otp" | grep -F "$release "
modinfo -F alias "$otp" | grep -F rk3568-otp
test -s /boot/initramfs-opiarch-pciefix.img
lsinitcpio /boot/initramfs-opiarch-pciefix.img > /tmp/opiarch-initramfs.list
grep -F "$release/" /tmp/opiarch-initramfs.list >/dev/null
grep -E 'phy-rockchip-naneng-combphy\.ko([.]|$)' /tmp/opiarch-initramfs.list
! grep -Fq usr/bin/plymouthd /tmp/opiarch-initramfs.list
test "$(pacman -Qqo /usr/bin/fastfetch)" = fastfetch
TARGET
if [[ "$variant" == touch ]]; then
    chroot "$root" /usr/bin/pacman -Q plymouth
    chroot "$root" /usr/lib/opiarch/build-splash-initramfs "$release"
    chroot "$root" /usr/bin/lsinitcpio /boot/initramfs-opiarch-splash.img > "$output/splash-initramfs.txt"
    grep -Fq usr/share/plymouth/themes/opiarch/opiarch.script "$output/splash-initramfs.txt"
fi
CHROOT
mv "$work/stock-initramfs.img" "$root/boot/initramfs-linux.img"
(cd "$root"; sha256sum -c "$output/stock-and-uboot.sha256")

GITHUB_ACTIONS=true python3 scripts/install-fix04.py --image-root "$root"
bash desktop/install-control-center.sh "$root"
install -Dm755 desktop/opiarch-desktop.py "$root/usr/bin/opiarch-desktop"
install -Dm755 desktop/opiarch-inventory.py "$root/usr/bin/opiarch-inventory"
install -Dm644 desktop/profiles.json "$root/usr/share/opiarch/desktop-profiles.json"
install -Dm644 installer/image-layout.py "$root/usr/lib/opiarch/image-layout.py"
if [[ -x "$root/usr/bin/dconf" ]]; then
    chroot "$root" /usr/bin/dconf update
fi
if [[ -x "$root/usr/bin/glib-compile-schemas" && -f "$root/usr/share/glib-2.0/schemas/org.gnome.desktop.background.gschema.xml" ]]; then
    chroot "$root" /usr/bin/glib-compile-schemas --strict /usr/share/glib-2.0/schemas
fi
install -Dm644 config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
install -Dm644 profiles/base/packages.json "$root/usr/share/opiarch/packages.json"
cmp config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
cmp desktop/config-tui.py "$root/usr/lib/opiarch/config-tui.py"
cmp bootloader/opiarch-boot.py "$root/usr/bin/opiarch-boot"
cmp bootloader/opiarch-spi-readonly-qualification.sh "$root/usr/bin/opiarch-spi-qualify"
cmp bootloader/opiarch-spi-evidence.py "$root/usr/lib/opiarch/spi-evidence.py"
chroot "$root" /usr/bin/python -I -S -B -c '
import runpy
boot = runpy.run_path("/usr/bin/opiarch-boot")
assert not boot["SPI_PHYSICAL_WRITE_QUALIFIED"]
assert boot["APPROVED_SPI_LAYOUTS"] == boot["TRUSTED_SPI_SIGNERS"] == boot["QUALIFIED_SPI_BOARD_IDS"] == ()
assert boot["SPI_LEDGER_UUID"] is None
assert not boot["SPI_FIRST_WRITE_ENABLED"]
assert boot["SPI_FIRST_WRITE_CASES"] == boot["SPI_FIRST_WRITE_SIGNERS"] == ()
assert boot["SPI_KEYRING_SHA256"] is boot["SPI_KEYRING_REVIEWED_AT"] is boot["SPI_KEYRING_VALID_UNTIL"] is None
'
for path in usr/share/opiarch/keys var/lib/opiarch/{backups,spi-used-approvals,fix04-backups} var/lib/opiarch-spi-ledger \
    etc/NetworkManager/system-connections root/.ssh root/.gnupg; do
    test ! -L "$root/$path"
    if [[ -d "$root/$path" ]]; then
        test -z "$(find "$root/$path" -mindepth 1 -print -quit)"
    else
        test ! -e "$root/$path"
    fi
done
for unit in NetworkManager.service systemd-resolved.service bluetooth.service; do
    test "$(systemctl --root="$root" is-enabled "$unit")" = enabled
done
python3 firmware/check-pacman-paths.py --root "$root" --fresh
cmp firmware/confirmed.sha256 "$root/usr/lib/opiarch/firmware/confirmed.sha256"
if [[ "$variant" == touch ]]; then
    chroot "$root" /usr/bin/pacman -Q gnome-console gnome-control-center phosh-mobile-settings
    chroot "$root" /usr/bin/python -B -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk, Adw; assert hasattr(Adw, "SwitchRow")'
fi
doc="$root/usr/share/doc/opiarch"
install -d "$doc"
install -m644 docs/{engineering-sd,engineering-sd.ru,spi-physical-qualification,spi-physical-qualification.ru,ram-recovery,ram-recovery.ru}.md "$doc/"
install -Dm644 "$packages/git-commit.txt" "$root/usr/share/opiarch/engineering-build.txt"
install -Dm644 "$packages/validation-commit.txt" "$root/usr/share/opiarch/engineering-validation.txt"
chroot "$root" /usr/bin/pacman -Q > "$output/packages.txt"
python3 installer/check-image-package-delta.py "$output/packages-before.txt" \
    "$output/packages.txt" "$output/console-installed.txt" "$variant" "$work/signed-inputs/selection.txt"
cp "$work/signed-inputs/SHA256SUMS" "$output/signed-inputs.sha256"
cp "$work/signed-inputs/sources.tsv" "$output/signed-sources.tsv"
cp "$packages/SHA256SUMS" "$output/kernel-SHA256SUMS"
cp "$packages/input-provenance.json" "$output/kernel-input-provenance.json"
cp installer/ux-inputs.json "$output/fix04-inputs.json"
(cd "$root"; sha256sum boot/Image-opiarch-pciefix boot/initramfs-opiarch-pciefix.img \
    boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb \
    "usr/lib/modules/$release/kernel/drivers/nvmem/nvmem-rockchip-otp.ko") > "$output/engineering-boot.sha256"
echo "PASS: exact kernel, DTB, modules and active read-only qualification on new root"
