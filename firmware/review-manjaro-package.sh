#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Evidence only. Never install, execute or publish the inspected package.
set -euo pipefail
export LC_ALL=C
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
output="$repo/manjaro-review-output"
mkdir -p "$output"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
pkg=ap6256-firmware-2020.02-10-aarch64.pkg.tar.zst
keypkg=manjaro-arm-keyring-20240211-2-any.pkg.tar.zst
a=https://mirrors.ft.uam.es/manjaro/pool/overlay-arm
b=https://mirror.math.princeton.edu/pub/manjaro/pool/overlay-arm
fetch() {
    curl --fail --silent --show-error --location --connect-timeout 15 --max-time 90 --retry 1 \
      --proto '=https' --proto-redir '=https' --max-filesize 10485760 -o "$2" "$1"
}
for name in "$pkg" "$pkg.sig" "$keypkg" "$keypkg.sig"; do
    fetch "$a/$name" "$work/$name"
    fetch "$b/$name" "$work/second-$name"
    cmp "$work/$name" "$work/second-$name"
done
test "$(stat -c %s "$work/$pkg")" = 444427
(cd "$work"; sha256sum "$pkg" "$pkg.sig" "$keypkg" "$keypkg.sig") | tee "$output/downloads.sha256"
# Inspect the detached signature, without accepting a random key from a keyserver.
mkdir -m700 "$work/gnupg"
gpg --homedir "$work/gnupg" --batch --list-packets "$work/$pkg.sig" > "$output/signature-packets.txt"
# Obtain the candidate keyring from two mirrors. This is not a trusted bootstrap:
# matching mirrors and mathematical verification are not an independent root of trust.
tar --zstd -xOf "$work/$keypkg" usr/share/pacman/keyrings/manjaro-arm.gpg > "$work/arm.gpg"
tar --zstd -xOf "$work/$keypkg" usr/share/pacman/keyrings/manjaro-arm-trusted > "$output/arm-trusted.txt"
tar --zstd -xOf "$work/$keypkg" usr/share/pacman/keyrings/manjaro-arm-revoked > "$output/arm-revoked.txt"
gpg --homedir "$work/gnupg" --batch --import "$work/arm.gpg" > "$output/keyring-import.txt" 2>&1
gpg --homedir "$work/gnupg" --batch --with-colons --fingerprint --list-keys > "$output/keyring-fingerprints.txt"
set +e
gpg --homedir "$work/gnupg" --batch --no-auto-key-retrieve --status-fd 1 --verify "$work/$pkg.sig" "$work/$pkg" > "$output/signature-status.txt" 2> "$output/signature-diagnostics.txt"
status=$?
gpg --homedir "$work/gnupg" --batch --no-auto-key-retrieve --status-fd 1 --verify "$work/$keypkg.sig" "$work/$keypkg" > "$output/keyring-signature-status.txt" 2> "$output/keyring-signature-diagnostics.txt"
key_status=$?
set -e
printf 'package_verify_exit=%s\nkeyring_verify_exit=%s\ntrust_anchor=UNVERIFIED\ninstallation=NOT_PERFORMED\n' "$status" "$key_status" | tee "$output/verification-summary.txt"
cat "$output/signature-status.txt"
# Metadata-only inspection, never extract or run package files.
zstd -dc "$work/$pkg" > "$work/package.tar"
python3 firmware/inspect-manjaro-package.py "$work/package.tar" "$output"
echo 'Evidence collected; no package, keyring, image or release approval.'
