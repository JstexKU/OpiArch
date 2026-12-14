#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
variant="$1"
case "$variant" in base|touch) ;; *) exit 2;; esac
archive="$repo/audit-input/opiarch-$variant-aarch64.img.zst"
(cd audit-input; sha256sum -c SHA256SUMS)
receipt="$2"
read -r commit digest < <(jq -er --arg variant "$variant" '
    .accepted_candidate as $candidate |
    .images[] | select(.variant == $variant and .commit == $candidate.commit and .run_id == $candidate.run) |
    [.commit,.image_sha256] | @tsv' "$receipt")
[[ "$commit" =~ ^[a-f0-9]{40}$ && "$digest" =~ ^[a-f0-9]{64}$ ]]
test "$(cat audit-input/git-commit.txt)" = "$commit"
echo "$digest  $archive" | sha256sum -c -
work=$(mktemp -d)
image="$work/image.img"
root="$work/root"
mkdir "$root"
loop=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    for p in "$root/.snapshots" "$root/var/cache" "$root/var/log" "$root/home" "$root/boot" "$root"; do
        if mountpoint -q "$p"; then umount "$p" || rc=1; fi
    done
    if [[ -n "$loop" ]]; then losetup -d "$loop" || rc=1; fi
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
zstd -dc "$archive" | dd of="$image" bs=4M conv=sparse status=none
sha256sum "$image" > "$work/before"
loop=$(losetup --find --show --read-only --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
test "$(blockdev --getro "$loop")" = 1
udevadm settle
for p in "${loop}p1" "${loop}p2"; do
    test -b "$p"
    test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
    test "$(blockdev --getro "$p")" = 1
done
mount -t btrfs -o ro,nosuid,nodev,noexec,subvol=@,rescue=nologreplay "${loop}p2" "$root"
for entry in '@home:home' '@log:var/log' '@cache:var/cache' '@snapshots:.snapshots'; do
    vol="${entry%%:*}"; dir="${entry#*:}"
    mount -t btrfs -o "ro,nosuid,nodev,noexec,subvol=$vol,rescue=nologreplay" "${loop}p2" "$root/$dir"
done
mount -t vfat -o ro,nosuid,nodev,noexec "${loop}p1" "$root/boot"
mkdir -p audit-output
rc=0
python3 security/audit-image.py "$root" "$variant" "audit-output/inventory.json" || rc=$?
for p in "$root/.snapshots" "$root/var/cache" "$root/var/log" "$root/home" "$root/boot" "$root"; do umount "$p"; done
losetup -d "$loop"
loop=
sha256sum -c "$work/before"
echo "PASS: audited source image unchanged"
exit "$rc"
