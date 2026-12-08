#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
work=$(mktemp -d)
src="$work/src"
dst="$work/dst"
sb="$work/sb"
db="$work/db"
mkdir "$src" "$dst" "$sb" "$db"
loops=()
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    for p in "$db" "$sb" "$dst" "$src"; do
        if mountpoint -q "$p"; then umount "$p" || rc=1; fi
    done
    for l in "${loops[@]}"; do losetup -d "$l" || rc=1; done
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf -- "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
uname -r
for n in src dst sb db; do
    size=512M
    [[ "$n" == sb || "$n" == db ]] && size=96M
    truncate -s "$size" "$work/$n.img"
    l=$(losetup --find --show "$work/$n.img")
    [[ "$l" =~ ^/dev/loop[0-9]+$ ]]
    test "$(losetup -n -O BACK-FILE "$l")" = "$work/$n.img"
    loops+=("$l")
    if [[ "$n" == sb || "$n" == db ]]; then mkfs.vfat -F32 "$l"; else mkfs.btrfs -f "$l"; fi
    mount "$l" "$work/$n"
done
for top in "$src" "$dst"; do
    for v in @ @home @log @cache @snapshots; do btrfs subvolume create "$top/$v"; done
done
mkdir -p "$src/@/var/lib/opiarch" "$src/@/etc/ssh" "$src/@/home" "$src/@/boot" \
    "$src/@/var/log" "$src/@/var/cache" "$src/@/.snapshots" "$src/@/run" "$src/@/tmp" "$src/@home/user"
printf '{}\n' > "$src/@/var/lib/opiarch/setup-complete"
printf 'test-only-machine-id\n' > "$src/@/etc/machine-id"
printf 'test-only-host-key\n' > "$src/@/etc/ssh/ssh_host_test_key"
printf 'test-only-data\n' > "$src/@home/user/file"
chown 1000:1000 "$src/@home/user/file"
chmod 640 "$src/@home/user/file"
ln "$src/@home/user/file" "$src/@home/user/hardlink"
ln -s file "$src/@home/user/symlink"
setfattr -n user.opiarch -v metadata "$src/@home/user/file"
setfacl -m u:1001:r "$src/@home/user/file"
printf 'exclude runtime\n' > "$src/@/run/volatile"
printf 'boot data\n' > "$sb/Image"
sync
umount "$sb"
umount "$src"
# Linux 6.16 removed the standalone nologreplay option. The unified
# rescue=nologreplay syntax is supported since 5.9. Only disable log
# replay, never ignore corrupt roots or checksums.
btrfs check --readonly "${loops[0]}"
blockdev --setro "${loops[0]}"
blockdev --setro "${loops[2]}"
test "$(blockdev --getro "${loops[0]}")" = 1
test "$(blockdev --getro "${loops[2]}")" = 1
sha256sum "$work/src.img" "$work/sb.img" > "$work/source.sha256"
if ! mount -t btrfs -o ro,subvolid=5,rescue=nologreplay "${loops[0]}" "$src"; then
    echo "Read-only source mount failed; kernel diagnostics:" >&2
    dmesg | tail -n 100 >&2 || true
    exit 32
fi
mount -t vfat -o ro "${loops[2]}" "$sb"
findmnt --mountpoint "$src"
findmnt --mountpoint "$sb"
python3 - "$src" "$dst" "$sb" "$db" <<'PY'
import importlib.util
import sys
spec = importlib.util.spec_from_file_location("copy_system", "installer/copy-system.py")
copy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copy)
print(copy.copy_system(*sys.argv[1:]))
PY
test "$(stat -c %u:%g "$dst/@home/user/file")" = 1000:1000
test "$(stat -c %i "$dst/@home/user/file")" = "$(stat -c %i "$dst/@home/user/hardlink")"
test "$(readlink "$dst/@home/user/symlink")" = file
test "$(getfattr --only-values -n user.opiarch "$dst/@home/user/file")" = metadata
getfacl -cn "$dst/@home/user/file" | grep -q '^user:1001:r--'
cmp "$src/@/etc/machine-id" "$dst/@/etc/machine-id"
cmp "$src/@/etc/ssh/ssh_host_test_key" "$dst/@/etc/ssh/ssh_host_test_key"
test ! -e "$dst/@/run/volatile"
cmp "$sb/Image" "$db/Image"
ru=$(blkid -s UUID -o value "${loops[1]}")
bu=$(blkid -s UUID -o value "${loops[3]}")
python3 installer/image-layout.py configs "$ru" "$bu" "$work/config"
install -m644 "$work/config/fstab" "$dst/@/etc/fstab"
mkdir "$db/extlinux"
cp "$work/config/extlinux.conf" "$db/extlinux/extlinux.conf"
grep -q "root=UUID=$ru" "$db/extlinux/extlinux.conf"
test "$(blkid -s UUID -o value "${loops[0]}")" != "$ru"
test "$(blkid -s UUID -o value "${loops[2]}")" != "$bu"
sync
umount "$sb"
umount "$src"
sha256sum -c "$work/source.sha256"
echo "PASS: source images unchanged byte-for-byte"
echo "PASS: offline migration fixture preserves metadata, accounts/identity files, boot data, subvolumes and distinct UUIDs"
