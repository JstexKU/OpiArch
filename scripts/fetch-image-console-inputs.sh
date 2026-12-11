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
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges opiarch-uboot-ready:ci \
  pacman -Sp -dd --print-format '%n %r %f' kitty-terminfo ncurses kbd \
  > "$dest/selection.txt"
declare -A seen=()
while read -r name repo file extra; do
    case "$name" in kitty-terminfo|ncurses|kbd) ;; *) exit 1 ;; esac
    case "$repo" in core|extra|alarm|aur) ;; *) exit 1 ;; esac
    [[ -z "$extra" && "$file" =~ ^[a-zA-Z0-9._+:-]+\.pkg\.tar\.zst$ ]]
    [[ "$file" == "$name"-* && ! -v "seen[$name]" ]]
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
    "$ok"
done < "$dest/selection.txt"
test "${#seen[@]}" = 3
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
pacman --config /tmp/console-pacman.conf -U --noconfirm /inputs/*.pkg.tar.zst
pacman -Q kitty-terminfo ncurses kbd
VERIFY
(cd "$dest"; sha256sum -- *.pkg.tar.zst *.sig selection.txt sources.tsv > SHA256SUMS; sha256sum -c SHA256SUMS)
