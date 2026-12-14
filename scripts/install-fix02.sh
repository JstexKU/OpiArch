#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Disposable image root only; no physical media operations.
set -euo pipefail
root=$(realpath -e -- "${1:?target root}")
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
test "$root" != /
test -f "$root/usr/share/opiarch/default-desktop"
test ! -e "$root/var/lib/opiarch/admin-ready"
install -Dm755 "$repo/config/opiarch-firstboot.py" "$root/usr/lib/opiarch/firstboot-core.py"
install -Dm755 "$repo/desktop/firstboot-entry.py" "$root/usr/bin/opiarch-firstboot"
install -Dm644 "$repo/desktop/setup-tui.py" "$root/usr/lib/opiarch/setup-tui.py"
install -Dm755 "$repo/overlays/base/usr/lib/opiarch/console-login" "$root/usr/lib/opiarch/console-login"
install -Dm644 "$repo/overlays/base/etc/systemd/system/getty@tty1.service.d/opiarch.conf" "$root/etc/systemd/system/getty@tty1.service.d/opiarch.conf"
install -Dm644 "$repo/desktop/profiles.json" "$root/usr/share/opiarch/desktop-profiles.json"
install -Dm644 "$repo/profiles/base/packages.json" "$root/usr/share/opiarch/packages.json"
bash "$repo/desktop/install-control-center.sh" "$root"
install -Dm755 "$repo/firmware/install-confirmed.sh" "$root/usr/bin/opiarch-install-firmware"
for p in confirmed.sha256 install-local.sh check-pacman-paths.py; do
    install -Dm644 "$repo/firmware/$p" "$root/usr/lib/opiarch/firmware/$p"
done
install -Dm644 "$repo/overlays/base/etc/opiarch/mirrors" "$root/etc/opiarch/mirrors"
install -Dm755 "$repo/scripts/opiarch-mirrors.py" "$root/usr/bin/opiarch-mirrors"
sed 's/^/Server = /' "$root/etc/opiarch/mirrors" > "$root/etc/pacman.d/mirrorlist"
python3 - "$root/etc/pacman.conf" <<'PY'
from pathlib import Path
import re, sys
p = Path(sys.argv[1])
s = p.read_text()
s, n = re.subn(r"(?m)^#?\s*ParallelDownloads\s*=.*$", "ParallelDownloads = 5", s, count=1)
if not n:
    s = s.replace("[options]", "[options]\nParallelDownloads = 5", 1)
p.write_text(s)
PY
# NM owns both wired and wireless interfaces. Retain resolved for DNS.
# Mask upstream networkd activation routes in fresh images only.
systemctl --root="$root" disable systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service
systemctl --root="$root" mask systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service
systemctl --root="$root" enable NetworkManager.service systemd-resolved.service bluetooth.service
for unit in NetworkManager.service systemd-resolved.service bluetooth.service; do
    test "$(systemctl --root="$root" is-enabled "$unit")" = enabled
done
for unit in systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service; do
    test "$(systemctl --root="$root" is-enabled "$unit" || true)" = masked
done
python3 "$repo/firmware/check-pacman-paths.py" --root "$root" --fresh
echo "PASS: FIX-02 local wizard, network service selection, firmware importer, mirror tool and desktop profile overlay"
