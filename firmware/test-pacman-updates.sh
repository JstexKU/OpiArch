#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Isolated test of Pacman file conflicts. Synthetic data only, no device firmware.
set -euo pipefail
export LC_ALL=C
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
command -v bsdtar
bsdtar --version
pacman --version
repo-add --version
work=$(mktemp -d)
export GNUPGHOME="$work/signing"
mkdir -m700 "$GNUPGHOME"
trap 'gpgconf --kill all || true; rm -rf -- "$work"' EXIT
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'OpiArch firmware fixture only' rsa2048 sign 1d
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10;exit}')
[[ "$fingerprint" =~ ^[0-9A-F]{40}$ ]]
gpg --batch --export "$fingerprint" > "$work/pub.gpg"
client="$work/client"
mkdir -m700 "$client"
pacman-key --gpgdir "$client" --init
pacman-key --gpgdir "$client" --add "$work/pub.gpg"
pacman-key --gpgdir "$client" --lsign-key "$fingerprint"
target="$work/root"
repo="$work/repo"
mkdir -p "$target/var/lib/pacman/local" "$target/var/cache/pacman/pkg" "$target/var/log" "$repo" "$work/hooks"
cfg="$work/pacman.conf"
cat > "$cfg" <<EOF
[options]
Architecture = aarch64
GPGDir = $client
DBPath = $target/var/lib/pacman
CacheDir = $target/var/cache/pacman/pkg
LogFile = $target/var/log/pacman.log
HookDir = $work/hooks
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
RemoteFileSigLevel = Required TrustedOnly
[fixtures]
Server = file://$repo
EOF
p() { pacman --root "$target" --config "$cfg" --noconfirm "$@"; }
make_fixture() {
    local name="$1" version="$2" tree="$work/tree" path
    shift 2
    mkdir "$tree"
    for path in "$@"; do
        mkdir -p "$tree/$(dirname "$path")"
        printf 'SYNTHETIC CI ONLY %s %s\n' "$name" "$version" > "$tree/$path"
    done
    cat > "$tree/.PKGINFO" <<EOF
pkgname = $name
pkgbase = $name
pkgver = $version
pkgdesc = Synthetic CI fixture, never distribute
builddate = 1
packager = CI
size = 128
arch = any
license = GPL-3.0-only
EOF
    (cd "$tree"; tar -cf - .PKGINFO usr) | zstd -q -o "$repo/$name-$version-any.pkg.tar.zst"
    local archive="$repo/$name-$version-any.pkg.tar.zst"
    # repo-add uses bsdtar; assert its exact metadata lookup works before
    # proceeding, and retain diagnostics for any archive/tool failure.
    zstd -t "$archive"
    bsdtar -tf "$archive"
    bsdtar -xOf "$archive" .PKGINFO > "$work/package-info"
    cmp "$tree/.PKGINFO" "$work/package-info"
    gpg --batch --local-user "$fingerprint" --detach-sign "$archive"
    rm -rf "$tree"
}
publish() {
    rm -f "$repo"/fixtures.db* "$repo"/fixtures.files*
    # Pacman 6.0 embeds available signatures by default. Newer repo-add
    # requires --include-sigs explicitly; feature-detect instead of assuming.
    local help
    local -a flags=()
    help=$(repo-add --help 2>&1 || true)
    if [[ "$help" == *--include-sigs* ]]; then
        flags+=(--include-sigs)
    fi
    (cd "$repo"; repo-add --sign --key "$fingerprint" "${flags[@]}" fixtures.db.tar.gz ./*.pkg.tar.zst)
    test -s "$repo/fixtures.db.tar.gz.sig"
    gpg --batch --verify "$repo/fixtures.db.tar.gz.sig" "$repo/fixtures.db.tar.gz"
    # Prove signatures are present in the generated metadata independently
    # of the repo-add version. Pacman still enforces Required TrustedOnly.
    python3 - "$repo/fixtures.db.tar.gz" "$repo" <<'PY'
import base64
from pathlib import Path
import sys
import tarfile
with tarfile.open(sys.argv[1]) as db:
    count = 0
    for member in db:
        if not member.isfile() or not member.name.endswith("/desc"):
            continue
        lines = db.extractfile(member).read().decode().splitlines()
        name = lines[lines.index("%FILENAME%") + 1]
        sig = base64.b64decode(lines[lines.index("%PGPSIG%") + 1], validate=True)
        assert sig == (Path(sys.argv[2]) / (name + ".sig")).read_bytes(), name
        count += 1
    assert count == 2, count
PY
    echo "PASS: signed database and embedded package signatures verified"
}
prefix=usr/lib/firmware/brcm
names=(brcmfmac43456-sdio.bin brcmfmac43456-sdio.clm_blob brcmfmac43456-sdio.txt BCM4345C5.hcd)
make_fixture linux-firmware-broadcom 1-1 "$prefix/unrelated.bin"
make_fixture wireless-regdb 1-1 usr/lib/firmware/regulatory.db
publish
p -Sy linux-firmware-broadcom wireless-regdb
# Model the existing direct-copy installation: these four files are unowned.
for name in "${names[@]}"; do printf 'synthetic local %s\n' "$name" > "$target/$prefix/$name"; done
(cd "$target/$prefix"; sha256sum "${names[@]}") > "$work/local.sha256"
snapshot() { (cd "$target/$prefix"; sha256sum -c "$work/local.sha256"); }
make_fixture linux-firmware-broadcom 2-1 "$prefix/unrelated.bin" "$prefix/new-unrelated.bin"
rm "$repo"/linux-firmware-broadcom-1-1-any.pkg.tar.zst{,.sig}
publish
p -Syyu
test "$(p -Q linux-firmware-broadcom)" = "linux-firmware-broadcom 2-1"
snapshot
echo "PASS: normal signed upgrade preserves all four unowned firmware files"
# A future upstream package owning one of the same paths must fail, not overwrite.
make_fixture linux-firmware-broadcom 3-1 "$prefix/unrelated.bin" "$prefix/${names[0]}"
rm "$repo"/linux-firmware-broadcom-2-1-any.pkg.tar.zst{,.sig}
publish
set +e
p -Syyu > "$work/rejected.log" 2>&1
rc=$?
set -e
cat "$work/rejected.log"
test "$rc" = 1
grep -Eiq 'conflicting files|exists in filesystem' "$work/rejected.log"
test "$(p -Q linux-firmware-broadcom)" = "linux-firmware-broadcom 2-1"
snapshot
echo "PASS: conflicting signed upgrade rejected without changing local firmware"
# No package archives, keys, or synthetic files leave this temporary test.
