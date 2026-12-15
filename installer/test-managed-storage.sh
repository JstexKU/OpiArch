#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Requires the disposable CI runner's loop and mount support. No device input.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
work=$(mktemp -d)
image="$work/source.img"
result="$work/target.img"
top="$work/top"
boot="$work/boot"
mkdir "$top" "$boot" "$work/bin"
from_backup=false
layout_flags=(--splash --no-stock)
stock=false
for option in "$@"; do
    case "$option" in
        --backup) from_backup=true ;;
        --legacy-kernel) stock=true; layout_flags=(--splash) ;;
        *) echo "Unexpected fixture option: $option" >&2; exit 2 ;;
    esac
done
patched_release=7.3.8-opiarch-pciefix
stock_release=7.3.8-1-aarch64-ARCH
loop=
cleanup() {
    rc=$?
    for path in "$boot" "$top"; do
        if mountpoint -q "$path"; then umount "$path" || rc=1; fi
    done
    [[ -z "$loop" ]] || losetup -d "$loop" || rc=1
    if ! mountpoint -q "$boot" && ! mountpoint -q "$top"; then
        rm -rf -- "$work"
    fi
    exit "$rc"
}
trap cleanup EXIT
attach() {
    loop=$(losetup --find --show --partscan "$1")
    [[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
    test "$(losetup -n -O BACK-FILE "$loop")" = "$1"
    udevadm settle
    test -b "${loop}p1" && test -b "${loop}p2"
}
truncate -s 2G "$image"
sgdisk --clear --new=1:32768:+512M --typecode=1:0700 --new=2:0:0 --typecode=2:8300 "$image"
attach "$image"
mkfs.vfat -F32 "${loop}p1"
mkfs.btrfs -f "${loop}p2"
mount "${loop}p2" "$top"
mount "${loop}p1" "$boot"
for vol in @ @home @log @cache @snapshots; do btrfs subvolume create "$top/$vol"; done
id=ad8271390a204e79a7f39e60
btrfs subvolume create "$top/@opiarch-restore-$id"
mkdir "$top/@snapshots/opiarch"
btrfs subvolume create "$top/@snapshots/opiarch/nested"
echo test-recovery > "$top/@snapshots/opiarch/pending.json"
root="$top/@"
mkdir -p "$root/etc" "$root/var/lib/opiarch" "$root/usr/share/opiarch" "$root/var/lib/pacman/local" \
    "$root/usr/lib/modules/$patched_release" "$top/@home/user" "$boot/dtbs/rockchip"
touch "$root/usr/share/opiarch/sd-layout-v1" "$root/var/lib/opiarch/setup-complete"
touch "$root/usr/lib/modules/$patched_release/modules.dep"
mkdir -p "$root/usr/share/opiarch/uboot"
printf synthetic > "$root/usr/share/opiarch/uboot/u-boot-rockchip.bin"
echo persistent > "$top/@home/user/file"
echo test-only > "$root/etc/machine-id"
printf 'fixture\n' > "$root/etc/migration-data"
chmod 0640 "$root/etc/migration-data"
ln "$root/etc/migration-data" "$root/etc/migration-link"
ln -s migration-data "$root/etc/migration-symlink"
setfacl -m u:12345:r-- "$root/etc/migration-data"
setfattr -n user.opiarch -v migration "$root/etc/migration-data"
ru=$(blkid -s UUID -o value "${loop}p2")
bu=$(blkid -s UUID -o value "${loop}p1")
python3 installer/image-layout.py configs "$ru" "$bu" "$work/config" "${layout_flags[@]}"
# Exercise an equivalent fstab from a configured user installation.
{
    printf '%s\n' '# Edited stock mount table'
    grep '^UUID=' "$work/config/fstab" | tac | sed -e 's/subvol=@/subvol=\/@/' -e 's/umask=0077/umask=77/'
} > "$root/etc/fstab"
install -Dm 644 "$work/config/extlinux.conf" "$boot/extlinux/extlinux.conf"
printf 'LABEL recovery-%s\n  APPEND root=UUID=%s rootflags=subvol=@opiarch-restore-%s rw\n' \
    "$id" "$ru" "$id" >> "$boot/extlinux/extlinux.conf"
printf 'Linux version %s synthetic\n' "$patched_release" > "$boot/Image-opiarch-pciefix"
for initrd in initramfs-opiarch-pciefix.img initramfs-opiarch-splash.img; do
    printf 'usr/lib/modules/%s/kernel/synthetic.ko\n' "$patched_release" > "$boot/$initrd"
done
printf 'synthetic\n' > "$boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb"
if "$stock"; then
    mkdir "$root/usr/lib/modules/$stock_release"
    touch "$root/usr/lib/modules/$stock_release/modules.dep"
    printf 'Linux version %s synthetic\n' "$stock_release" > "$boot/Image"
    printf 'usr/lib/modules/%s/kernel/synthetic.ko\n' "$stock_release" > "$boot/initramfs-linux.img"
    printf 'synthetic\n' > "$boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb"
fi
# Fake only the initramfs decoder: the rest of the migration, including kernel
# release matching, uses real storage tools on disposable GPT/loop files.
printf '#!/usr/bin/env bash\ntest "$1" = -l && cat -- "$2"\n' > "$work/bin/lsinitcpio"
chmod +x "$work/bin/lsinitcpio"
export PATH="$work/bin:$PATH"
if "$from_backup"; then
    mkdir "$work/restic" "$work/staging" "$work/extracted"
    mkdir "$work/staging/tree"
    rsync -aHAX "$root/" "$work/staging/tree/@/"
    rsync -aHAX "$top/@home/" "$work/staging/tree/@home/"
    mkdir "$work/staging/tree/"{@log,@cache,@snapshots}
    rsync -aHAX "$boot/" "$work/staging/boot/"
    python3 - "$ru" "$bu" "$work/staging" <<'PY_BACKUP'
import hashlib
import json
from pathlib import Path
import sys
ru, bu, target = sys.argv[1:]
base = Path(target)
files = {str(f.relative_to(base / "boot")): hashlib.sha256(f.read_bytes()).hexdigest()
         for f in (base / "boot").rglob("*") if f.is_file()}
(base / "checkpoint.json").write_text(json.dumps({"schema": 1, "profile": "complete",
    "root_volume": "@", "root_uuid": ru, "boot_uuid": bu, "boot_files": files}))
PY_BACKUP
    printf '%s\n' fixture-only-passphrase > "$work/secret"
    restic=(restic --no-cache -r "$work/restic" --password-file "$work/secret")
    "${restic[@]}" init
    "${restic[@]}" backup --tag opiarch,complete "$work/staging"
    "${restic[@]}" check --read-data
    "${restic[@]}" restore latest --verify --target "$work/extracted"
    restored="$work/extracted$work/staging"
    diff -qr "$work/staging" "$restored"
fi
umount "$boot"
umount "$top"
losetup -d "$loop"
loop=
sha256sum "$image" > "$work/source.sha256"
checksum=$(cut -d' ' -f1 "$work/source.sha256")
if "$from_backup"; then
    restored_sha=$(sha256sum "$restored/checkpoint.json" | cut -d' ' -f1)
    bash installer/migrate-offline-image.sh nvme "$restored" "$result" 3 --confirm-new-image \
        --from-backup configured 512 "$restored_sha"
else
    wrong=$(printf '%064d' 0)
    if bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
        --reuse-initramfs configured 512 "$wrong"; then exit 1; fi
    test ! -e "$result"
    bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
        --reuse-initramfs configured 512 "$checksum"
    if bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
        --reuse-initramfs configured 512 "$checksum"; then exit 1; fi
fi
sha256sum -c "$work/source.sha256"
sgdisk --verify "$result"
attach "$result"
mount -o ro,subvolid=5,rescue=nologreplay "${loop}p2" "$top"
mount -o ro "${loop}p1" "$boot"
new=$(blkid -s UUID -o value "${loop}p2")
test "$new" != "$ru"
test "$(blkid -s UUID -o value "${loop}p1")" != "$bu"
grep -q "root=UUID=$new" "$boot/extlinux/extlinux.conf"
! grep -qE 'recovery-|@opiarch-restore-' "$boot/extlinux/extlinux.conf"
if "$stock"; then
    grep -Fx 'LABEL arch' "$boot/extlinux/extlinux.conf"
    test -f "$top/@/usr/lib/modules/$stock_release/modules.dep"
else
    ! grep -Fx 'LABEL arch' "$boot/extlinux/extlinux.conf"
    test ! -e "$boot/Image"
    test ! -e "$top/@/usr/lib/modules/$stock_release"
fi
grep -q "UUID=$new /home" "$top/@/etc/fstab"
test -z "$(ls -A "$top/@snapshots")"
test "$(cat "$top/@home/user/file")" = persistent
test "$(cat "$top/@/etc/machine-id")" = test-only
test "$(stat -c '%a' "$top/@/etc/migration-data")" = 640
test "$top/@/etc/migration-data" -ef "$top/@/etc/migration-link"
test "$(readlink "$top/@/etc/migration-symlink")" = migration-data
getfacl -ncp "$top/@/etc/migration-data" | grep -Fx 'user:12345:r--'
test "$(getfattr --only-values -n user.opiarch "$top/@/etc/migration-data")" = migration
echo "PASS: managed image GPT, stale digest, no-clobber, boot ABI, configured copy and recovery isolation"
