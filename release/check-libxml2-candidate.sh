#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Verify the successful intermediate candidate; do not rebuild or install it.
set -euo pipefail
export LC_ALL=C
test "$#" = 3
candidate=$(realpath -e "$1")
prior=$(realpath -e "$2")
out=$(realpath -m "$3")
mkdir "$out"
work=$(mktemp -d)
trap 'gpgconf --homedir "$work/gpg" --kill all || true; rm -rf -- "$work"' EXIT
(cd "$candidate"; sha256sum -c SHA256SUMS)
jq -e '.upstream_tests_passed and .abi_checks_passed and (.release_approved == false) and (.security_fix_verified == false)' "$candidate/STATUS.json"
pkg="$candidate/libxml2-2.15.4-1.1-aarch64.pkg.tar.zst"
src="$candidate/libxml2-2.15.4-1.1.src.tar.gz"
test -s "$pkg" && test -s "$src"
sha256sum "$pkg" "$src" > "$out/candidate.sha256"
# Use the exact signed archive previously collected, not a newer mirror version.
unzip -p "$prior" priority-evidence.json > "$work/prior.json"
jq -e '[.[] | select(.name == "libxml2" and .version == "2.15.4-1")] | length == 1' "$work/prior.json"
row=$(jq -ce '.[] | select(.name == "libxml2" and .version == "2.15.4-1")' "$work/prior.json")
printf '%s\n' "$row" > "$out/original-package-evidence.json"
url=$(jq -er .package_url <<< "$row")
case "$url" in
    https://mirror.math.princeton.edu/pub/archlinuxarm/*|https://mirror.ufscar.br/archlinux-arm/*) ;;
    *) exit 1 ;;
esac
if ! curl -fsSL --retry 1 --max-time 90 --proto '=https' --proto-redir '=https' "$url" -o "$work/original.pkg.tar.xz" ||
   ! curl -fsSL --retry 1 --max-time 90 --proto '=https' --proto-redir '=https' "$url.sig" -o "$work/original.sig"; then
    printf 'ORIGINAL_ARCHIVE_UNAVAILABLE\n' > "$out/abi-status.txt"
    exit 0
fi
printf '%s  %s\n' "$(jq -er .package_sha256 <<< "$row")" "$work/original.pkg.tar.xz" | sha256sum -c -
printf '%s  %s\n' "$(jq -er .signature_sha256 <<< "$row")" "$work/original.sig" | sha256sum -c -
install -d -m700 "$work/gpg"
key=68B3537F39A313B3E574D06777193F152BDBE6A6
gpg --homedir "$work/gpg" --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
gpg --homedir "$work/gpg" --batch --status-fd 1 --verify "$work/original.sig" "$work/original.pkg.tar.xz" > "$out/signature-status.txt"
awk -v fp="$key" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' "$out/signature-status.txt"
for kind in original candidate; do
    if [[ "$kind" == original ]]; then archive="$work/original.pkg.tar.xz"; else archive="$pkg"; fi
    mapfile -t members < <(bsdtar -tf "$archive" | grep -E '^usr/lib/libxml2[.]so[.]16[.][0-9]+[.][0-9]+$')
    test "${#members[@]}" = 1
    bsdtar -xOf "$archive" "${members[0]}" > "$work/$kind.so"
    readelf -h "$work/$kind.so" | grep -E 'Machine:.*AArch64'
    readelf -d "$work/$kind.so" > "$out/$kind-dynamic.txt"
    grep -E 'SONAME.*\[libxml2[.]so[.]16\]' "$out/$kind-dynamic.txt"
    readelf --dyn-syms --wide "$work/$kind.so" |
        awk '$1 ~ /^[0-9]+:$/ && ($5=="GLOBAL" || $5=="WEAK") && ($6=="DEFAULT" || $6=="PROTECTED") && $7!="UND" && NF>=8 {print $8, $4}' |
        sort -u > "$out/$kind-symbols.txt"
    test -s "$out/$kind-symbols.txt"
done
comm -23 "$out/original-symbols.txt" "$out/candidate-symbols.txt" > "$out/missing-symbols.txt"
comm -13 "$out/original-symbols.txt" "$out/candidate-symbols.txt" > "$out/added-symbols.txt"
test ! -s "$out/missing-symbols.txt"
printf 'EXPORTED_SYMBOLS_RETAINED\n' > "$out/abi-status.txt"
wc -l "$out/"*symbols.txt
# Exported-symbol coverage is not a complete ABI or security proof.
