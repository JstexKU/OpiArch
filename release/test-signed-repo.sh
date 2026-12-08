#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Offline disposable ARM64 client only. Never run on an installed system.
set -euo pipefail
test -f /.dockerenv
test "$(uname -m)" = aarch64
test "$(id -u)" = 0
test -d /inputs/kernel && test -d /inputs/uboot
work=$(mktemp -d)
export GNUPGHOME="$work/signing"
mkdir -m 700 "$GNUPGHOME"
trap 'gpgconf --kill all || true; rm -rf -- "$work"' EXIT
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
    'OpiArch disposable CI test key (NOT FOR RELEASE)' rsa2048 sign 1d
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')
[[ "$fingerprint" =~ ^[0-9A-F]{40}$ ]]
repo="$work/repo"
bash /release/stage-pacman-repo.sh /inputs/kernel /inputs/uboot "$repo" "$fingerprint"
# Separate client keyring: no copying trust or private signing material.
client="$work/client-gnupg"
mkdir -m700 "$client"
pacman-key --gpgdir "$client" --init
cfg="$work/pacman.conf"
cache="$work/cache"
mkdir "$cache"
config() {
    cat > "$cfg" <<EOF
[options]
Architecture = aarch64
GPGDir = $client
CacheDir = $cache
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
RemoteFileSigLevel = Required TrustedOnly
[opiarch]
Server = file://$1
EOF
}
p() { pacman --config "$cfg" --disable-sandbox-filesystem --noconfirm "$@"; }
reset_downloads() {
    rm -f /var/lib/pacman/sync/opiarch.db /var/lib/pacman/sync/opiarch.db.sig
    rm -f "$cache"/*
}
reject() {
    local label="$1" pattern="$2" rc
    shift 2
    set +e
    timeout 90 "$@" > "$work/rejected.log" 2>&1
    rc=$?
    set -e
    cat "$work/rejected.log"
    if [[ "$rc" != 1 ]]; then
        echo "FAIL: $label: expected Pacman rejection (exit 1), got $rc" >&2
        return 1
    fi
    if ! grep -Eiq "$pattern" "$work/rejected.log"; then
        echo "FAIL: $label: unexpected rejection diagnostic" >&2
        return 1
    fi
    if [[ -f "$work/installed.before" ]]; then
        installed_snapshot > "$work/installed.after"
        cmp "$work/installed.before" "$work/installed.after"
    fi
    echo "PASS: rejected $label"
}
# timeout calls an executable, not shell functions; all client options explicit.
client_cmd=(pacman --config "$cfg" --disable-sandbox-filesystem --noconfirm)
config "$repo"
reset_downloads
reject "unknown signing key" 'signature|public key|keyring|trust|PGP' "${client_cmd[@]}" -Syy
# Trust only this exact ephemeral fingerprint, verified against exported key.
actual=$(gpg --batch --with-colons --show-keys "$repo/signing-public.asc" | awk -F: '$1=="fpr" {print $10; exit}')
test "$actual" = "$fingerprint"
pacman-key --gpgdir "$client" --add "$repo/signing-public.asc"
pacman-key --gpgdir "$client" --lsign-key "$fingerprint"
reset_downloads
p -Syy
p -Sl opiarch
# A synthetic older companion package tests a genuine version upgrade.
# No synthetic package enters the candidate repository or release artifact.
fixture="$work/fixture"
mkdir "$fixture"
cat > "$fixture/.PKGINFO" <<'EOF'
pkgname = opiarch-kernel-hooks
pkgbase = opiarch-kernel-hooks
pkgver = 0-1
pkgdesc = CI only older version fixture
url = https://github.com/JstexKU/OpiArch
builddate = 1
packager = OpiArch CI fixture
size = 0
arch = any
license = GPL-3.0-only
EOF
old="$work/opiarch-kernel-hooks-0-1-any.pkg.tar.zst"
tar -C "$fixture" -cf - .PKGINFO | zstd -q -o "$old"
gpg --batch --local-user "$fingerprint" --detach-sign "$old"
# Existing kernel stays installed; remove only the companion and U-Boot package
# from the disposable accepted Base. No physical /boot or devices mounted.
p -R opiarch-kernel-hooks uboot-opiarch
p -U "$old"
test "$(pacman -Q opiarch-kernel-hooks)" = 'opiarch-kernel-hooks 0-1'
p -Syu
test "$(pacman -Q opiarch-kernel-hooks)" = 'opiarch-kernel-hooks 1-1'
test "$(pacman -Qqo /usr/lib/opiarch/remove-kernel-initramfs)" = opiarch-kernel-hooks
p -S uboot-opiarch
p -S linux-opiarch
test "$(pacman -Q linux-opiarch)" = 'linux-opiarch 7.3.8-1'
test "$(pacman -Q uboot-opiarch)" = 'uboot-opiarch 2026.01-1'
pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch linux-aarch64
test -s /boot/Image-opiarch-pciefix
test -s /boot/initramfs-opiarch-pciefix.img
test -s /boot/Image
test -s /boot/initramfs-linux.img
lsinitcpio /boot/initramfs-opiarch-pciefix.img > "$work/initramfs.list"
grep -E 'phy-rockchip-naneng-combphy\.ko([.]|$)' "$work/initramfs.list"
echo "PASS: strict Pacman upgrade of fixture, installation/reinstallation of exact accepted packages and stock coexistence"
# Negative tests use independent copies and reset only disposable repo/cache.
# Assert the installed package database and critical installed files are unchanged.
installed_snapshot() {
    find /var/lib/pacman/local -type f -print0 | sort -z | xargs -0 -r sha256sum
    sha256sum /usr/lib/opiarch/remove-kernel-initramfs /usr/bin/opiarch-boot \
        /boot/Image /boot/Image-opiarch-pciefix /boot/initramfs-linux.img /boot/initramfs-opiarch-pciefix.img
}
installed_snapshot > "$work/installed.before"
bad="$work/bad"
cp -a "$repo" "$bad"
rm -f "$bad/opiarch.db.sig" "$bad/opiarch.db.tar.gz.sig"
config "$bad"; reset_downloads
reject "unsigned database" 'signature|PGP|failed retrieving file .opiarch[.]db[.]sig.' "${client_cmd[@]}" -Syy
rm -rf "$bad"; cp -a "$repo" "$bad"
printf 'tamper' >> "$bad/opiarch.db.tar.gz"
config "$bad"; reset_downloads
reject "tampered database" 'signature|invalid|corrupt|PGP' "${client_cmd[@]}" -Syy
# Separate the transport size limit from content integrity.
pkg=opiarch-kernel-hooks-1-1-any.pkg.tar.zst
rm -rf "$bad"; cp -a "$repo" "$bad"
printf 'tamper' >> "$bad/$pkg"
test "$(stat -c %s "$bad/$pkg")" -gt "$(stat -c %s "$repo/$pkg")"
config "$bad"; reset_downloads
p -Syy
reject "oversized package" 'Exceeded the maximum allowed file size' "${client_cmd[@]}" -S opiarch-kernel-hooks
rm -rf "$bad"; cp -a "$repo" "$bad"
# Flip an existing byte, preserving size; retain the genuine DB and signature.
python3 - "$bad/$pkg" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
data = bytearray(p.read_bytes())
assert len(data) > 0
data[len(data) // 2] ^= 1
p.write_bytes(data)
PY
test "$(stat -c %s "$bad/$pkg")" = "$(stat -c %s "$repo/$pkg")"
if cmp -s "$bad/$pkg" "$repo/$pkg"; then exit 1; fi
# Verify independently that the original detached signature rejects the changed bytes.
if gpg --batch --verify "$repo/$pkg.sig" "$bad/$pkg"; then
    echo "FAIL: altered package signature accepted" >&2; exit 1
fi
config "$bad"; reset_downloads
p -Syy
reject "same-size tampered package" 'signature|invalid|corrupt|checksum|PGP' "${client_cmd[@]}" -S opiarch-kernel-hooks
# Keep the package bytes intact but replace its signature with one for another
# package. Re-sign the DB to embed the wrong signature; do not let the DB
# signature itself be the reason for rejection.
rm -rf "$bad"; mkdir "$bad"
cp "$repo/$pkg" "$bad/"
cp "$repo/uboot-opiarch-2026.01-1-aarch64.pkg.tar.zst.sig" "$bad/$pkg.sig"
(cd "$bad"; repo-add --sign --key "$fingerprint" --include-sigs opiarch.db.tar.gz ./*.pkg.tar.zst)
config "$bad"; reset_downloads
p -Syy
reject "wrong package signature in signed database" 'signature|invalid|corrupt|PGP' "${client_cmd[@]}" -S opiarch-kernel-hooks
# Regenerate a signed database with a package for which no signature exists.
# This exercises package signature policy independently of database policy.
rm -rf "$bad"; mkdir "$bad"
cp "$repo/opiarch-kernel-hooks-1-1-any.pkg.tar.zst" "$bad/"
(cd "$bad"; repo-add --sign --key "$fingerprint" opiarch.db.tar.gz ./*.pkg.tar.zst)
config "$bad"; reset_downloads
p -Syy
reject "unsigned package in signed database" 'signature|PGP|failed retrieving file .opiarch-kernel-hooks-1-1-any[.]pkg[.]tar[.]zst[.]sig.' "${client_cmd[@]}" -S opiarch-kernel-hooks
test "$(pacman -Q opiarch-kernel-hooks)" = 'opiarch-kernel-hooks 1-1'
pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch linux-aarch64
installed_snapshot > "$work/installed.after"
cmp "$work/installed.before" "$work/installed.after"
echo "PASS: all signature policy negative cases; accepted installed packages and boot files unchanged"
# No keyring, repository or fixture is exported, only workflow text evidence.
