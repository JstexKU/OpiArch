#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test -f /.dockerenv
test ! -e /var/lib/opiarch/admin-ready
test ! -e /var/lib/opiarch/setup-complete
cmp /usr/bin/opiarch-firstboot /layer/firstboot-entry.py
install -Dm755 /layer/opiarch-desktop.py /usr/bin/opiarch-desktop
install -Dm755 /layer/opiarch-control-center.py /usr/bin/opiarch-control-center
install -Dm755 /layer/opiarch-inventory.py /usr/bin/opiarch-inventory
test "$(systemctl --root=/ get-default)" = multi-user.target
test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
test ! -e /etc/systemd/system/display-manager.service
test ! -e /var/lib/opiarch/desktop.json
test ! -e /etc/pacman.d/gnupg
test ! -s /etc/machine-id
test -z "$(find /etc/ssh -name 'ssh_host_*_key' -print)"
pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
# Run as an ordinary account with no login credentials; no test account is created.
runuser -u nobody -- opiarch-desktop inventory > /tmp/opiarch-inventory.json
python3 -c 'import json; d=json.load(open("/tmp/opiarch-inventory.json")); assert d["architecture"]=="aarch64"; assert d["root"]["total_bytes"]>0; assert "network" in d and "thermal" in d and "zram" in d'
runuser -u nobody -- opiarch-desktop presets
rm /tmp/opiarch-inventory.json
echo "PASS: unprivileged shared inventory and presets; no package downloads"
