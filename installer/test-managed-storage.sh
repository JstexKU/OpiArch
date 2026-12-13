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
    "$root/usr/lib/modules/test-kernel" "$top/@home/user" "$boot/dtbs/rockchip"
touch "$root/usr/share/opiarch/sd-layout-v1" "$root/var/lib/opiarch/setup-complete"
touch "$root/usr/lib/modules/test-kernel/modules.dep"
mkdir -p "$root/usr/share/opiarch/uboot"
printf synthetic > "$root/usr/share/opiarch/uboot/u-boot-rockchip.bin"
echo persistent > "$top/@home/user/file"
echo test-only > "$root/etc/machine-id"
ru=$(blkid -s UUID -o value "${loop}p2")
bu=$(blkid -s UUID -o value "${loop}p1")
python3 installer/image-layout.py configs "$ru" "$bu" "$work/config" --splash
install -m 644 "$work/config/fstab" "$root/etc/fstab"
install -Dm 644 "$work/config/extlinux.conf" "$boot/extlinux/extlinux.conf"
printf 'LABEL recovery-%s\n  APPEND root=UUID=%s rootflags=subvol=@opiarch-restore-%s rw\n' \
    "$id" "$ru" "$id" >> "$boot/extlinux/extlinux.conf"
for kernel in Image Image-opiarch-pciefix; do printf 'Linux version test-kernel synthetic\n' > "$boot/$kernel"; done
for initrd in initramfs-linux.img initramfs-opiarch-pciefix.img initramfs-opiarch-splash.img; do
    printf 'usr/lib/modules/test-kernel/kernel/synthetic.ko\n' > "$boot/$initrd"
done
for dtb in rk3566-orangepi-3b-v2.1 rk3566-orangepi-3b-v2.1-pciefix; do echo synthetic > "$boot/dtbs/rockchip/$dtb.dtb"; done
# Fake only the initramfs decoder: the rest of the migration, including kernel
# release matching, uses real storage tools on disposable GPT/loop files.
printf '#!/usr/bin/env bash\ntest "$1" = -l && cat -- "$2"\n' > "$work/bin/lsinitcpio"
chmod +x "$work/bin/lsinitcpio"
export PATH="$work/bin:$PATH"
umount "$boot"
umount "$top"
losetup -d "$loop"
loop=
sha256sum "$image" > "$work/source.sha256"
checksum=$(cut -d' ' -f1 "$work/source.sha256")
wrong=$(printf '%064d' 0)
if bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
    --reuse-initramfs configured 512 "$wrong"; then exit 1; fi
test ! -e "$result"
bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
    --reuse-initramfs configured 512 "$checksum"
if bash installer/migrate-offline-image.sh nvme "$image" "$result" 3 --confirm-new-image \
    --reuse-initramfs configured 512 "$checksum"; then exit 1; fi
sha256sum -c "$work/source.sha256"
sgdisk --verify "$result"
attach "$result"
mount -o ro,subvolid=5,rescue=nologreplay "${loop}p2" "$top"
mount -o ro "${loop}p1" "$boot"
new=$(blkid -s UUID -o value "${loop}p2")
test "$new" != "$ru"
grep -q "root=UUID=$new" "$boot/extlinux/extlinux.conf"
! grep -qE 'recovery-|@opiarch-restore-' "$boot/extlinux/extlinux.conf"
grep -q "UUID=$new /home" "$top/@/etc/fstab"
test -z "$(ls -A "$top/@snapshots")"
test "$(cat "$top/@home/user/file")" = persistent
test "$(cat "$top/@/etc/machine-id")" = test-only
echo "PASS: managed image GPT, stale digest, no-clobber, boot ABI, configured copy and recovery isolation"
