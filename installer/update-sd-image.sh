#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Only a fresh CI copy of the exact accepted image, never a physical drive.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
variant="$1"
case "$variant" in base|touch) ;; *) exit 2;; esac
mkdir -p storage-output
work=$(mktemp -d)
image="$work/image.img"
root="$work/root"
mkdir "$root"
loop=
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if mountpoint -q "$root/boot"; then umount "$root/boot" || rc=1; fi
    if mountpoint -q "$root"; then umount "$root" || rc=1; fi
    if [[ -n "$loop" ]]; then losetup -d "$loop" || rc=1; fi
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then rm -rf -- "$work"; else rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
(cd storage-input; sha256sum -c SHA256SUMS)
test "$(cat storage-input/git-commit.txt)" = a4ca1520831bce98d919356460b716573420c353
zstd -dc "storage-input/opiarch-$variant-aarch64.img.zst" | dd of="$image" bs=4M conv=sparse status=none
test -f "$image" && test ! -L "$image"
original_size=$(stat -c %s "$image")
loop=$(losetup --find --show --partscan "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
boot="${loop}p1"
part="${loop}p2"
for p in "$boot" "$part"; do
    test -b "$p"
    test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
done
mount -o subvol=@ "$part" "$root"
mount "$boot" "$root/boot"
bash scripts/clean-rootfs.sh "$root"
df -B1 "$root" "$root/boot" | tee storage-output/usage.txt
btrfs filesystem usage -b "$root" | tee storage-output/btrfs-usage.txt
install -Dm755 installer/opiarch-storage.py "$root/usr/bin/opiarch-storage"
install -Dm755 installer/opiarch-install "$root/usr/bin/opiarch-install"
install -Dm644 installer/opiarch-expand.service "$root/etc/systemd/system/opiarch-expand.service"
printf 'opiarch-sd-layout-v1\n' > "$root/usr/share/opiarch/sd-layout-v1"
systemctl --root="$root" enable opiarch-expand.service
test ! -e "$root/var/lib/opiarch/sd-expanded"
# Preserve the original sized image BEFORE testing expansion, so CI does not
# distribute synthetic fixtures or a larger test disk.
sync
umount "$root/boot"
umount "$root"
losetup -d "$loop"
loop=
sgdisk --verify "$image" > storage-output/gpt-check.txt
zstd -T2 -3 "$image" -o "storage-output/opiarch-$variant-aarch64.img.zst"
zstd -t "storage-output/opiarch-$variant-aarch64.img.zst"
# Enlarge only this disposable file. Verify actual partition and Btrfs resize.
truncate -s "$((original_size + 1024**3))" "$image"
loop=$(losetup --find --show --partscan "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
boot="${loop}p1"
part="${loop}p2"
mount -o subvol=@ "$part" "$root"
old=$(blockdev --getsize64 "$part")
python3 - "$loop" "$boot" "$part" "$root" <<'PY'
import importlib.util
import sys
spec = importlib.util.spec_from_file_location("storage", "installer/opiarch-storage.py")
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)
print(storage.grow(*sys.argv[1:]))
print(storage.grow(*sys.argv[1:]))  # idempotent retry
PY
test "$(blockdev --getsize64 "$part")" -gt "$old"
btrfs filesystem usage -b "$root" | tee storage-output/expanded-usage.txt
umount "$root"
btrfs check --readonly "$part" > storage-output/expanded-btrfs-check.txt 2>&1
losetup -d "$loop"
loop=
sgdisk --verify "$image" > storage-output/expanded-gpt-check.txt
git -c safe.directory="$repo" rev-parse HEAD > storage-output/git-commit.txt
cp installer/sd-inputs.json storage-output/sd-inputs.json
printf '%s\n' 'Unsigned engineering image; expansion tested on disposable loop clone only; real SD boot and NVMe/eMMC writes not accepted.' > storage-output/STATUS.txt
(cd storage-output; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "PASS: updated SD image, real loop expansion and Btrfs resize retry"
