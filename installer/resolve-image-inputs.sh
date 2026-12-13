#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Use the exact source inventory and a checksum-bound copy of the sync databases.
set -euo pipefail
export LC_ALL=C
root=$1 sync=$2 dest=$3 variant=$4
mkdir -p "$dest" "$root/run/opiarch-resolver/db/sync"
resolver="$root/run/opiarch-resolver"
trap 'rm -rf -- "$resolver"' EXIT
cp -a "$root/var/lib/pacman/local" "$resolver/db/"
cp -- "$sync/"*.db "$resolver/db/sync/"
cat > "$resolver/pacman.conf" <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required DatabaseOptional TrustedOnly
[core]
Server = https://mirror.math.princeton.edu/pub/archlinuxarm/$arch/$repo
[extra]
Server = https://mirror.math.princeton.edu/pub/archlinuxarm/$arch/$repo
CONF
required=(kitty-terminfo ncurses kbd fastfetch pacman-contrib fakeroot restic)
case "$variant" in
    base) ;;
    touch)
        mapfile -t touch_packages < "$(dirname -- "$0")/../profiles/touch/packages.txt"
        required+=(plymouth "${touch_packages[@]}")
        ;;

    *) exit 2 ;;
esac
missing=()
for name in "${required[@]}"; do
    if ! chroot "$root" /usr/bin/pacman -Q "$name" >/dev/null 2>&1; then
        missing+=("$name")
    fi
done
: > "$dest/selection.raw"
if (("${#missing[@]}")); then
    chroot "$root" /usr/bin/pacman --config /run/opiarch-resolver/pacman.conf \
  --dbpath /run/opiarch-resolver/db -Sp --noconfirm --needed \
  --print-format 'OPIARCH_PACKAGE %n %r %f' "${missing[@]}" > "$dest/selection.raw"
fi
cat "$dest/selection.raw"
sed -n 's/^OPIARCH_PACKAGE //p' "$dest/selection.raw" | sort > "$dest/selection.txt"
rm "$dest/selection.raw"
: > "$dest/sources.tsv"
declare -A seen=()
while read -r name repo file extra; do
    [[ "$name" =~ ^[[:alnum:]][[:alnum:]@._+-]*$ ]]
    [[ "$repo" == core || "$repo" == extra ]]
    [[ -z "$extra" && "$file" =~ ^[a-zA-Z0-9._+:-]+\.pkg\.tar\.(xz|zst)$ ]]
    [[ "$file" == "$name"-* && ! -v "seen[$name]" ]]
    if chroot "$root" /usr/bin/pacman -Q "$name" >/dev/null 2>&1; then
        printf 'Refusing a partial upgrade of %s\n' "$name" >&2
        exit 1
    fi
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
(cd "$dest"; find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
