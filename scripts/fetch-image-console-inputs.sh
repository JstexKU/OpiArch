#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Resolve signed package bytes using the already authenticated ARM64 packaging root.
set -euo pipefail
umask 022
test "${GITHUB_ACTIONS:-}" = true
test "$(uname -m)" = aarch64
cd "$(dirname "$0")/.."
dest="$PWD/kernel-input/console"
mkdir "$dest"
die() { printf 'Console input selection: %s\n' "$*" >&2; exit 1; }
# Distinguish machine-readable rows from pacman's informational stdout.
# Keep the raw output in the CI log even when resolution fails.
if ! docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges -e LC_ALL=C opiarch-uboot-ready:ci \
  pacman -Sp -dd --print-format 'OPIARCH_PACKAGE %n %r %f' kitty-terminfo ncurses kbd \
  > "$dest/selection.raw"; then
    cat "$dest/selection.raw" >&2
    die "pacman resolution failed"
fi
cat "$dest/selection.raw"
sed -n 's/^OPIARCH_PACKAGE //p' "$dest/selection.raw" > "$dest/selection.txt"
rm "$dest/selection.raw"
declare -A seen=()
while read -r name repo file extra; do
    case "$name" in kitty-terminfo|ncurses|kbd) ;; *) die "unexpected package row: $name $repo $file $extra" ;; esac
    case "$repo" in core|extra|alarm|aur) ;; *) die "unexpected repository: $repo ($name)" ;; esac
    [[ -z "$extra" && "$file" =~ ^[a-zA-Z0-9._+:-]+\.pkg\.tar\.(xz|zst)$ ]] || die "invalid filename: $file $extra"
    [[ "$file" == "$name"-* && ! -v "seen[$name]" ]] || die "duplicate or mismatched package: $name $file"
    seen[$name]=1
    ok=false
    for mirror in https://mirror.math.princeton.edu/pub/archlinuxarm https://mirror.ufscar.br/archlinux-arm; do
        url="$mirror/aarch64/$repo/$file"
        rm -f -- "$dest/$file" "$dest/$file.sig"
        if curl --fail --silent --show-error --location --retry 2 \
          --proto '=https' --proto-redir '=https' -o "$dest/$file" "$url" &&
           curl --fail --silent --show-error --location --retry 2 \
          --proto '=https' --proto-redir '=https' -o "$dest/$file.sig" "$url.sig"; then
            printf '%s\t%s\t%s\n' "$name" "$file" "$url" >> "$dest/sources.tsv"
            ok=true
            break
        fi
    done
    "$ok" || die "no mirror provided package and signature: $file"
done < "$dest/selection.txt"
test "${#seen[@]}" = 3 || die "expected three packages, found ${#seen[@]}"
# Verify all three packages with libalpm's required trusted detached signatures,
# in a disposable authenticated container, not the target image.
docker run --rm -i --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$dest,dst=/inputs,readonly" \
  opiarch-uboot-ready:ci /bin/bash -se <<'VERIFY'
set -euo pipefail
cat > /tmp/console-pacman.conf <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
CONF
shopt -s nullglob
packages=(/inputs/*.pkg.tar.xz /inputs/*.pkg.tar.zst)
test "${#packages[@]}" = 3
pacman --config /tmp/console-pacman.conf -U --noconfirm "${packages[@]}"
pacman -Q kitty-terminfo ncurses kbd
VERIFY
(cd "$dest"; shopt -s nullglob; packages=(*.pkg.tar.xz *.pkg.tar.zst); signatures=(*.sig); test "${#packages[@]}" = 3; test "${#signatures[@]}" = 3; sha256sum -- "${packages[@]}" "${signatures[@]}" selection.txt sources.tsv > SHA256SUMS; sha256sum -c SHA256SUMS)
