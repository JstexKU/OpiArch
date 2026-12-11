#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Trusted build-time overlay only. Never exposed as a Polkit action.
set -euo pipefail
layer=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(realpath -e -- "${1:?target root required}")
test -d "$root/usr"
install -Dm755 "$layer/opiarch-control-center.py" "$root/usr/bin/opiarch-control-center"
install -Dm755 "$layer/opiarch-desktop.py" "$root/usr/bin/opiarch-desktop"
install -Dm755 "$layer/apply-desktop" "$root/usr/lib/opiarch/apply-desktop"
install -Dm755 "$layer/install-desktop" "$root/usr/lib/opiarch/install-desktop"
install -Dm644 "$layer/org.opiarch.desktop.policy" "$root/usr/share/polkit-1/actions/org.opiarch.desktop.policy"
install -Dm644 "$layer/org.opiarch.ControlCenter.desktop" "$root/usr/share/applications/org.opiarch.ControlCenter.desktop"
icon="$root/usr/share/opiarch/branding/logo.svg"
if [[ ! -f "$icon" ]]; then icon="$layer/org.opiarch.ControlCenter.svg"; fi
install -Dm644 "$icon" "$root/usr/share/icons/hicolor/scalable/apps/org.opiarch.ControlCenter.svg"
