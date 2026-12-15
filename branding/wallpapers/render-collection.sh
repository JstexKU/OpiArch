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
python3 - "$assets/collection/catalog.json" > "$work/catalog.tsv" <<'PY'
import json
import sys

with open(sys.argv[1]) as source:
    for stem, item in json.load(source).items():
        mark = item["mark"]
        print(stem, mark["corner"], mark["primary"], mark["accent"],
              mark["opacity_percent"], sep="\t")
PY
while IFS=$'\t' read -r stem corner primary accent opacity; do
    if [[ -n "$only" && "$stem" != "$only" ]]; then continue; fi
    source="$sources/$stem.png"
    magick identify "$source" >/dev/null
    # Preserve all geometry and adjust only the two official fill colours.
    sed "s/#1793d1/$primary/g; s/#f59e42/$accent/g" "$assets/../logo.svg" > "$work/mark.svg"
    for size in 7680x4320 3840x2160 2560x1440; do
        width=${size%x*}
        height=${size#*x}
        logo_width=$((width * 52 / 1000))
        offset_x=$((width * 42 / 1000))
        offset_y=$((height * 60 / 1000))
        rsvg-convert -w "$logo_width" "$work/mark.svg" > "$work/logo.png"
        quality=89
        if [[ "$width" == 2560 ]]; then quality=81; fi
        magick "$source" -colorspace sRGB -filter Lanczos -resize "$size^" -gravity center -extent "$size" \
            \( "$work/logo.png" -channel A -evaluate multiply "0.$opacity" +channel \) \
            -gravity "$corner" -geometry "+$offset_x+$offset_y" -compose over -composite \
            -strip -quality "$quality" -define webp:method=6 "$output/$size/$stem.webp"
    done
    magick "$output/2560x1440/$stem.webp" -resize 480x270 -strip -quality 78 "$output/preview/$stem.webp"
done < "$work/catalog.tsv"
