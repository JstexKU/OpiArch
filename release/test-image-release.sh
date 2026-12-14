#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
variant="$1"
archive="$2"
selector=(--historical-opi008)
if [[ $# = 3 ]]; then selector=(--receipts "$3"); fi
work=$(mktemp -d)
export GNUPGHOME="$work/gpg"
mkdir -m700 "$GNUPGHOME"
trap 'gpgconf --kill all || true; rm -rf "$work"' EXIT
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
 'OpiArch disposable image CI (NOT FOR RELEASE)' rsa2048 sign 1d
fp=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')
gpg --batch --armor --export "$fp" > "$work/public.asc"
python3 release/image-release.py "${selector[@]}" stage "$variant" "$archive" "$work/assets" "$GNUPGHOME" "$fp" --mode engineering
python3 release/image-release.py "${selector[@]}" verify "$variant" "$work/assets" "$work/public.asc" "$fp" --mode engineering
cat "$work/assets/image-manifest.json"
reject() {
    local label="$1"; shift
    if "$@"; then echo "FAIL: unexpectedly accepted $label" >&2; exit 1; fi
    echo "PASS: rejected $label"
}
reject "engineering signature used for release" python3 release/image-release.py "${selector[@]}" verify \
 "$variant" "$work/assets" "$work/public.asc" "$fp" --mode release
mv "$work/assets/image-manifest.json.sig" "$work/manifest.sig"
reject "unsigned inventory" python3 release/image-release.py "${selector[@]}" verify \
 "$variant" "$work/assets" "$work/public.asc" "$fp" --mode engineering
mv "$work/manifest.sig" "$work/assets/image-manifest.json.sig"
part=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["assets"][0]["name"])' "$work/assets/image-manifest.json")
mv "$work/assets/$part" "$work/part"
reject "missing image asset" python3 release/image-release.py "${selector[@]}" verify \
 "$variant" "$work/assets" "$work/public.asc" "$fp" --mode engineering
mv "$work/part" "$work/assets/$part"
printf 'altered' >> "$work/assets/$part"
reject "tampered image asset" python3 release/image-release.py "${selector[@]}" verify \
 "$variant" "$work/assets" "$work/public.asc" "$fp" --mode engineering
echo "PASS: exact $variant image signing and negative cases; no signed artifacts or keys exported"
