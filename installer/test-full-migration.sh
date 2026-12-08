#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# CI-only full-system migration from a verified compact image. No device input.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
medium="$1"
case "$medium" in nvme|emmc) ;; *) exit 2 ;; esac
(cd full-input; sha256sum -c SHA256SUMS)
test "$(cat full-input/git-commit.txt)" = a18d0cbac7a2d441cb135e2efddad6a0348d7aed
work=$(mktemp -d)
src="$work/source.img"
dst="$work/destination.img"
st="$work/src-top"; sb="$work/src-boot"; dt="$work/dst-top"; db="$work/dst-boot"
mkdir "$st" "$sb" "$dt" "$db"
sl=; dl=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    for p in "$db" "$dt" "$sb" "$st"; do
        if mountpoint -q "$p"; then umount "$p" || rc=1; fi
    done
    for l in "$dl" "$sl"; do
        if [[ -n "$l" ]]; then losetup -d "$l" || rc=1; fi
    done
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf -- "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
owned_loop() {
    local file="$1" loop
    shift
    test -f "$file" && test ! -L "$file"
    loop=$(losetup --find --show --partscan --sector-size 512 "$@" "$file")
    [[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
    test "$(losetup -n -O BACK-FILE "$loop")" = "$file"
    udevadm settle
    for p in "${loop}p1" "${loop}p2"; do
        for _ in {1..20}; do [[ -b "$p" ]] && break; sleep 1; done
        test -b "$p"
        test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
    done
    printf '%s\n' "$loop"
}
zstd -dc full-input/opiarch-base-aarch64.img.zst | dd of="$src" bs=4M conv=sparse status=none
test "$(stat -c %s "$src")" -eq "$((5*1024**3))"
sl=$(owned_loop "$src")
mount -o subvolid=5,compress=zstd:3 "${sl}p2" "$st"
# This modifies only the disposable source clone. No real account or key data.
test ! -e "$st/@/var/lib/opiarch/setup-complete"
test ! -e "$st/@home/ci-migration"
mkdir -p "$st/@home/ci-migration" "$st/@/var/lib/opiarch" "$st/@/run"
printf '{"test_only":true,"profile":"cli"}\n' > "$st/@/var/lib/opiarch/setup-complete"
printf '0123456789abcdef0123456789abcdef\n' > "$st/@/etc/machine-id"
printf 'test-only\n' > "$st/@home/ci-migration/settings"
chown 1000:1000 "$st/@home/ci-migration/settings"
setfacl -m u:1001:r "$st/@home/ci-migration/settings"
setfattr -n user.opiarch -v migration "$st/@home/ci-migration/settings"
ln "$st/@home/ci-migration/settings" "$st/@home/ci-migration/hardlink"
ln -s settings "$st/@home/ci-migration/symlink"
printf 'not migrated\n' > "$st/@/run/ci-volatile"
sync
umount "$st"
btrfs check --readonly "${sl}p2"
losetup -d "$sl"
sl=
sha256sum "$src" > "$work/source.sha256"
sl=$(owned_loop "$src" --read-only)
test "$(blockdev --getro "$sl")" = 1
mount -t btrfs -o ro,subvolid=5,rescue=nologreplay "${sl}p2" "$st"
mount -t vfat -o ro "${sl}p1" "$sb"
# A freshly created target regular file, never an existing physical device.
( set -o noclobber; : > "$dst" )
truncate -s 6G "$dst"
python3 installer/migration-target.py "$medium" "$(stat -c %s "$src")" "$(stat -c %s "$dst")"
sgdisk --clear --set-alignment=2048 \
    --new=1:32768:2129919 --typecode=1:0700 --change-name=1:OPIARCH_BOOT \
    --new=2:2129920:0 --typecode=2:8300 --change-name=2:OPIARCH_ROOT "$dst"
sgdisk --verify "$dst"
uboot="$st/@/usr/share/opiarch/uboot/u-boot-rockchip.bin"
test -f "$uboot"
uboot_bytes=$(stat -c %s "$uboot")
python3 installer/image-layout.py layout 5 "$uboot_bytes"
if [[ "$medium" == emmc ]]; then
    python3 bootloader/opiarch-boot.py check "$st/@/usr/share/opiarch/uboot" --medium sd-emmc
    dd if="$uboot" of="$dst" bs=512 seek=64 conv=notrunc,fsync status=none
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" "$uboot"
else
    # NVMe uses compatible external SPI firmware, never write SPI or a loader to NVMe.
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" /dev/zero
fi
dl=$(owned_loop "$dst")
test "$dl" != "$sl"
mkfs.vfat -F32 -n OPIARCHBOOT "${dl}p1"
mkfs.btrfs -f -L OPIARCHROOT "${dl}p2"
mount -o subvolid=5,compress=zstd:3 "${dl}p2" "$dt"
mount "${dl}p1" "$db"
for vol in @ @home @log @cache @snapshots; do btrfs subvolume create "$dt/$vol"; done
ru=$(blkid -s UUID -o value "${sl}p2")
bu=$(blkid -s UUID -o value "${sl}p1")
python3 - "$st" "$dt" "$sb" "$db" "$medium" "$ru" "$bu" <<'PY'
import importlib.machinery
import importlib.util
import sys
def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    obj = importlib.util.module_from_spec(spec)
    loader.exec_module(obj)
    return obj
src, dst, sb, db, medium, ru, bu = sys.argv[1:]
copy = load("copy_system", "installer/copy-system.py")
target = load("target", "installer/migration-target.py")
copy.copy_system(src, dst, sb, db)
print(target.finalize(dst, db, medium, ru, bu))
PY
new_ru=$(blkid -s UUID -o value "${dl}p2")
new_bu=$(blkid -s UUID -o value "${dl}p1")
test "$ru" != "$new_ru"
test "$bu" != "$new_bu"
for n in 1 2; do
    test "$(blkid -s PARTUUID -o value "${sl}p$n")" != "$(blkid -s PARTUUID -o value "${dl}p$n")"
done
test "$(grep -c "UUID=$new_ru " "$dt/@/etc/fstab")" = 5
grep -q "UUID=$new_bu /boot" "$dt/@/etc/fstab"
test "$(grep -c "root=UUID=$new_ru " "$db/extlinux/extlinux.conf")" = 2
! grep -F "$ru" "$db/extlinux/extlinux.conf" "$dt/@/etc/fstab"
for f in Image Image-opiarch-pciefix initramfs-linux.img initramfs-opiarch-pciefix.img; do cmp "$sb/$f" "$db/$f"; done
cmp "$st/@/etc/machine-id" "$dt/@/etc/machine-id"
cmp "$st/@/etc/passwd" "$dt/@/etc/passwd"
cmp "$st/@/var/lib/opiarch/setup-complete" "$dt/@/var/lib/opiarch/setup-complete"
test "$(stat -c %u:%g "$dt/@home/ci-migration/settings")" = 1000:1000
test "$(stat -c %i "$dt/@home/ci-migration/settings")" = "$(stat -c %i "$dt/@home/ci-migration/hardlink")"
test "$(readlink "$dt/@home/ci-migration/symlink")" = settings
test "$(getfattr --only-values -n user.opiarch "$dt/@home/ci-migration/settings")" = migration
getfacl -cn "$dt/@home/ci-migration/settings" | grep -q '^user:1001:r--'
test ! -e "$dt/@/run/ci-volatile"
test ! -e "$dt/@/usr/share/opiarch/sd-layout-v1"
test ! -L "$dt/@/etc/systemd/system/multi-user.target.wants/opiarch-expand.service"
test "$(stat -c %u:%g:%a "$dt/@/usr/bin/sudo")" = 0:0:4755
test -L "$dt/@/etc/systemd/system/multi-user.target.wants/sshd.service"
test -L "$dt/@/etc/systemd/system/multi-user.target.wants/NetworkManager.service"
# Compare package database and package metadata before unmount.
diff -qr "$st/@/var/lib/pacman/local" "$dt/@/var/lib/pacman/local"
sync
umount "$db"
umount "$dt"
fsck.vfat -n "${dl}p1"
btrfs check --readonly "${dl}p2"
losetup -d "$dl"
dl=
sgdisk --verify "$dst"
if [[ "$medium" == emmc ]]; then
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" "$uboot"
else
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" /dev/zero
fi
umount "$sb"
umount "$st"
losetup -d "$sl"
sl=
sha256sum -c "$work/source.sha256"
echo "PASS: full Base migration to $medium loop image; source unchanged, distinct UUIDs, package state, metadata, boot configuration and filesystem checks"
echo "Physical boot, fresh initramfs generation and real device writes not tested."
