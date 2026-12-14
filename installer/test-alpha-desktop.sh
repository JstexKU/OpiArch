#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Run native acceptance on a private writable copy of an official image.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test "$#" = 3
variant=$1
input=$(realpath -e "$2")
profile=$3
case "$variant:$profile" in base:default|touch:default|base:xfce|base:gnome|base:plasma) ;; *) exit 2;; esac
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
if [[ "${OPIARCH_TEST_MOUNT_NS:-}" != true ]]; then
    # Keep all test mounts private from the runner.
    exec unshare --mount --pid --fork --propagation private \
        env OPIARCH_TEST_MOUNT_NS=true bash "$0" "$variant" "$input" "$profile"
fi
work=$(mktemp -d)
image="$work/image.img"
root="$work/root"
mkdir "$root"
loop=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    for target in run sys proc dev boot .snapshots var/cache var/log home .; do
        if mountpoint -q "$root/$target"; then umount "$root/$target" || rc=1; fi
    done
    if [[ -n "$loop" ]]; then losetup -d "$loop" || rc=1; fi
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf -- "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
(cd "$input"; sha256sum -c SHA256SUMS)
zstd -dc "$input/opiarch-$variant-aarch64.img.zst" | dd of="$image" bs=4M conv=sparse status=none
if [[ "$profile" != default ]]; then
    truncate -s +6G "$image"
    sgdisk -e "$image"
    growpart "$image" 2
fi
loop=$(losetup --find --show --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
boot="${loop}p1"
part="${loop}p2"
for dev in "$boot" "$part"; do
    test -b "$dev"
    test "$(lsblk -dn -o PKNAME "$dev")" = "${loop##*/}"
done
mount -t btrfs -o subvol=@ "$part" "$root"
for entry in '@home:home' '@log:var/log' '@cache:var/cache' '@snapshots:.snapshots'; do
    volume="${entry%%:*}"
    dir="${entry#*:}"
    mount -t btrfs -o "subvol=$volume" "$part" "$root/$dir"
done
if [[ "$profile" != default ]]; then btrfs filesystem resize max "$root"; fi
mount -t vfat "$boot" "$root/boot"
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t tmpfs -o mode=755,nosuid tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
    read -r name major minor <<< "$spec"
    mknod -m 666 "$root/dev/$name" c "$major" "$minor"
done
for dev in "$boot" "$part"; do
    read -r major minor < <(stat -c '%t %T' "$dev")
    mknod -m 600 "$root$dev" b "$((16#$major))" "$((16#$minor))"
done
ln -s /proc/self/fd "$root/dev/fd"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$root/run"
if [[ "$profile" == default ]]; then
    cp "$repo/desktop/verify-selection.py" "$root/run/alpha-desktop-test.py"
else
    cp "$repo/desktop/test-optional-profile.py" "$root/run/alpha-desktop-test.py"
    cp -L /etc/resolv.conf "$root/run/ci-resolv.conf"
    chroot "$root" /bin/bash -euc 'rm -f /etc/resolv.conf; cp /run/ci-resolv.conf /etc/resolv.conf'
fi
chroot "$root" /usr/bin/env OPIARCH_TEST_ALPHA_LOOP=1 SYSTEMD_OFFLINE=1 \
    /usr/bin/python -B /run/alpha-desktop-test.py "$profile"
