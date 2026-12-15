#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
sources=$(realpath -e "$1")
output=$(realpath -m "$2")
assets=$(cd -- "$(dirname -- "$0")" && pwd)
only=${3:-}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for size in 7680x4320 3840x2160 2560x1440 preview; do mkdir -p "$output/$size"; done
while IFS=$'\t' read -r stem; do
    if [[ -n "$only" && "$stem" != "$only" ]]; then continue; fi
    source="$sources/$stem.png"
    magick identify "$source" >/dev/null
    for size in 7680x4320 3840x2160 2560x1440; do
        width=${size%x*}
        logo_width=$((width * 9 / 100))
        rsvg-convert -w "$logo_width" "$assets/../logo.svg" > "$work/logo.png"
        quality=89
        if [[ "$width" == 2560 ]]; then quality=81; fi
        magick "$source" -colorspace sRGB -filter Lanczos -resize "$size^" -gravity center -extent "$size" \
            "$work/logo.png" -gravity center -compose over -composite -strip -quality "$quality" \
            -define webp:method=6 "$output/$size/$stem.webp"
    done
    magick "$output/2560x1440/$stem.webp" -resize 480x270 -strip -quality 78 "$output/preview/$stem.webp"
done < <(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))))' "$assets/collection/catalog.json")
