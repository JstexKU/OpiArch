#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# CI-only Newt integration; replay accepted stage and keep prior Touch replacements.
set -euo pipefail
export LC_ALL=C
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test "$#" = 6
variant=$1
case "$variant" in base|touch) ;; *) exit 2 ;; esac
stage=$(realpath -e "$2")
accepted=$(realpath -e "$3")
prior=$(realpath -e "$4")
packages=$(realpath -e "$5")
out=$(realpath -e "$6")
test "$(git -c safe.directory="$stage" -C "$stage" rev-parse HEAD)" = c6183f2ed1e1df7a863d3985e593b06790910754
if [[ "${OPIARCH_NEWT_NAMESPACE:-}" != yes ]]; then
    exec unshare --mount --propagation private env OPIARCH_NEWT_NAMESPACE=yes \
        bash "$0" "$variant" "$stage" "$accepted" "$prior" "$packages" "$out"
fi
work=$(mktemp -d)
root="$work/root"
mkdir "$root" "$out/replayed-stage"
cleanup() {
    local rc=$?
    trap - EXIT
    if mountpoint -q "$root"; then umount "$root" || rc=1; fi
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then
        rm -rf -- "$work"
    else
        rc=1
    fi
    exit "$rc"
}
trap cleanup EXIT
mount --bind "$root" "$root"
cd "$stage"
OPIARCH_STAGE_ONLY=true OPIARCH_OFFICIAL_ALPHA=true OPIARCH_IMAGE_VISIBILITY=public \
    bash installer/stage-engineering-root.sh "$variant" "$work" "$out/replayed-stage"
# Reproduce the accepted inventory before installing anything new.
cmp "$accepted/packages.txt" "$out/replayed-stage/packages.txt"
cmp "$accepted/reused-boot.sha256" "$out/replayed-stage/reused-boot.sha256"
test ! -e "$work/opiarch-$variant-aarch64.img"
(cd "$packages"; sha256sum -c SHA256SUMS)
cp "$out/replayed-stage/packages.txt" "$out/packages-before.txt"
unshare --mount --propagation private --pid --fork --net \
    bash -se -- "$root" "$packages" "$out" "$variant" <<'ISOLATED'
set -euo pipefail
root=$1
packages=$2
out=$3
variant=$4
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
mkdir "$root/run/priority-packages"
mount --bind "$packages" "$root/run/priority-packages"
mount -o remount,bind,ro "$root/run/priority-packages"
chroot "$root" /usr/bin/bash -se -- "$variant" <<'TARGET'
set -euo pipefail
export LC_ALL=C
variant=$1
keys=/run/priority-gnupg
install -d -m700 "$keys"
pacman-key --gpgdir "$keys" --init
trap 'gpgconf --homedir "$keys" --kill all || true' EXIT
public=/run/priority-packages/priority-pubkey.gpg
fingerprint=$(gpg --homedir "$keys" --batch --with-colons --show-keys "$public" | awk -F: '$1=="fpr"{print $10}')
[[ "$fingerprint" =~ ^[0-9A-F]{40}$ ]]
pacman-key --gpgdir "$keys" --add "$public"
pacman-key --gpgdir "$keys" --lsign-key "$fingerprint"
cat > /run/priority-pacman.conf <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
CONF
pacman=(/usr/bin/pacman --config /run/priority-pacman.conf --gpgdir "$keys")
before=$("${pacman[@]}" -Q)
printf '%s\n' "$before" > /run/packages-before.txt
declare -A old=([libnewt]=0.52.25-2)
if [[ "$variant" == touch ]]; then
    old+=([ghostscript]=10.08.0-1 [ijs]=0.35-7 [gsfonts]=20200910-6 [libraw]=0.22.3-1)
fi
files=(/run/priority-packages/*.pkg.tar.zst)
test "${#files[@]}" = "${#old[@]}"
names=("${!old[@]}")
for package in "${files[@]}"; do
    read -r name version < <("${pacman[@]}" -Qp "$package")
    test "$version" = "${old[$name]}.1"
    test "$("${pacman[@]}" -Q "$name")" = "$name ${old[$name]}"
    test -s "$package.sig"
    unset 'old[$name]'
done
test -z "${old[*]-}"
"${pacman[@]}" -U --noconfirm "${files[@]}"
"${pacman[@]}" -Dk
"${pacman[@]}" -Qk "${names[@]}"
"${pacman[@]}" -Q > /run/packages-after.txt
# Exercise only the newly added replacement; the four previous Touch
# candidates retain their accepted bytes and previously recorded runtime evidence.
test -s /usr/share/licenses/libnewt/COPYING
test -s /usr/share/licenses/libnewt/AUTHORS
runuser -u nobody -- /usr/bin/whiptail --version 2>&1 | grep -F '0.52.25'
runuser -u nobody -- /usr/bin/python -I -B - <<'PY'
import ctypes
import _snack
lib = ctypes.CDLL("libnewt.so.0.52")
for symbol in ("newtInit", "newtFinished", "newtForm", "newtButton"):
    assert getattr(lib, symbol)
print("Installed libnewt and Python extension: PASS")
PY
TARGET
cp "$root/run/packages-before.txt" "$out/transaction-before.txt"
cp "$root/run/packages-after.txt" "$out/packages-after.txt"
ISOLATED
cmp "$out/packages-before.txt" "$out/transaction-before.txt"
python3 - "$out" "$prior" "$variant" <<'PY'
import sys
from pathlib import Path
import json
out, prior = map(Path, sys.argv[1:3])
variant = sys.argv[3]
def inventory(path):
    rows = [line.split() for line in path.read_text().splitlines()]
    data = dict(rows)
    assert len(data) == len(rows)
    return data
before = inventory(out / "packages-before.txt")
after = inventory(out / "packages-after.txt")
reference = before
previous_delta = {}
if variant == "touch":
    previous_delta = {"ghostscript": "10.08.0-1.1", "ijs": "0.35-7.1", "gsfonts": "20200910-6.1", "libraw": "0.22.3-1.1"}
    previous = json.loads((prior / "STATUS.json").read_text())
    assert previous["exact_delta"] == previous_delta
    assert previous["runtime_smoke_passed"] and previous["boot_unchanged"] and not previous["release_approved"]
    assert before == inventory(prior / "packages-before.txt")
    reference = inventory(prior / "packages-after.txt")
    assert reference == before | previous_delta
else:
    assert not {"ghostscript", "ijs", "gsfonts", "libraw"} & before.keys()
assert len(before) == (224 if variant == "base" else 672)
assert reference["libnewt"] == "0.52.25-2"
delta = {"libnewt": "0.52.25-2.1"}
assert after == reference | delta
assert after["libxml2"] == before["libxml2"] == "2.15.4-1"
assert not {"linux-aarch64", "libfdk-aac", "opiarch-firmware-ap6256"} & after.keys()
(out / "STATUS.json").write_text(json.dumps({
    "variant": variant, "package_count": len(after), "exact_delta_from_accepted_inventory": delta,
    "exact_delta_from_replayed_stage": previous_delta | delta,
    "runtime_smoke_passed": True, "boot_unchanged": True,
    "libxml2_candidate_installed": False, "release_approved": False,
    "source_review_complete": False
}, indent=2) + "\n")
PY
(cd "$root"; find boot -type f -print0 | sort -z | xargs -0 sha256sum) > "$out/boot-after.sha256"
cmp "$accepted/reused-boot.sha256" "$out/boot-after.sha256"
tar -C "$root" -czf "$out/installed-license-notices.tar.gz" usr/share/licenses
test ! -e "$work/opiarch-$variant-aarch64.img"
echo "PASS: Newt integrated in temporary $variant root; exact inventory and unchanged boot verified"
