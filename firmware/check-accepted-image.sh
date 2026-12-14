#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
variant="$1"
case "$variant" in base|touch) ;; *) exit 2;; esac
(cd fw-input; sha256sum -c SHA256SUMS)
test "$(cat fw-input/git-commit.txt)" = 846368337d587b4ac9df5c308f522ad5d9a50181
work=$(mktemp -d)
root="$work/root"
image="$work/image.img"
mkdir "$root"
loop=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if mountpoint -q "$root"; then umount "$root" || rc=1; fi
    if [[ -n "$loop" ]]; then losetup -d "$loop" || rc=1; fi
    if ! mountpoint -q "$root"; then rm -rf "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
zstd -dc "fw-input/opiarch-$variant-aarch64.img.zst" | dd of="$image" bs=4M conv=sparse status=none
sha256sum "$image" > "$work/before"
loop=$(losetup --find --show --read-only --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
part="${loop}p2"
test "$(lsblk -dn -o PKNAME "$part")" = "${loop##*/}"
test "$(blockdev --getro "$part")" = 1
mount -t btrfs -o ro,nosuid,nodev,noexec,subvol=@,rescue=nologreplay "$part" "$root"
python3 firmware/check-pacman-paths.py --root "$root" --fresh
umount "$root"
losetup -d "$loop"
loop=
sha256sum -c "$work/before"
echo "PASS: accepted image unchanged; no current ownership or compressed-path conflicts"
