#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Invoke only from migration engine inside a private mount/PID/network namespace.
set -euo pipefail
root="$1"
boot="$2"
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test -d "$root/usr/lib/modules"
test -f "$root/var/lib/opiarch/setup-complete"
test -s "$boot/Image-opiarch-pciefix"
# Refuse host namespace or target paths that would escape the migrated root.
test "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)"
for p in boot proc sys dev run tmp; do
    test -d "$root/$p" && test ! -L "$root/$p"
done
mount --bind "$boot" "$root/boot"
mount -t proc -o nosuid,nodev,noexec,ro proc "$root/proc"
mount -t sysfs -o nosuid,nodev,noexec,ro sysfs "$root/sys"
mount -t tmpfs -o mode=0755,nosuid,noexec tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
    read -r name major minor <<< "$spec"
    mknod -m 666 "$root/dev/$name" c "$major" "$minor"
done
ln -s /proc/self/fd "$root/dev/fd"
ln -s /proc/self/fd/0 "$root/dev/stdin"
ln -s /proc/self/fd/1 "$root/dev/stdout"
ln -s /proc/self/fd/2 "$root/dev/stderr"
mount -t tmpfs -o mode=0755,nosuid,nodev tmpfs "$root/run"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$root/tmp"
# Use the known accepted generic config, not the recovery host's kernel.
chroot "$root" /bin/bash -euo pipefail -c '
    test -s /etc/mkinitcpio.conf
    if grep -Eq "^[[:space:]]*HOOKS=.*(^|[[:space:](])autodetect([[:space:])]|$)" /etc/mkinitcpio.conf; then
        echo "Hardware-specific autodetect config requires manual review" >&2
        exit 1
    fi
    mkinitcpio -c /etc/mkinitcpio.conf -k 7.3.8-opiarch-pciefix -g /boot/initramfs-opiarch-pciefix.img
    lsinitcpio /boot/initramfs-opiarch-pciefix.img > /tmp/opiarch.list
    grep -F "7.3.8-opiarch-pciefix/" /tmp/opiarch.list >/dev/null
    grep -E "phy-rockchip-naneng-combphy\.ko([.]|$)" /tmp/opiarch.list
    if grep -Fqx "LABEL arch" /boot/extlinux/extlinux.conf; then
        test -s /boot/Image
        mkinitcpio -c /etc/mkinitcpio.conf -k 7.3.8-1-aarch64-ARCH -g /boot/initramfs-linux.img
        lsinitcpio /boot/initramfs-linux.img > /tmp/stock.list
        grep -F "7.3.8-1-aarch64-ARCH/" /tmp/stock.list >/dev/null
        sha256sum /boot/initramfs-linux.img
    fi
    test -s /boot/initramfs-opiarch-pciefix.img
    if grep -Fqx "LABEL pciefix-text" /boot/extlinux/extlinux.conf; then
        /usr/lib/opiarch/build-splash-initramfs 7.3.8-opiarch-pciefix
        sha256sum /boot/initramfs-opiarch-splash.img
    fi
    sha256sum /boot/initramfs-opiarch-pciefix.img
'
echo "PASS: regenerated configured ARM64 initramfs and verified archive contents"
