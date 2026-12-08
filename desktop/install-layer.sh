#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
profile="$1"
case "$profile" in cli|phosh) ;; *) exit 2;; esac
install -Dm755 /layer/opiarch-desktop.py /usr/bin/opiarch-desktop
install -Dm644 /layer/profiles.json /usr/share/opiarch/desktop-profiles.json
install -Dm755 /layer/opiarch-control-center.py /usr/bin/opiarch-control-center
install -Dm755 /layer/apply-desktop /usr/lib/opiarch/apply-desktop
install -Dm644 /layer/org.opiarch.desktop.policy /usr/share/polkit-1/actions/org.opiarch.desktop.policy
install -Dm644 /layer/org.opiarch.ControlCenter.desktop /usr/share/applications/org.opiarch.ControlCenter.desktop
install -Dm644 /layer/opiarch-desktop-firstboot.path /etc/systemd/system/opiarch-desktop-firstboot.path
install -Dm644 /layer/opiarch-desktop-firstboot.service /etc/systemd/system/opiarch-desktop-firstboot.service
printf '%s\n' "$profile" > /usr/share/opiarch/default-desktop
systemctl --root=/ enable opiarch-desktop-firstboot.path
systemctl --root=/ set-default multi-user.target
if [[ "$profile" == phosh ]]; then
    # Install only the new graphical login / GUI dependencies, reusing Touch.
    pacman-key --init
    pacman-key --populate archlinuxarm
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed gdm python-gobject gtk4 libadwaita polkit gnome-console wireless-regdb
    pacman -Q gdm python-gobject gtk4 libadwaita polkit gnome-console wireless-regdb
    test -x /usr/bin/kgx
    test -f /usr/share/wayland-sessions/phosh.desktop
    test -f /usr/lib/systemd/system/gdm.service
    grep -E '^Exec=' /usr/share/wayland-sessions/phosh.desktop
    test "$(pacman -Qqo /usr/share/wayland-sessions/phosh.desktop)" = phosh
    systemctl --root=/ disable gdm.service
    python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk, Adw; print("PASS: GTK4 and Libadwaita imports")'
    pacman -Scc --noconfirm
    rm -rf /etc/pacman.d/gnupg /root/.gnupg
fi
# Check all profile plans; optional profiles are not installed or accepted here.
for p in cli phosh plasma gnome xfce; do
    opiarch-desktop plan --profile "$p" --group console
done
test "$(systemctl --root=/ get-default)" = multi-user.target
test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
test "$(systemctl --root=/ is-enabled opiarch-desktop-firstboot.path)" = enabled
test ! -e /etc/systemd/system/display-manager.service
test ! -e /var/lib/opiarch/admin-ready
test ! -e /var/lib/opiarch/setup-complete
test ! -e /var/lib/opiarch/desktop.json
test ! -s /etc/machine-id
test ! -e /etc/pacman.d/gnupg
rm -f /etc/ssh/ssh_host_* /var/lib/systemd/random-seed
find /var/log -type f -delete
pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
test -s /boot/initramfs-opiarch-pciefix.img
echo "PASS: desktop layer installed; login is gated on first-boot completion"
