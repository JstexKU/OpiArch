#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Isolated test of the actual unsigned CI package set. Export evidence only.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$#" = 2
packages=$(realpath -e "$1")
catalog=$(realpath -e "$2")
(cd "$packages"; sha256sum -c SHA256SUMS)
work=$(mktemp -d)
export GNUPGHOME="$work/gpg"
mkdir -m 700 "$GNUPGHOME"
trap 'gpgconf --kill all || true; rm -rf -- "$work"' EXIT
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
    'OpiArch release acceptance fixture <test@example.invalid>' ed25519 sign 1d
fingerprint=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr"{print $10; exit}')
gpg --armor --export "$fingerprint" > "$work/test-public.asc"
repo=(python3 release/generations.py --public-key "$work/test-public.asc" --fingerprint "$fingerprint")
"${repo[@]}" stage testing 1 "$work/testing" --inputs "$packages" --catalog "$catalog"
"${repo[@]}" verify "$work/testing"
db="$work/testing/opiarch.db.tar.gz"
mv "$db.sig" "$work/database.sig"
if "${repo[@]}" verify "$work/testing"; then
    echo "FAIL: an unsigned repository database was accepted" >&2
    exit 1
fi
mv "$work/database.sig" "$db.sig"
package=$(find "$work/testing" -name 'opiarch-management-*.pkg.tar.zst' -type f)
printf 'tampered\n' >> "$package"
if "${repo[@]}" verify "$work/testing"; then
    echo "FAIL: a tampered repository package was accepted" >&2
    exit 1
fi
echo 'PASS: signed exact official package set and database; rejected missing signature and altered package'
