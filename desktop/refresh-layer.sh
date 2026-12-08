#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test -f /.dockerenv
test ! -e /var/lib/opiarch/admin-ready
test ! -e /var/lib/opiarch/setup-complete
test -f /usr/bin/opiarch-firstboot
# Use exact source of the accepted Base firstboot core, not a second account implementation.
cmp /usr/bin/opiarch-firstboot /base-config/opiarch-firstboot.py
install -Dm755 /base-config/opiarch-firstboot.py /usr/lib/opiarch/firstboot-core.py
install -Dm755 /layer/firstboot-entry.py /usr/bin/opiarch-firstboot
install -Dm644 /layer/setup-tui.py /usr/lib/opiarch/setup-tui.py
install -Dm755 /layer/opiarch-desktop.py /usr/bin/opiarch-desktop
bash /layer/install-control-center.sh /
install -Dm644 /layer/profiles.json /usr/share/opiarch/desktop-profiles.json
systemctl --root=/ disable opiarch-desktop-firstboot.path
rm -f /etc/systemd/system/opiarch-desktop-firstboot.path /etc/systemd/system/opiarch-desktop-firstboot.service
for unit in gdm sddm lightdm; do
    install -d "/etc/systemd/system/$unit.service.d"
    printf '[Unit]\nConditionPathExists=/var/lib/opiarch/setup-complete\n' \
        > "/etc/systemd/system/$unit.service.d/opiarch-firstboot.conf"
done
test "$(systemctl --root=/ get-default)" = multi-user.target
test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
test ! -e /etc/systemd/system/display-manager.service
test ! -e /var/lib/opiarch/desktop.json
test ! -e /etc/pacman.d/gnupg
test ! -s /etc/machine-id
test -z "$(find /etc/ssh -name 'ssh_host_*_key' -print)"
pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
echo "PASS: synchronous first-boot profile selection overlay, no package downloads"
