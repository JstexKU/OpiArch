#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# CI-only isolated transaction using the exact previously accepted staging checkout.
set -euo pipefail
export LC_ALL=C
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test "$#" = 4
stage=$(realpath -e "$1")
accepted=$(realpath -e "$2")
packages=$(realpath -e "$3")
out=$(realpath -e "$4")
test "$(git -c safe.directory="$stage" -C "$stage" rev-parse HEAD)" = c6183f2ed1e1df7a863d3985e593b06790910754
if [[ "${OPIARCH_PRIORITY_NAMESPACE:-}" != yes ]]; then
    exec unshare --mount --propagation private env OPIARCH_PRIORITY_NAMESPACE=yes \
        bash "$0" "$stage" "$accepted" "$packages" "$out"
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
    bash installer/stage-engineering-root.sh touch "$work" "$out/replayed-stage"
# Reproduce the accepted inventory before installing anything new.
cmp "$accepted/packages.txt" "$out/replayed-stage/packages.txt"
cmp "$accepted/reused-boot.sha256" "$out/replayed-stage/reused-boot.sha256"
test ! -e "$work/opiarch-touch-aarch64.img"
(cd "$packages"; sha256sum -c SHA256SUMS)
cp "$out/replayed-stage/packages.txt" "$out/packages-before.txt"
unshare --mount --propagation private --pid --fork --net \
    bash -se -- "$root" "$packages" "$out" <<'ISOLATED'
set -euo pipefail
root=$1
packages=$2
out=$3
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
chroot "$root" /usr/bin/bash -se <<'TARGET'
set -euo pipefail
export LC_ALL=C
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
declare -A old=([ghostscript]=10.08.0-1 [ijs]=0.35-7 [gsfonts]=20200910-6 [libraw]=0.22.3-1)
files=(/run/priority-packages/*.pkg.tar.zst)
test "${#files[@]}" = 4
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
"${pacman[@]}" -Qk ghostscript ijs gsfonts libraw
"${pacman[@]}" -Q > /run/packages-after.txt
# Exercise actual installed programs/libraries as an unprivileged user.
# No network, display, physical devices or daemons are required.
runuser -u nobody -- /usr/bin/gs --version
runuser -u nobody -- /usr/bin/ijs-config --version
runuser -u nobody -- /usr/bin/python -I -B - <<'PY'
import ctypes
from pathlib import Path
import subprocess
lib = ctypes.CDLL("libraw.so")
lib.libraw_version.restype = ctypes.c_char_p
version = lib.libraw_version().decode("ascii")
assert version.startswith("0.22.3"), version
print("LibRaw:", version)
ctypes.CDLL("libraw_r.so")
ctypes.CDLL("libijs-0.35.so")
print("IJS and LibRaw dynamic loading: PASS")
font = next(Path("/usr/share/fonts/gsfonts").glob("*.otf"))
family = subprocess.check_output(["/usr/bin/fc-scan", "--format", "%{family}\n", str(font)], text=True)
assert family.strip(), font
print("Fontconfig:", family.strip())
test = Path("/tmp/opiarch-priority-test.ps")
pdf = Path("/tmp/opiarch-priority-test.pdf")
test.write_text("%!PS\n/Helvetica findfont 12 scalefont setfont\n72 720 moveto (OpiArch) show\nshowpage\n")
subprocess.run(["/usr/bin/gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                "-sDEVICE=pdfwrite", "-sOutputFile=" + str(pdf), str(test)], check=True)
assert pdf.read_bytes().startswith(b"%PDF-")
subprocess.run(["/usr/bin/gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                "-sDEVICE=nullpage", str(pdf)], check=True)
print("Ghostscript PostScript to PDF and PDF parse: PASS")
PY
TARGET
cp "$root/run/packages-before.txt" "$out/transaction-before.txt"
cp "$root/run/packages-after.txt" "$out/packages-after.txt"
ISOLATED
cmp "$out/packages-before.txt" "$out/transaction-before.txt"
python3 - "$out" <<'PY'
import sys
from pathlib import Path
import json
out = Path(sys.argv[1])
before = dict(line.split() for line in (out / "packages-before.txt").read_text().splitlines())
after = dict(line.split() for line in (out / "packages-after.txt").read_text().splitlines())
delta = {"ghostscript": "10.08.0-1.1", "ijs": "0.35-7.1", "gsfonts": "20200910-6.1", "libraw": "0.22.3-1.1"}
assert after == before | delta
assert after["libxml2"] == before["libxml2"] == "2.15.4-1"
assert not {"linux-aarch64", "libfdk-aac"} & after.keys()
(out / "STATUS.json").write_text(json.dumps({
    "variant": "touch", "package_count": len(after), "exact_delta": delta,
    "runtime_smoke_passed": True, "boot_unchanged": True,
    "libxml2_candidate_installed": False, "release_approved": False,
    "source_review_complete": False
}, indent=2) + "\n")
PY
(cd "$root"; find boot -type f -print0 | sort -z | xargs -0 sha256sum) > "$out/boot-after.sha256"
cmp "$accepted/reused-boot.sha256" "$out/boot-after.sha256"
tar -C "$root" -czf "$out/installed-license-notices.tar.gz" usr/share/licenses
test ! -e "$work/opiarch-touch-aarch64.img"
echo "PASS: four signed candidates integrated and exercised in temporary Touch root"
