#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# CI-only image-file builder. No externally supplied disk, mountpoint or output path.
set -euo pipefail
umask 022
if [[ "${GITHUB_ACTIONS:-}" != true ]]; then
    test "${OPIARCH_LOCAL_IMAGE:-}" = 1 && test "${2:-}" = engineering || exit 1
fi
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
variant="$1"
case "$variant" in base|touch) ;; *) exit 2 ;; esac
input="$repo/sd-input"
output="$repo/sd-output"
mkdir -p "$output"
if [[ "${OPIARCH_IMAGE_VISIBILITY:-public}" == private ]]; then
    test "${GITHUB_ACTIONS:-}" != true
    chmod 0700 "$output"
fi
mode="${2:-accepted}"
archive="$input/opiarch-$variant-aarch64.rootfs.tar.zst"
if [[ "$mode" != engineering ]]; then
    test -f "$archive" && test ! -L "$archive"
    (cd "$input"; sha256sum -c SHA256SUMS)
fi
case "$mode" in
    accepted)
        test "$(cat "$input/git-commit.txt")" = bd759bdc75521ba03028e9726cf98689872d203a
        ;;
    physical-fix)
        test "$(cat "$input/git-commit.txt")" = "$(git -c safe.directory="$repo" rev-parse HEAD)"
        test -s "$input/input-artifact.txt"
        test -s "$input/packages.txt"
        cp "$input/input-artifact.txt" "$output/refresh-input-artifact.txt"
        cp "$input/packages.txt" "$output/packages.txt"
        ;;
    engineering) ;;
    *) exit 2 ;;
esac
size=$(python3 -c 'import json,sys; print(json.load(open("installer/rootfs-inputs.json"))["variants"][sys.argv[1]]["image_gib"])' "$variant")
work=$(mktemp -d)
image="$work/opiarch-$variant-aarch64.img"
top="$work/top"
root="$work/root"
fat="$work/fat"
mkdir "$top" "$root" "$fat"
loop=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    for p in "$root/.snapshots" "$root/var/cache" "$root/var/log" "$root/home" "$root/boot" "$root" "$fat" "$top"; do
        if mountpoint -q "$p"; then umount "$p" || rc=1; fi
    done
    if [[ -n "$loop" ]]; then losetup -d "$loop" || rc=1; fi
    # Never recursively delete a directory that still contains a mount.
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf -- "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
# Create a new sparse regular file, not a pre-existing block device.
( set -o noclobber; : > "$image" )
test -f "$image" && test ! -L "$image"
truncate -s "$((size * 1024**3))" "$image"
sgdisk --clear --set-alignment=2048 \
    --new=1:32768:2129919 --typecode=1:0700 --change-name=1:OPIARCH_BOOT \
    --new=2:2129920:0 --typecode=2:8300 --change-name=2:OPIARCH_ROOT "$image"
sgdisk --verify "$image"
loop=$(losetup --find --show --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
bootpart="${loop}p1"
rootpart="${loop}p2"
udevadm settle
for p in "$bootpart" "$rootpart"; do
    for _ in {1..20}; do [[ -b "$p" ]] && break; sleep 1; done
    test -b "$p"
    test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
done
test "$(lsblk -dn -o START "$bootpart")" = 32768
test "$(lsblk -dn -o START "$rootpart")" = 2129920
mkfs.vfat -F 32 -n OPIARCHBOOT "$bootpart"
mkfs.btrfs -f -L OPIARCHROOT "$rootpart"
mount -o subvolid=5,compress=zstd:3 "$rootpart" "$top"
for vol in @ @home @log @cache @snapshots; do btrfs subvolume create "$top/$vol"; done
mount -o subvol=@,compress=zstd:3 "$rootpart" "$root"
mkdir -p "$root/home" "$root/var/log" "$root/var/cache" "$root/.snapshots"
mount -o subvol=@home,compress=zstd:3 "$rootpart" "$root/home"
mount -o subvol=@log,compress=zstd:3 "$rootpart" "$root/var/log"
mount -o subvol=@cache,compress=zstd:3 "$rootpart" "$root/var/cache"
mount -o subvol=@snapshots,compress=zstd:3 "$rootpart" "$root/.snapshots"
# Restore metadata present in the accepted input.
if [[ "$mode" == engineering ]]; then
    bash installer/stage-engineering-root.sh "$variant" "$work" "$output"
else
    zstd -dc "$archive" | tar --extract --file=- --directory="$root" \
        --numeric-owner --same-owner --same-permissions --acls --xattrs --xattrs-include='*'
fi
bash scripts/clean-rootfs.sh "$root"
if [[ "$mode" != accepted ]]; then
    test -s "$root/usr/lib/firmware/regulatory.db" || test -s "$root/usr/lib/firmware/regulatory.db.zst" || test -s "$root/usr/lib/firmware/regulatory.db.xz"
    cmp config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
    cmp desktop/firstboot-entry.py "$root/usr/bin/opiarch-firstboot"
    cmp desktop/opiarch-desktop.py "$root/usr/bin/opiarch-desktop"
    if [[ "$variant" == touch ]]; then
        test -x "$root/usr/bin/kgx"
    fi
fi
test -d "$root/boot" && test ! -L "$root/boot"
test -d "$root/usr/share/opiarch/uboot"
uboot="$root/usr/share/opiarch/uboot"
(cd "$uboot"; sha256sum -c SHA256SUMS)
python3 "$repo/bootloader/opiarch-boot.py" check "$uboot" --medium sd-emmc
uboot_bytes=$(stat -c %s "$uboot/u-boot-rockchip.bin")
python3 "$repo/installer/image-layout.py" layout "$size" "$uboot_bytes" > "$output/layout.json"
cp "$uboot/u-boot-rockchip.bin" "$work/sd-uboot"
# U-Boot upstream Rockchip SD combined image begins at LBA64, not at SPI offset 0.
# Write only to the freshly created regular image; partition starts at 16 MiB.
dd if="$work/sd-uboot" of="$image" bs=512 seek=64 conv=notrunc,fsync status=none
cmp -n "$uboot_bytes" -i 32768:0 "$image" "$work/sd-uboot"
mount "$bootpart" "$fat"
# FAT cannot represent Unix ownership/symlinks. Require ordinary boot files;
# retain all stock and custom package boot paths rather than inventing copies.
if find "$root/boot" -mindepth 1 ! -type f ! -type d -print -quit | grep -q .; then
    echo "Unexpected non-regular boot entry" >&2; exit 1
fi
rsync -rt "$root/boot/" "$fat/"
# Compare content before removing the redundant Btrfs copy.
(cd "$root/boot"; find . -type f -print0 | sort -z | xargs -0 -r sha256sum) > "$work/boot.sha256"
(cd "$fat"; sha256sum -c "$work/boot.sha256") > "$output/boot-copy-check.txt"
find "$root/boot" -mindepth 1 -delete
umount "$fat"
mount "$bootpart" "$root/boot"
root_uuid=$(blkid -s UUID -o value "$rootpart")
boot_uuid=$(blkid -s UUID -o value "$bootpart")
boot_options=()
if [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then boot_options+=(--no-stock); fi
if [[ -s "$root/boot/initramfs-opiarch-splash.img" ]]; then boot_options+=(--splash); fi
python3 "$repo/installer/image-layout.py" configs "$root_uuid" "$boot_uuid" "$work/config" "${boot_options[@]}"
install -m644 "$work/config/fstab" "$root/etc/fstab"
mkdir -p "$root/boot/extlinux"
cp "$work/config/extlinux.conf" "$root/boot/extlinux/extlinux.conf"
for f in Image-opiarch-pciefix initramfs-opiarch-pciefix.img \
    dtbs/rockchip/rk3566-orangepi-3b-v2.1-pciefix.dtb; do
    test -s "$root/boot/$f"
done
test -d "$root/usr/lib/modules/7.3.8-opiarch-pciefix"
for stock_path in boot/Image boot/initramfs-linux.img boot/dtbs/rockchip/rk3566-orangepi-3b-v2.1.dtb \
    usr/lib/modules/7.3.8-1-aarch64-ARCH; do
    if [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then
        test ! -e "$root/$stock_path"
    else
        test -e "$root/$stock_path"
    fi
done
# Check essential metadata and absence of preconfigured accounts/identities.
test "$(stat -c %u:%g:%a "$root/usr/bin/sudo")" = 0:0:4755
test "$(stat -c %u:%g "$root/etc/shadow")" = 0:0
awk -F: '$1=="root" {found=1; if ($2!="!") exit 1} END {if(!found) exit 1}' "$root/etc/shadow"
awk -F: '$3>=1000 && $3<65534 {bad=1} END {exit bad}' "$root/etc/passwd"
test ! -s "$root/etc/machine-id"
test -z "$(find "$root/etc/ssh" -name 'ssh_host_*_key' -print)"
for path in var/lib/opiarch/admin-ready var/lib/opiarch/setup-complete \
    var/lib/opiarch/bootstrap-attempted etc/pacman.d/gnupg \
    boot/opiarch-bootstrap.hash boot/opiarch-bootstrap.pub boot/opiarch-bootstrap.allow-shared \
    var/lib/opiarch/bootstrap-authorized-key; do
    test ! -e "$root/$path" && test ! -L "$root/$path"
done
test "$(cat "$root/usr/share/opiarch/default-desktop")" = "$( [[ "$variant" == base ]] && echo cli || echo phosh )"
test -x "$root/usr/bin/opiarch-firstboot"
test -x "$root/usr/bin/opiarch-inventory"
test -x "$root/usr/bin/opiarch-desktop"
test -x "$root/usr/bin/opiarch-boot"
test -L "$root/etc/systemd/system/multi-user.target.wants/sshd.service"
test -L "$root/etc/systemd/system/multi-user.target.wants/NetworkManager.service"
test ! -e "$root/etc/systemd/system/display-manager.service"
# Include the already loop-tested storage utilities in every new candidate.
install -Dm755 installer/opiarch-storage.py "$root/usr/bin/opiarch-storage"
install -Dm755 installer/opiarch-install "$root/usr/bin/opiarch-install"
install -Dm644 installer/opiarch-expand.service "$root/etc/systemd/system/opiarch-expand.service"
printf 'opiarch-sd-layout-v1\n' > "$root/usr/share/opiarch/sd-layout-v1"
systemctl --root="$root" enable opiarch-expand.service
test ! -e "$root/var/lib/opiarch/sd-expanded"
if [[ "$mode" == engineering ]]; then
    root_commit=$(git -c safe.directory="$repo" rev-parse HEAD)
    kernel_policy=engineering
    if [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then kernel_policy=official-alpha; fi
    /usr/bin/python3 security/audit-image.py "$root" "$variant" "$output/inventory-audit.json" --kernel-policy "$kernel_policy"
    if [[ -s desktop-package-resolution/advisories.json ]]; then
        python3 security/audit-advisories.py "$output/inventory-audit.json" \
            desktop-package-resolution/advisories.json "$output/advisory-screen.json"
    fi
    python3 installer/alpha-evidence.py "$variant" "$root_commit" "$output" "$kernel_policy"
fi
sync
df -B1 "$root" "$root/boot" | tee "$output/usage.txt"
btrfs filesystem usage -b "$root" | tee "$output/btrfs-usage.txt"
python3 installer/check-image-space.py "$root" "$root/boot" | tee "$output/free-space.json"
# Capture inventory, not private file contents. Actual package capability/ACL
# reconciliation and booted checks remain release gates.
getcap -r "$root/usr" > "$output/capabilities.txt" 2>/dev/null || true
btrfs subvolume list "$top" > "$output/subvolumes.txt"
lsblk -o NAME,START,SIZE,FSTYPE,UUID,PARTUUID "$loop" > "$output/partitions.txt"
cp "$work/config/fstab" "$output/fstab.txt"
cp "$work/config/extlinux.conf" "$output/extlinux.conf.txt"
sync
for p in "$root/.snapshots" "$root/var/cache" "$root/var/log" "$root/home" "$root/boot" "$root" "$top"; do umount "$p"; done
fsck.vfat -n "$bootpart" > "$output/fat-check.txt"
btrfs check --readonly "$rootpart" > "$output/btrfs-check.txt" 2>&1
losetup -d "$loop"
loop=
sgdisk --verify "$image" > "$output/gpt-check.txt"
cmp -n "$uboot_bytes" -i 32768:0 "$image" "$work/sd-uboot"
zstd -T2 -3 "$image" -o "$output/opiarch-$variant-aarch64.img.zst"
zstd -t "$output/opiarch-$variant-aarch64.img.zst"
# Test the exact candidate after export, on a disposable enlarged clone only.
# Keep the emitted compressed file unchanged.
truncate -s "$((size * 1024**3 + 1024**3))" "$image"
loop=$(losetup --find --show --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
bootpart="${loop}p1"
rootpart="${loop}p2"
for p in "$bootpart" "$rootpart"; do
    test -b "$p"
    test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
done
mount -o subvol=@ "$rootpart" "$root"
old=$(blockdev --getsize64 "$rootpart")
python3 - "$loop" "$bootpart" "$rootpart" "$root" <<'PY' | tee "$output/expansion-test.txt"
import importlib.util
import sys
spec = importlib.util.spec_from_file_location("storage", "installer/opiarch-storage.py")
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)
print(storage.grow(*sys.argv[1:]))
print(storage.grow(*sys.argv[1:]))
PY
test "$(blockdev --getsize64 "$rootpart")" -eq "$((old + 1024**3))"
btrfs filesystem usage -b "$root" | tee "$output/expanded-usage.txt"
umount "$root"
btrfs check --readonly "$rootpart" > "$output/expanded-btrfs-check.txt" 2>&1
fsck.vfat -n "$bootpart" > "$output/expanded-fat-check.txt"
losetup -d "$loop"
loop=
sgdisk --verify "$image" > "$output/expanded-gpt-check.txt"
cmp -n "$uboot_bytes" -i 32768:0 "$image" "$work/sd-uboot"
echo "PASS: compact image capacity, preserved bootloader and repeatable expansion"
git -c safe.directory="$repo" rev-parse HEAD > "$output/git-commit.txt"
if [[ "$mode" == engineering ]]; then
    printf 'Firmware input: %s\n' "${OPIARCH_IMAGE_VISIBILITY:-public}" > "$output/STATUS.txt"
    if [[ "${OPIARCH_IMAGE_VISIBILITY:-public}" == private ]]; then
        printf '%s\n' 'Private owner-use image. AP6256 redistribution and physical acceptance are pending.' >> "$output/STATUS.txt"
    elif [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then
        printf '%s\n' 'Alpha release candidate (see git-commit.txt for exact source). Owner signing and public release are pending. CI checked the file, installed inventory and loop expansion. Public SPI writes are disabled.' >> "$output/STATUS.txt"
    else
        printf '%s\n' 'Unsigned PR #11 engineering image. CI file checks and loop expansion only. Physical acceptance of this image and migration remain pending. Reference-board FW-01–FW-06 recorded separately; both public SPI write gates closed.' >> "$output/STATUS.txt"
    fi
else
    cp "$repo/installer/rootfs-inputs.json" "$output/rootfs-inputs.json"
    printf '%s\n' 'Unsigned engineering image candidate. Loop expansion and minimum available capacity checked; physical boot, metadata audit, migration writes and release signing pending. Do not write to reference media.' > "$output/STATUS.txt"
fi
(cd "$output"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "PASS: SD image GPT, embedded SD U-Boot readback, FAT32, Btrfs subvolumes, boot files, identity checks and filesystem checks"
