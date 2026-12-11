#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Read-only A/B evidence. No connection names, addresses, keys or raw journal.
set -euo pipefail
export LC_ALL=C
printf 'kernel=%s\n' "$(uname -r)"
if [[ -r /sys/firmware/fdt ]]; then
    sha256sum /sys/firmware/fdt | awk '{print "live_fdt_sha256=" $1}'
else
    printf 'live_fdt_sha256=unavailable\n'
fi
for module in brcmfmac brcmfmac_cyw brcmutil cfg80211; do
    filename=$(modinfo -F filename "$module" 2>/dev/null || :)
    if [[ -f "$filename" ]]; then
        printf '%s_sha256=%s\n' "$module" "$(sha256sum "$filename" | cut -d' ' -f1)"
        printf '%s_vermagic=%s\n' "$module" "$(modinfo -F vermagic "$module")"
    else
        printf '%s=unavailable\n' "$module"
    fi
done
read_field() {
    if [[ -r "$1" ]]; then cat "$1"; else printf 'unavailable\n'; fi
}
for device in /sys/bus/sdio/devices/*; do
    [[ -d "$device" ]] || continue
    driver=unbound
    [[ ! -L "$device/driver" ]] || driver=$(basename -- "$(readlink -- "$device/driver")")
    printf 'sdio_vendor=%s sdio_device=%s driver=%s runtime_status=%s power_control=%s\n' \
        "$(read_field "$device/vendor")" "$(read_field "$device/device")" "$driver" \
        "$(read_field "$device/power/runtime_status")" "$(read_field "$device/power/control")"
done
if command -v nmcli >/dev/null 2>&1; then
    nmcli --version
fi
if command -v wpa_supplicant >/dev/null 2>&1; then
    wpa_supplicant -v
fi
