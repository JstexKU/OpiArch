#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Native ARM64 GitHub-hosted CI; isolated mount namespace on disposable image.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
root=$(realpath -e -- "${1:?image root}")
work=$(realpath -e -- "${2:?temporary directory}")
test "$root" = "$work/root"
test -f "$work/image.img"
test ! -e "$root/var/lib/opiarch/admin-ready"
unshare --mount --propagation private bash -se -- "$root" "$work" <<'CHROOT'
set -euo pipefail
root=$1
work=$2
mkdir -p "$work/pkg-cache" "$root/var/cache/pacman/pkg" "$root/run" "$root/proc" "$root/dev"
mount --bind "$work/pkg-cache" "$root/var/cache/pacman/pkg"
mount -t proc proc "$root/proc"
mount -t tmpfs -o mode=755,nosuid tmpfs "$root/dev"
for node in null zero random urandom full tty; do
    touch "$root/dev/$node"
    mount --bind "/dev/$node" "$root/dev/$node"
done
ln -s /proc/self/fd "$root/dev/fd"
ln -s /proc/self/fd/0 "$root/dev/stdin"
ln -s /proc/self/fd/1 "$root/dev/stdout"
ln -s /proc/self/fd/2 "$root/dev/stderr"
mkdir -p "$root/dev/shm" "$root/dev/pts"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$root/dev/shm"
mount -t devpts -o newinstance,ptmxmode=0666,mode=0620 devpts "$root/dev/pts"
ln -s pts/ptmx "$root/dev/ptmx"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$root/run"
# Save even a dangling resolver symlink; never persist runner DNS settings.
cp -a --no-dereference "$root/etc/resolv.conf" "$work/resolv.conf.original"
rm "$root/etc/resolv.conf"
cp -L /etc/resolv.conf "$root/etc/resolv.conf"
cleanup() {
    rc=$?
    chroot "$root" /usr/bin/gpgconf --homedir /etc/pacman.d/gnupg --kill all || true
    rm -f "$root/etc/resolv.conf"
    mv "$work/resolv.conf.original" "$root/etc/resolv.conf"
    rm -rf "$root/etc/pacman.d/gnupg" "$root/root/.gnupg"
    exit "$rc"
}
trap cleanup EXIT
c() { chroot "$root" /usr/bin/env LC_ALL=C "$@"; }
protected=(linux-aarch64 linux-opiarch opiarch-kernel-hooks uboot-opiarch)
c pacman -Q "${protected[@]}" > "$work/kernel-before"
c pacman-key --init
c pacman-key --populate archlinuxarm
# Same refreshed databases for planning and the full signed transaction.
c pacman -Sy --disable-sandbox-filesystem --noconfirm
packages=(gnome-control-center phosh-mobile-settings)
c pacman -Sup --needed --print-format '%n' "${packages[@]}" > "$work/transaction-plan"
if grep -Ex 'linux-aarch64|linux-opiarch|opiarch-kernel-hooks|uboot-opiarch' "$work/transaction-plan"; then
    echo "Kernel/loader transaction refused; accepted boot must remain byte-identical" >&2
    exit 1
fi
c pacman -Su --disable-sandbox-filesystem --noconfirm --needed "${packages[@]}"
c pacman -Q "${packages[@]}"
c pacman -Q "${protected[@]}" > "$work/kernel-after"
cmp "$work/kernel-before" "$work/kernel-after"
c pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
c pacman -Qqo /usr/share/applications/org.gnome.Settings.desktop | grep -Fx gnome-control-center
c pacman -Qqo /usr/share/applications/mobi.phosh.MobileSettings.desktop | grep -Fx phosh-mobile-settings
test ! -e "$root/etc/systemd/system/display-manager.service"
echo "PASS: signed settings installation, protected package versions unchanged"
CHROOT
