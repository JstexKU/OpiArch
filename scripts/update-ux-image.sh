#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# FIX-03: overlay the TUI on accepted FIX-02 SD images. No package
# transactions or kernel builds. Boot and loader gap stay byte-identical.
set -euo pipefail
umask 022
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
variant="$1"
case "$variant" in base|touch) ;; *) exit 2;; esac
input="$repo/ux-input"
output="$repo/ux-output"
mkdir -p "$output"
(cd "$input"; sha256sum -c SHA256SUMS)
read -r expected size < <(python3 -c 'import json,sys; d=json.load(open("installer/ux-inputs.json")); print(d["commit"], d["variants"][sys.argv[1]]["image_gib"])' "$variant")
test "$(cat "$input/git-commit.txt")" = "$expected"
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
( set -o noclobber; : > "$image" )
test -f "$image" && test ! -L "$image"
zstd -dc "$input/opiarch-$variant-aarch64.img.zst" | dd of="$image" bs=4M conv=sparse status=none
test "$(stat -c %s "$image")" -eq "$((size*1024**3))"
sgdisk --verify "$image" > "$output/gpt-before.txt"
dd if="$image" bs=512 count=32768 status=none | sha256sum > "$output/loader-gap-before.sha256"
cmp "$input/loader-gap-after.sha256" "$output/loader-gap-before.sha256"
loop=$(losetup --find --show --partscan --sector-size 512 "$image")
[[ "$loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$loop")" = "$image"
udevadm settle
boot="${loop}p1"
part="${loop}p2"
for p in "$boot" "$part"; do
    test -b "$p"
    test "$(lsblk -dn -o PKNAME "$p")" = "${loop##*/}"
done
test "$(lsblk -dn -o START "$boot")" = 32768
test "$(lsblk -dn -o START "$part")" = 2129920
sha256sum "$boot" | cut -d' ' -f1 > "$output/boot-before.sha256"
cmp "$input/boot-after.sha256" "$output/boot-before.sha256"
mount -o subvol=@,compress=zstd:3 "$part" "$root"
mount -o ro "$boot" "$root/boot"
for p in admin-ready setup-complete bootstrap-attempted desktop.json sd-expanded; do
    test ! -e "$root/var/lib/opiarch/$p"
done
test ! -s "$root/etc/machine-id"
test ! -e "$root/.dockerenv"
test ! -e "$root/etc/systemd/system/display-manager.service"
test "$(stat -c %u:%g:%a "$root/usr/bin/sudo")" = 0:0:4755
# Do not reapply FIX-02 or run package transactions. Only replace wizard files.
chroot "$root" /usr/bin/pacman -Q > "$work/packages-before.txt"
cmp "$input/packages.txt" "$work/packages-before.txt"
install -Dm755 config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
install -Dm755 desktop/firstboot-entry.py "$root/usr/bin/opiarch-firstboot"
install -Dm644 desktop/setup-tui.py "$root/usr/lib/opiarch/setup-tui.py"
cmp config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
cmp desktop/firstboot-entry.py "$root/usr/bin/opiarch-firstboot"
cmp desktop/setup-tui.py "$root/usr/lib/opiarch/setup-tui.py"
test "$(stat -c %u:%g:%a "$root/usr/lib/opiarch/setup-tui.py")" = 0:0:644
chroot "$root" /usr/bin/pacman -Q dialog
chroot "$root" /usr/bin/dialog --version
chroot "$root" /usr/bin/python -B -c 'import ast; from pathlib import Path; [ast.parse(Path(p).read_text()) for p in ("/usr/lib/opiarch/setup-tui.py", "/usr/lib/opiarch/firstboot-core.py", "/usr/bin/opiarch-firstboot")]'
for unit in NetworkManager.service systemd-resolved.service bluetooth.service; do
    test "$(systemctl --root="$root" is-enabled "$unit")" = enabled
done
for unit in systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service; do
    test "$(systemctl --root="$root" is-enabled "$unit" || true)" = masked
done
python3 firmware/check-pacman-paths.py --root "$root" --fresh
cmp firmware/confirmed.sha256 "$root/usr/lib/opiarch/firmware/confirmed.sha256"
if [[ "$variant" == touch ]]; then
    chroot "$root" /usr/bin/pacman -Q gnome-control-center phosh-mobile-settings
fi
chroot "$root" /usr/bin/pacman -Q > "$output/packages.txt"
cmp "$work/packages-before.txt" "$output/packages.txt"
test ! -e "$root/etc/pacman.d/gnupg"
test ! -s "$root/etc/machine-id"
for p in apply-desktop install-desktop; do
    test "$(stat -c %u:%g:%a "$root/usr/lib/opiarch/$p")" = 0:0:755
    cmp "desktop/$p" "$root/usr/lib/opiarch/$p"
done
cmp desktop/opiarch-control-center.py "$root/usr/bin/opiarch-control-center"
cmp desktop/opiarch-desktop.py "$root/usr/bin/opiarch-desktop"
cmp desktop/org.opiarch.desktop.policy "$root/usr/share/polkit-1/actions/org.opiarch.desktop.policy"
cmp desktop/org.opiarch.ControlCenter.svg "$root/usr/share/icons/hicolor/scalable/apps/org.opiarch.ControlCenter.svg"
test -L "$root/etc/systemd/system/multi-user.target.wants/sshd.service"
if [[ "$variant" == touch ]]; then
    test -x "$root/usr/bin/kgx"
    # Actual target's GI modules, no display or package installation.
    chroot "$root" /usr/bin/python -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk, Adw; assert hasattr(Adw, "SwitchRow"); print("PASS: target GTK/Adw imports")'
fi
python3 installer/check-image-space.py "$root" "$root/boot" > "$output/free-space.json"
btrfs subvolume list "$root" > "$output/subvolumes.txt"
sync
umount "$root/boot"
umount "$root"
sha256sum "$boot" | cut -d' ' -f1 > "$output/boot-after.sha256"
cmp "$output/boot-before.sha256" "$output/boot-after.sha256"
fsck.vfat -n "$boot" > "$output/fat-check.txt"
btrfs check --readonly "$part" > "$output/btrfs-check.txt" 2>&1
losetup -d "$loop"
loop=
dd if="$image" bs=512 count=32768 status=none | sha256sum > "$output/loader-gap-after.sha256"
cmp "$output/loader-gap-before.sha256" "$output/loader-gap-after.sha256"
sgdisk --verify "$image" > "$output/gpt-check.txt"
test "$(stat -c %s "$image")" -eq "$((size*1024**3))"
zstd -T2 -3 "$image" -o "$output/opiarch-$variant-aarch64.img.zst"
zstd -t "$output/opiarch-$variant-aarch64.img.zst"
git -c safe.directory="$repo" rev-parse HEAD > "$output/git-commit.txt"
cp installer/ux-inputs.json "$output/"
cp firmware/confirmed.sha256 "$output/firmware-confirmed.sha256"
printf '%s\n' 'Unsigned combined FIX-02/FIX-03 engineering candidate. Boot, loader gap and package inventory unchanged from accepted FIX-02. Local firmware importer included, payload not bundled. Physical retest and migration pending.' > "$output/STATUS.txt"
(cd "$output"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "PASS: combined FIX-02/FIX-03 image, package inventory, boot and loader gap unchanged, filesystem and image checks"
