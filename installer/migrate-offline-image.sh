#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Offline engineering migration into a NEW regular image only. No physical target.
# Execute trusted OpiArch source userspace only, on a dedicated recovery host.
set -euo pipefail
umask 077
test "$(id -u)" = 0
if [[ ( $# != 5 && $# != 9 ) || "$5" != --confirm-new-image ]]; then
    echo "Usage: migrate-offline-image.sh nvme|emmc SOURCE.img NEW_DEST.img SIZE_GiB --confirm-new-image [--reuse-initramfs clean|configured BOOT_MiB SHA256]" >&2
    exit 2
fi
reuse=false
mode=configured
boot_mib=1024
expected=
if [[ $# == 9 ]]; then
    test "$6" = --reuse-initramfs
    reuse=true
    mode=$7
    [[ "$mode" == clean || "$mode" == configured ]]
    [[ "$8" =~ ^[0-9]{3,4}$ ]]
    boot_mib=$((10#$8))
    ((boot_mib >= 512 && boot_mib <= 4096))
    expected=$9
    [[ "$expected" =~ ^[a-f0-9]{64}$ ]]
else
    test "$(uname -m)" = aarch64
fi
progress() { printf 'OPIARCH_PROGRESS %s\n' "$1" >&2; }
medium="$1"
case "$medium" in nvme|emmc) ;; *) exit 2 ;; esac
test -f "$2" && test ! -L "$2"
src=$(realpath -e -- "$2")
out=$(realpath -m -- "$3")
test "$src" != "$out"
test ! -e "$3" && test ! -L "$3"
test ! -e "$out" && test ! -L "$out"
[[ "$4" =~ ^[1-9][0-9]{0,2}$ ]]
size="$4"
case "$out" in /dev/*|/sys/*|/proc/*) exit 2;; esac
test -d "$(dirname -- "$out")"
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
# Advisory lock plus no existing loop attachments. Operator must keep source offline.
exec 9<"$src"
flock -n -x 9
test -z "$(losetup -j "$src")"
source_size=$(stat -c %s "$src")
python3 installer/migration-target.py "$medium" "$source_size" "$((size*1024**3))"
work=$(mktemp -d)
dst=$(mktemp --tmpdir="$(dirname -- "$out")" .opiarch-migration.XXXXXXXX)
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
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then
        rm -rf -- "$work"
        rm -f -- "$dst"
    else
        rc=1
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
progress validation
sha256sum "$src" > "$work/source.sha256"
if [[ -n "$expected" ]]; then
    test "$(cut -d' ' -f1 "$work/source.sha256")" = "$expected"
fi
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
sl=$(owned_loop "$src" --read-only)
test "$(blockdev --getro "$sl")" = 1
btrfs check --readonly "${sl}p2"
mount -t btrfs -o ro,nodev,nosuid,noexec,subvolid=5,rescue=nologreplay "${sl}p2" "$st"
mount -t vfat -o ro,nodev,nosuid,noexec "${sl}p1" "$sb"
test -f "$st/@/usr/share/opiarch/sd-layout-v1"
if [[ "$mode" == configured ]]; then
    test -f "$st/@/var/lib/opiarch/setup-complete"
else
    test ! -e "$st/@/var/lib/opiarch/setup-complete"
    test ! -e "$sb/opiarch-bootstrap.hash"
    test ! -e "$sb/opiarch-bootstrap.allow-shared"
fi
boot_used=$(du --apparent-size --bytes --summarize "$sb" | cut -f1)
((boot_used + 64*1024**2 < boot_mib*1024**2))
((size*1024 > boot_mib + 16 + 1024))
progress partitioning
root_start=$((32768 + boot_mib*2048))
boot_end=$((root_start - 1))
truncate -s "$((size*1024**3))" "$dst"
python3 installer/migration-target.py "$medium" "$(stat -c %s "$src")" "$(stat -c %s "$dst")"
sgdisk --clear --set-alignment=2048 \
    --new=1:32768:"$boot_end" --typecode=1:0700 --change-name=1:OPIARCH_BOOT \
    --new=2:"$root_start":0 --typecode=2:8300 --change-name=2:OPIARCH_ROOT "$dst"
sgdisk --verify "$dst"
uboot="$st/@/usr/share/opiarch/uboot/u-boot-rockchip.bin"
test -f "$uboot"
uboot_bytes=$(stat -c %s "$uboot")
python3 installer/image-layout.py layout 5 "$uboot_bytes"
if [[ "$medium" == emmc ]]; then
    if [[ -f bootloader/opiarch-boot.py ]]; then
        python3 -I bootloader/opiarch-boot.py check "$st/@/usr/share/opiarch/uboot" --medium sd-emmc
    else
        /usr/bin/opiarch-boot check "$st/@/usr/share/opiarch/uboot" --medium sd-emmc
    fi
    dd if="$uboot" of="$dst" bs=512 seek=64 conv=notrunc,fsync status=none
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" "$uboot"
else
    # NVMe uses compatible external SPI firmware, never write SPI or a loader to NVMe.
    cmp -n "$uboot_bytes" -i 32768:0 "$dst" /dev/zero
fi
dl=$(owned_loop "$dst")
test "$dl" != "$sl"
progress filesystems
mkfs.vfat -F32 -n OPIARCHBOOT "${dl}p1"
mkfs.btrfs -f -L OPIARCHROOT "${dl}p2"
mount -o subvolid=5,compress=zstd:3 "${dl}p2" "$dt"
mount "${dl}p1" "$db"
for vol in @ @home @log @cache @snapshots; do btrfs subvolume create "$dt/$vol"; done
ru=$(blkid -s UUID -o value "${sl}p2")
bu=$(blkid -s UUID -o value "${sl}p1")
progress copying
python3 -I - "$st" "$dt" "$sb" "$db" "$medium" "$ru" "$bu" "$mode" "$reuse" <<'PY'
import importlib.machinery
import importlib.util
import sys
def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    obj = importlib.util.module_from_spec(spec)
    loader.exec_module(obj)
    return obj
src, dst, sb, db, medium, ru, bu, mode, reuse = sys.argv[1:]
copy = load("copy_system", "installer/copy-system.py")
target = load("target", "installer/migration-target.py")
copy.copy_system(src, dst, sb, db, configured=(mode == "configured"))
print("OPIARCH_PROGRESS boot_configuration", file=sys.stderr, flush=True)
print(target.finalize(dst, db, medium, ru, bu, configured=(mode == "configured"),
                      verify_initramfs=(reuse == "true")))
PY
# Rebuild from installed ARM64 userspace in a private namespace; no host devices.
if [[ "$reuse" == false ]]; then
    unshare --mount --pid --fork --net --propagation private \
        bash installer/rebuild-migrated-initramfs.sh "$dt/@" "$db"
fi
progress verification
new_ru=$(blkid -s UUID -o value "${dl}p2")
new_bu=$(blkid -s UUID -o value "${dl}p1")
test "$ru" != "$new_ru"
test "$bu" != "$new_bu"
for n in 1 2; do
    test "$(blkid -s PARTUUID -o value "${sl}p$n")" != "$(blkid -s PARTUUID -o value "${dl}p$n")"
done
test "$(grep -c "UUID=$new_ru " "$dt/@/etc/fstab")" = 5
grep -q "UUID=$new_bu /boot" "$dt/@/etc/fstab"
entries=$(grep -c '^LABEL ' "$db/extlinux/extlinux.conf")
test "$(grep -c "root=UUID=$new_ru " "$db/extlinux/extlinux.conf")" = "$entries"
! grep -F "$ru" "$db/extlinux/extlinux.conf" "$dt/@/etc/fstab"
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
sync -f "$dst"
# Atomic publication without replacing a pre-existing path, mode 0600.
ln -T -- "$dst" "$out"
echo "PASS: offline $medium image transaction, verified initramfs, distinct IDs, source unchanged"
echo "Private configured image created at $out; not a public release or a proven physical boot."
