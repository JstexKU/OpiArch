#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Resolve actual aarch64 repositories with an empty isolated Pacman database.
set -euo pipefail
export LC_ALL=C
sync_only=false
if [[ "${1:-}" == --sync-only ]]; then sync_only=true; shift; fi
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
out=$(realpath -m -- "$1")
mkdir -p "$out/sync"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir -p "$scratch/db/sync"
if [[ $# == 2 ]]; then
    cp -- "$2"/{core,extra}.db "$out/sync/"
else
    for mirror in https://mirror.math.princeton.edu/pub/archlinuxarm https://mirror.ufscar.br/archlinux-arm; do
        if curl -fsSL --retry 2 --max-time 120 --proto '=https' --proto-redir '=https' "$mirror/aarch64/core/core.db" -o "$scratch/core.db" &&
           curl -fsSL --retry 2 --max-time 120 --proto '=https' --proto-redir '=https' "$mirror/aarch64/extra/extra.db" -o "$scratch/extra.db"; then
            cp -- "$scratch"/{core,extra}.db "$out/sync/"
            break
        fi
    done
fi
cp -- "$out"/sync/{core,extra}.db "$scratch/db/sync/"
(cd "$out/sync"; sha256sum core.db extra.db > SHA256SUMS)
if "$sync_only"; then exit 0; fi
cat > "$scratch/pacman.conf" <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required DatabaseOptional TrustedOnly
[core]
Server = https://mirror.math.princeton.edu/pub/archlinuxarm/$arch/$repo
[extra]
Server = https://mirror.math.princeton.edu/pub/archlinuxarm/$arch/$repo
CONF
for profile in xfce phosh gnome plasma combined; do
    jq -er --arg p "$profile" '
        if $p == "combined" then [.[].packages[]] | unique else .[$p].packages end | .[]
    ' "$repo/desktop/profiles.json" > "$scratch/targets"
    mapfile -t targets < "$scratch/targets"
    pacman --config "$scratch/pacman.conf" --dbpath "$scratch/db"         -Sp --noconfirm --print-format 'OPIARCH_PACKAGE %n %v %r %f' "${targets[@]}" > "$scratch/result"
    sed -n 's/^OPIARCH_PACKAGE //p' "$scratch/result" | sort > "$out/$profile.txt"
    cut -d ' ' -f 1 "$out/$profile.txt" | sort -u > "$scratch/names"
    sort -u "$scratch/targets" > "$scratch/sorted"
    missing=$(comm -23 "$scratch/sorted" "$scratch/names")
    if [[ -n "$missing" ]]; then printf '%s\n' "$missing" >&2; exit 1; fi
    printf '%s: %s resolved packages\n' "$profile" "$(wc -l < "$out/$profile.txt")"
done
