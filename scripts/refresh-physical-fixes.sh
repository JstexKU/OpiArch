#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Run only in a disposable native ARM64 container with read-only source mount.
set -euo pipefail
test -f /.dockerenv
test "$(uname -m)" = aarch64
test "$(id -u)" = 0
variant="$1"
case "$variant" in base|touch) ;; *) exit 2 ;; esac
for state in admin-ready setup-complete bootstrap-attempted desktop.json; do
    test ! -e "/var/lib/opiarch/$state"
done
test -f /usr/lib/opiarch/firstboot-core.py
test -f /usr/share/opiarch/default-desktop
test "$(cat /usr/share/opiarch/default-desktop)" = "$( [[ "$variant" == base ]] && echo cli || echo phosh )"
kernel_packages=(linux-opiarch linux-aarch64 opiarch-kernel-hooks uboot-opiarch)
pacman -Q "${kernel_packages[@]}" > /tmp/opiarch-kernel-before
# Verify exact custom Image, DTB and packaged loader survive package refresh.
sha256sum /boot/Image-opiarch-pciefix /boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb /usr/share/opiarch/uboot/u-boot-rockchip.bin > /tmp/opiarch-boot-before
packages=(wireless-regdb)
if [[ "$variant" == touch ]]; then packages+=(gnome-console gnome-control-center phosh-mobile-settings); fi
pacman-key --init
pacman-key --populate archlinuxarm
# Coherent signed upgrade, not a partial install. Fail if the accepted kernel
# package versions or immutable boot binaries change; never compile a kernel.
pacman -Syu --disable-sandbox-filesystem --noconfirm --needed "${packages[@]}"
pacman -Q "${packages[@]}"
pacman -Q "${kernel_packages[@]}" > /tmp/opiarch-kernel-after
cmp /tmp/opiarch-kernel-before /tmp/opiarch-kernel-after
sha256sum -c /tmp/opiarch-boot-before
test -s /boot/initramfs-opiarch-pciefix.img
test -s /boot/initramfs-linux.img
# The accepted rootfs has the synchronous firstboot wrapper and core.
# Refresh both, not just the wrapper, preserving existing boot/service gates.
install -Dm755 /source/config/opiarch-firstboot.py /usr/lib/opiarch/firstboot-core.py
install -Dm755 /source/desktop/firstboot-entry.py /usr/bin/opiarch-firstboot
install -Dm644 /source/desktop/setup-tui.py /usr/lib/opiarch/setup-tui.py
bash /source/desktop/install-control-center.sh /
install -Dm644 /source/desktop/profiles.json /usr/share/opiarch/desktop-profiles.json
install -Dm644 /source/profiles/base/packages.json /usr/share/opiarch/packages.json
mapfile -t required < <(opiarch-config required)
pacman -Q "${required[@]}"
pacman -Qqo /usr/lib/firmware/regulatory.db
if [[ "$variant" == touch ]]; then
    test -x /usr/bin/kgx
    test "$(pacman -Qqo /usr/bin/kgx)" = gnome-console
    test -f /usr/share/wayland-sessions/phosh.desktop
fi
pacman -Scc --noconfirm
rm -rf /etc/pacman.d/gnupg /root/.gnupg /root/.ssh
rm -f /etc/ssh/ssh_host_* /var/lib/systemd/random-seed /root/.bash_history
rm -rf /var/lib/NetworkManager/* /etc/NetworkManager/system-connections/*
: > /etc/machine-id
find /var/log -type f -delete
rm -f /tmp/opiarch-kernel-before /tmp/opiarch-kernel-after /tmp/opiarch-boot-before
test "$(systemctl --root=/ get-default)" = multi-user.target
test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
test ! -e /etc/systemd/system/display-manager.service
test ! -e /etc/pacman.d/gnupg
pacman -Q > /var/lib/opiarch-build-packages.txt
echo "PASS: refreshed source and signed packages; kernel versions and custom boot bytes unchanged"
