#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# New SD image only. Read the accepted CI image through a read-only loop.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true || "${OPIARCH_LOCAL_IMAGE:-}" == 1 ]]
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
variant=$1
case "$variant" in base|touch) ;; *) exit 2 ;; esac
work=$(realpath -e -- "$2")
root="$work/root"
output=$(realpath -e -- "$3")
if [[ "${OPIARCH_STAGE_ONLY:-}" == true ]]; then
    test "${GITHUB_ACTIONS:-}" = true
    test "${OPIARCH_OFFICIAL_ALPHA:-}" = true
    test ! -e "$work/opiarch-$variant-aarch64.img"
else
    test -f "$work/opiarch-$variant-aarch64.img"
fi
test -d "$root"
test "$work" != / && mountpoint -q "$root"
test ! -e "$root/usr"
input="$PWD/sd-input"
packages="$PWD/engineering-packages"
source_root="$work/source-root"
source_image="$work/source.img"
mkdir "$source_root"
read -r expected size < <(python3 -c 'import json,sys; d=json.load(open("installer/engineering-refresh-inputs.json")); print(d["commit"], d["variants"][sys.argv[1]]["image_gib"])' "$variant")
test "$(cat "$input/git-commit.txt")" = "$expected"
(cd "$input"; sha256sum -c SHA256SUMS)
(cd "$packages"; sha256sum -c SHA256SUMS)
(cd desktop-package-resolution/sync; sha256sum -c SHA256SUMS)
commit=$(git -c safe.directory="$PWD" rev-parse HEAD)
test "$(cat "$packages/package-build-commit.txt")" = "$commit"
release=7.3.8-opiarch-pciefix
visibility=${OPIARCH_IMAGE_VISIBILITY:-public}
case "$visibility" in
    public) ;;
    private) test "${GITHUB_ACTIONS:-}" != true && test "${OPIARCH_LOCAL_IMAGE:-}" = 1 || exit 1 ;;
    *) exit 2 ;;
esac

zstd -dc "$input/opiarch-$variant-aarch64.img.zst" | dd of="$source_image" bs=4M conv=sparse status=none
test "$(stat -c %s "$source_image")" -eq "$((size*1024**3))"
source_loop=$(losetup --find --show --read-only --partscan --sector-size 512 "$source_image")
[[ "$source_loop" =~ ^/dev/loop[0-9]+$ ]]
test "$(losetup -n -O BACK-FILE "$source_loop")" = "$source_image"
cleanup() {
    local rc=$?
    if mountpoint -q "$source_root/boot"; then umount "$source_root/boot" || rc=1; fi
    if mountpoint -q "$source_root"; then umount "$source_root" || rc=1; fi
    if [[ -n "$source_loop" ]]; then losetup -d "$source_loop" || rc=1; fi
    exit "$rc"
}
trap cleanup EXIT
udevadm settle
boot="${source_loop}p1"
part="${source_loop}p2"
for p in "$boot" "$part"; do
    test -b "$p" && test "$(lsblk -dn -o PKNAME "$p")" = "${source_loop##*/}"
    test "$(blockdev --getro "$p")" = 1
done
mount -o ro,rescue=nologreplay,subvol=@ "$part" "$source_root"
mount -o ro "$boot" "$source_root/boot"
rsync -aHAX --exclude=/boot/ --exclude=/home/ --exclude=/var/log/ \
    --exclude=/var/cache/ --exclude=/.snapshots/ "$source_root/" "$root/"
mkdir "$root/boot"
rsync -rt "$source_root/boot/" "$root/boot/"
umount "$source_root/boot" "$source_root"
losetup -d "$source_loop"
source_loop=
rm "$source_image"

chroot "$root" /usr/bin/pacman -Q > "$output/packages-before.txt"
cmp "$input/packages.txt" "$output/packages-before.txt"
# Every boot file is reused from the accepted image. In particular no
# kernel, U-Boot or initramfs build hook may run during this refresh.
(cd "$root"; find boot -type f -print0 | sort -z | xargs -0 sha256sum) > "$output/reused-boot.sha256"
(cd "$root"; sha256sum -c "$input/engineering-boot.sha256")
python3 firmware/check-pacman-paths.py --root "$root" --fresh
bash installer/resolve-image-inputs.sh "$root" "$PWD/desktop-package-resolution/sync" "$work/signed-inputs" "$variant"

unshare --mount --propagation private --pid --fork --net bash -se -- "$root" "$packages" "$output" "$work/signed-inputs" "$variant" "$visibility" "${OPIARCH_OFFICIAL_ALPHA:-false}" <<'CHROOT'
set -euo pipefail
root=$1
packages=$2
output=$3
signed=$4
variant=$5
visibility=$6
official=$7
mount -t proc -o ro,nosuid,nodev,noexec proc "$root/proc"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$root/sys"
mount -t tmpfs -o mode=755,nosuid,noexec tmpfs "$root/dev"
for spec in 'null 1 3' 'zero 1 5' 'random 1 8' 'urandom 1 9' 'tty 5 0'; do
    read -r name major minor <<< "$spec"
    mknod -m 666 "$root/dev/$name" c "$major" "$minor"
done
ln -s /proc/self/fd "$root/dev/fd"
ln -s /proc/self/fd/0 "$root/dev/stdin"
ln -s /proc/self/fd/1 "$root/dev/stdout"
ln -s /proc/self/fd/2 "$root/dev/stderr"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$root/run"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$root/tmp"
bind_ro() {
    mkdir -- "$root/run/$2"
    mount --bind "$1" "$root/run/$2"
    mount -o remount,bind,ro "$root/run/$2"
}
bind_ro "$packages" opiarch-packages
bind_ro "$signed" opiarch-signed-inputs
mkdir "$root/run/opiarch-source"
for dir in installer scripts packaging firmware; do
    mkdir "$root/run/opiarch-source/$dir"
    mount --bind "$PWD/$dir" "$root/run/opiarch-source/$dir"
    mount -o remount,bind,ro "$root/run/opiarch-source/$dir"
done
chroot "$root" /usr/bin/bash -se < installer/install-console-inputs.sh
cp "$root/run/opiarch-console-selected.txt" "$output/console-installed.txt"
chroot "$root" /usr/bin/bash -se -- "$variant" "$visibility" <<'TARGET'
set -euo pipefail
export LC_ALL=C
variant=$1
visibility=$2
keys=/run/opiarch-build-gnupg
install -d -m700 "$keys"
pacman-key --gpgdir "$keys" --init
trap 'gpgconf --homedir "$keys" --kill all || true' EXIT
public=/run/opiarch-packages/engineering-pubkey.gpg
fingerprint=$(gpg --homedir "$keys" --batch --with-colons --show-keys "$public" | awk -F: '$1=="fpr"{print $10}')
[[ "$fingerprint" =~ ^[0-9A-F]{40}$ ]]
pacman-key --gpgdir "$keys" --add "$public"
pacman-key --gpgdir "$keys" --lsign-key "$fingerprint"
cat > /run/opiarch-build-pacman.conf <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
HookDir = /run/opiarch-build-hooks
CONF
mkdir /run/opiarch-build-hooks
for hook in /usr/share/libalpm/hooks/*mkinitcpio*.hook; do
    [[ -e "$hook" ]] || continue
    ln -s /dev/null "/run/opiarch-build-hooks/${hook##*/}"
done
/usr/bin/python -I -B /run/opiarch-source/installer/install-engineering-packages.py "$variant" "$visibility"
pacman -Qk linux-opiarch linux-aarch64 opiarch-kernel-hooks uboot-opiarch opiarch-branding opiarch-management
test "$(pacman -Qqo /usr/bin/opiarchctl)" = opiarch-management
grep -qx 'NAME="OpiArch"' /etc/os-release
/usr/bin/opiarch-fastfetch --pipe true --format json > /run/opiarch-fastfetch.json
test "$(pacman -Qqo /usr/bin/fastfetch)" = fastfetch
if [[ "$variant" == touch ]]; then
    test "$(pacman -Qqo /usr/bin/opiarch-control-center)" = opiarch-control-center
    test "$(pacman -Qqo /usr/bin/opiarch-phosh-session)" = opiarch-control-center
    test -x /usr/bin/nm-connection-editor
    test -x /usr/bin/phosh-session
    pacman -Q plymouth
else
    ! pacman -Q gtk4 libadwaita gdm lightdm sddm opiarch-control-center 2>/dev/null | grep -q .
    test ! -e /usr/bin/opiarch-control-center
fi
if [[ "$visibility" == private ]]; then
    (cd /usr/lib/firmware/brcm; sha256sum -c /run/opiarch-source/firmware/confirmed.sha256)
else
    ! pacman -Qq | grep -Ex "opiarch-firmware(-ap6256)?" >/dev/null
fi
TARGET
chroot "$root" /usr/bin/python -I -B /run/opiarch-source/installer/check-engineering-management.py "$variant" \
    > "$output/management-integration.json"
# First prove that the historical boot payload survived the regular refresh.
(cd "$root"; sha256sum -c "$output/reused-boot.sha256")
if [[ "$official" == true ]]; then
    # Private builds passed the host/local-only guard above. Finalization
    # applies the same kernel and package policy to both image variants.
    # Management installs its boot-mount guard during the preceding transaction.
    # The disposable staged root intentionally has no separate /boot filesystem.
    # Override only this hook in the private Pacman HookDir for stock removal;
    # the installed guard remains intact and active on every deployed system.
    guard="$root/usr/share/libalpm/hooks/97-opiarch-mkinitcpio-guard.hook"
    override="$root/run/opiarch-build-hooks/97-opiarch-mkinitcpio-guard.hook"
    test -f "$guard" && test ! -L "$guard"
    guard_hash=$(sha256sum "$guard")
    grep -Fx 'HookDir = /run/opiarch-build-hooks' "$root/run/opiarch-build-pacman.conf"
    ln -sfn /dev/null "$override"
    test "$(readlink "$override")" = /dev/null
    chroot "$root" /usr/bin/python -I -B /run/opiarch-source/installer/finalize-alpha-packages.py "$variant"
    rm -- "$override"
    printf '%s\n' "$guard_hash" | sha256sum -c -
    test ! -e "$override" && test ! -L "$override"
    cp "$root/run/opiarch-final-before.txt" "$output/packages-pre-final.txt"
    cp "$root/run/opiarch-final-after.txt" "$output/packages-after-final.txt"
    cp "$root/run/opiarch-stock-boot-removed.txt" "$output/stock-boot-removed.txt"
    cp "$output/reused-boot.sha256" "$output/historical-boot.sha256"
    python3 - "$output" <<'PY'
from pathlib import Path
import sys
out = Path(sys.argv[1])
removed = set((out / "stock-boot-removed.txt").read_text().splitlines())
rows = (out / "historical-boot.sha256").read_text().splitlines()
if not removed <= {line.split(maxsplit=1)[1] for line in rows}:
    raise ValueError("Unexpected removed boot payload")
(out / "reused-boot.sha256").write_text("".join(
    line + "\n" for line in rows if line.split(maxsplit=1)[1] not in removed))
PY
fi
CHROOT
(cd "$root"; sha256sum -c "$output/reused-boot.sha256")
# The builder supplies the fresh partition UUIDs after installation.
: > "$root/etc/fstab"
install -Dm644 installer/image-layout.py "$root/usr/lib/opiarch/image-layout.py"
# The historic image carries this entry point as an unowned image overlay.
if chroot "$root" /usr/bin/pacman -Qqo /usr/bin/opiarch-firstboot >/dev/null 2>&1; then
    echo "Unexpected package ownership for the first-boot image overlay" >&2
    exit 1
fi
install -Dm755 desktop/firstboot-entry.py "$root/usr/bin/opiarch-firstboot"
install -Dm755 scripts/opiarch-radio-evidence.sh "$root/usr/bin/opiarch-radio-evidence"
if [[ -x "$root/usr/bin/dconf" ]]; then
    chroot "$root" /usr/bin/dconf update
fi
if [[ -x "$root/usr/bin/glib-compile-schemas" && -f "$root/usr/share/glib-2.0/schemas/org.gnome.desktop.background.gschema.xml" ]]; then
    chroot "$root" /usr/bin/glib-compile-schemas --strict /usr/share/glib-2.0/schemas
fi
cmp config/opiarch-firstboot.py "$root/usr/lib/opiarch/firstboot-core.py"
cmp desktop/config-tui.py "$root/usr/lib/opiarch/config-tui.py"
cmp bootloader/opiarch-boot.py "$root/usr/bin/opiarch-boot"
cmp bootloader/opiarch-spi-readonly-qualification.sh "$root/usr/bin/opiarch-spi-qualify"
cmp bootloader/opiarch-spi-evidence.py "$root/usr/lib/opiarch/spi-evidence.py"
chroot "$root" /usr/bin/python -I -S -B -c '
import runpy
boot = runpy.run_path("/usr/bin/opiarch-boot")
assert not boot["SPI_PHYSICAL_WRITE_QUALIFIED"]
assert boot["APPROVED_SPI_LAYOUTS"] == boot["TRUSTED_SPI_SIGNERS"] == boot["QUALIFIED_SPI_BOARD_IDS"] == ()
assert boot["SPI_LEDGER_UUID"] is None
assert not boot["SPI_FIRST_WRITE_ENABLED"]
assert boot["SPI_FIRST_WRITE_CASES"] == boot["SPI_FIRST_WRITE_SIGNERS"] == ()
assert boot["SPI_KEYRING_SHA256"] is boot["SPI_KEYRING_REVIEWED_AT"] is boot["SPI_KEYRING_VALID_UNTIL"] is None
'
for path in usr/share/opiarch/keys var/lib/opiarch/{backups,spi-used-approvals,fix04-backups} var/lib/opiarch-spi-ledger \
    etc/NetworkManager/system-connections root/.ssh root/.gnupg; do
    test ! -L "$root/$path"
    if [[ -d "$root/$path" ]]; then
        test -z "$(find "$root/$path" -mindepth 1 -print -quit)"
    else
        test ! -e "$root/$path"
    fi
done
for unit in NetworkManager.service systemd-resolved.service bluetooth.service; do
    test "$(systemctl --root="$root" is-enabled "$unit")" = enabled
done
if [[ "$visibility" == public ]]; then python3 firmware/check-pacman-paths.py --root "$root" --fresh; fi
cmp firmware/confirmed.sha256 "$root/usr/lib/opiarch/firmware/confirmed.sha256"
if [[ "$variant" == touch ]]; then
    chroot "$root" /usr/bin/pacman -Q gnome-console gnome-control-center phosh-mobile-settings
    chroot "$root" /usr/bin/python -B -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Gtk, Adw; assert hasattr(Adw, "SwitchRow")'
fi
doc="$root/usr/share/doc/opiarch"
install -d "$doc"
install -m644 docs/{engineering-sd,engineering-sd.ru,spi-physical-qualification,spi-physical-qualification.ru,ram-recovery,ram-recovery.ru}.md "$doc/"
install -Dm644 "$input/git-commit.txt" "$root/usr/share/opiarch/engineering-build.txt"
install -Dm644 "$packages/package-build-commit.txt" "$root/usr/share/opiarch/engineering-validation.txt"
chroot "$root" /usr/bin/pacman -Q > "$output/packages.txt"
delta_inventory="$output/packages.txt"
if [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then
    cmp "$output/packages.txt" "$output/packages-after-final.txt"
    delta_inventory="$output/packages-pre-final.txt"
fi
python3 installer/check-image-package-delta.py "$output/packages-before.txt" \
    "$delta_inventory" "$output/console-installed.txt" "$variant" "$work/signed-inputs/selection.txt" "$visibility"
cp "$work/signed-inputs/SHA256SUMS" "$output/signed-inputs.sha256"
cp "$work/signed-inputs/sources.tsv" "$output/signed-sources.tsv"
cp "$packages/SHA256SUMS" "$output/engineering-packages.sha256"
cp "$input/kernel-input-provenance.json" "$output/kernel-input-provenance.json"
cp installer/engineering-refresh-inputs.json "$output/image-inputs.json"
cp "$input/engineering-boot.sha256" "$output/engineering-boot.sha256"
cp desktop-package-resolution/sync/SHA256SUMS "$output/repository-databases.sha256"
if [[ "${OPIARCH_OFFICIAL_ALPHA:-}" == true ]]; then
    tar -C "$root" -czf "$output/installed-license-notices.tar.gz" usr/share/licenses
fi
printf '%s\n' "$visibility" > "$output/firmware-mode.txt"
echo "PASS: accepted kernel, DTBs, initramfs and U-Boot preserved; signed OpiArch management packages installed"
