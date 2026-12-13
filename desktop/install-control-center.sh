#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Trusted build-time overlay only. Never exposed as a Polkit action.
set -euo pipefail
layer=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(realpath -e -- "${1:?target root required}")
test -d "$root/usr"
if [[ "${2:-}" != --frontend-only ]]; then
    bash "$layer/install-management.sh" "$root"
fi
install -Dm755 "$layer/opiarch-control-center.py" "$root/usr/bin/opiarch-control-center"
install -Dm644 "$layer/org.opiarch.ControlCenter.desktop" "$root/usr/share/applications/org.opiarch.ControlCenter.desktop"
icon="$root/usr/share/opiarch/branding/logo.svg"
if [[ ! -f "$icon" ]]; then icon="$layer/org.opiarch.ControlCenter.svg"; fi
install -Dm644 "$icon" "$root/usr/share/icons/hicolor/scalable/apps/org.opiarch.ControlCenter.svg"

install -Dm755 "$layer/phosh-login.py" "$root/usr/lib/opiarch/phosh-login"
install -Dm644 "$layer/opiarch-phosh-shell.conf" "$root/usr/lib/systemd/user/mobi.phosh.Shell.service.d/30-opiarch-login.conf"
install -Dm755 "$layer/opiarch-phosh-session" "$root/usr/bin/opiarch-phosh-session"
install -Dm644 "$layer/opiarch-phosh.desktop" "$root/usr/share/wayland-sessions/opiarch-phosh.desktop"
for entry in lstopo qv4l2 qvidcap vim nvim; do
    override="$root/usr/share/opiarch/phosh/applications/$entry.desktop"
    install -d "${override%/*}"
    printf '[Desktop Entry]\nHidden=true\n' > "$override"
    chmod 0644 "$override"
done
install -Dm755 "$layer/compact-keyboards" "$root/usr/lib/opiarch/compact-keyboards"
install -Dm644 "$layer/opiarch-gdm-keyboard.conf" \
    "$root/usr/lib/systemd/user/org.gnome.Shell@gdm.service.d/30-opiarch-keyboard.conf"
