#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
layer=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(realpath -e -- "${1:?target root required}")
test -d "$root/usr"
install -Dm755 "$layer/opiarchctl" "$root/usr/bin/opiarchctl"
install -Dm755 "$layer/opiarch-desktop.py" "$root/usr/bin/opiarch-desktop"
install -Dm755 "$layer/opiarch-inventory.py" "$root/usr/bin/opiarch-inventory"
install -Dm644 "$layer/config-tui.py" "$root/usr/lib/opiarch/config-tui.py"
install -Dm644 "$layer/profiles.json" "$root/usr/share/opiarch/desktop-profiles.json"
install -Dm755 "$layer/apply-desktop" "$root/usr/lib/opiarch/apply-desktop"
install -Dm755 "$layer/apply-updates" "$root/usr/lib/opiarch/apply-updates"
install -Dm755 "$layer/install-desktop" "$root/usr/lib/opiarch/install-desktop"
install -Dm644 "$layer/org.opiarch.desktop.policy" "$root/usr/share/polkit-1/actions/org.opiarch.desktop.policy"
install -Dm644 "$layer/95-opiarch-session-choices.hook" "$root/usr/share/libalpm/hooks/95-opiarch-session-choices.hook"
install -Dm644 "$layer/80-opiarch-source.rules" "$root/usr/lib/udev/rules.d/80-opiarch-source.rules"
install -Dm755 "$layer/source-hint" "$root/usr/lib/opiarch/source-hint"
for file in "$layer"/management/*.py; do
    install -Dm644 "$file" "$root/usr/lib/opiarch/management/${file##*/}"
done
install -Dm755 "$layer/manage-spi-sd" "$root/usr/lib/opiarch/manage-spi-sd"
install -Dm755 "$layer/manage-spi-backup" "$root/usr/lib/opiarch/manage-spi-backup"
install -Dm755 "$layer/manage-greeting" "$root/usr/lib/opiarch/manage-greeting"
install -Dm755 "$layer/manage-snapshots" "$root/usr/lib/opiarch/manage-snapshots"
install -Dm755 "$layer/opiarch-snapshot-recovery" "$root/usr/bin/opiarch-snapshot-recovery"
for unit in opiarch-snapshot.service opiarch-snapshot.timer; do
    install -Dm644 "$layer/$unit" "$root/usr/lib/systemd/system/$unit"
done
install -Dm755 "$layer/apply-performance" "$root/usr/lib/opiarch/apply-performance"
install -Dm644 "$layer/opiarch-performance.service" "$root/usr/lib/systemd/system/opiarch-performance.service"
install -Dm644 "$layer/50-opiarch-performance.preset" "$root/usr/lib/systemd/system-preset/50-opiarch-performance.preset"
install -Dm644 "$layer/96-opiarch-performance.hook" "$root/usr/share/libalpm/hooks/96-opiarch-performance.hook"
install -Dm755 "$layer/sync-rtc" "$root/usr/lib/opiarch/sync-rtc"
for unit in opiarch-rtc-sync.service opiarch-rtc-sync.timer opiarch-rtc-sync.path opiarch-clock-floor.service; do
    install -Dm644 "$layer/$unit" "$root/usr/lib/systemd/system/$unit"
done
install -Dm644 "$layer/97-opiarch-rtc-sync.hook" "$root/usr/share/libalpm/hooks/97-opiarch-rtc-sync.hook"
install -Dm755 "$layer/manage-boot-images" "$root/usr/lib/opiarch/manage-boot-images"
for hook in 97-opiarch-mkinitcpio-guard.hook 99-opiarch-mkinitcpio-splash.hook; do
    install -Dm644 "$layer/$hook" "$root/usr/share/libalpm/hooks/$hook"
done
install -Dm755 "$layer/manage-boot-edid" "$root/usr/lib/opiarch/manage-boot-edid"
install -Dm755 "$layer/apply-repository" "$root/usr/lib/opiarch/apply-repository"
install -Dm755 "$layer/check-updates" "$root/usr/lib/opiarch/check-updates"
for unit in opiarch-update-check.service opiarch-update-daily.timer opiarch-update-weekly.timer; do
    install -Dm644 "$layer/$unit" "$root/usr/lib/systemd/user/$unit"
done
install -Dm644 "$layer/50-opiarch-update-check.preset" "$root/usr/lib/systemd/user-preset/50-opiarch-update-check.preset"
install -Dm755 "$layer/manage-backup" "$root/usr/lib/opiarch/manage-backup"
for unit in opiarch-backup.service opiarch-backup.timer; do
    install -Dm644 "$layer/$unit" "$root/usr/lib/systemd/system/$unit"
done
install -Dm644 "$layer/51-opiarch-backup.preset" "$root/usr/lib/systemd/system-preset/51-opiarch-backup.preset"
