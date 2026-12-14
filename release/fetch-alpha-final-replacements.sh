#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Fetch accepted candidate packages and corresponding source pairs. No build.
set -euo pipefail
export LC_ALL=C
test "$#" = 1
out=$(realpath -e "$1")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
repo=JstexKU/OpiArch
pins=release/alpha-final-candidate-pins.json
fetch() {
    local label=$1 id run commit digest size
    read -r id run commit digest size < <(jq -er --arg label "$label" '.[$label]|[.id,.run,.commit,.sha256,.size]|@tsv' "$pins")
    gh api "repos/$repo/actions/artifacts/$id" |
        jq -e --arg digest "sha256:$digest" --argjson run "$run" --arg commit "$commit" --argjson size "$size" \
        '.digest==$digest and .workflow_run.id==$run and .workflow_run.head_sha==$commit and .size_in_bytes==$size and (.expired|not)' >/dev/null
    gh api "repos/$repo/actions/artifacts/$id/zip" > "$work/$label.zip"
    printf '%s  %s\n' "$digest" "$work/$label.zip" | sha256sum -c -
    unzip -q "$work/$label.zip" -d "$work/$label"
}
for label in review ghostscript ijs gsfonts libraw newt base touch; do fetch "$label"; done
for variant in base touch; do
    receipt="$work/$variant/integration-output"
    jq -e --arg variant "$variant" '.variant==$variant and .runtime_smoke_passed and .boot_unchanged and .exact_delta_from_accepted_inventory=={"libnewt":"0.52.25-2.1"} and (.release_approved==false)' "$receipt/STATUS.json"
    install -m644 "$receipt/packages-after.txt" "$out/accepted-$variant-packages.txt"
    install -m644 "$receipt/boot-after.sha256" "$out/accepted-$variant-boot.sha256"
done
for name in ghostscript ijs gsfonts libraw; do
    result="$work/$name/result"
    receipt="$work/review/$name"
    jq -e --arg name "$name" '.name==$name and .build_artifact_verified and .recipe_matches_buildinfo and .metadata_check_passed and (.release_approved==false)' "$receipt/STATUS.json"
    for pattern in '*.pkg.tar.zst' '*.src.tar.gz'; do
        files=("$result/$name-"$pattern)
        test "${#files[@]}" = 1
        file="${files[0]}"
        test -f "$file"
        filename="${file##*/}"
        digest=$(awk -v filename="$filename" '{n=split($2,p,"/"); if(p[n]==filename)print $1}' "$receipt/accepted-files.sha256")
        [[ "$digest" =~ ^[0-9a-f]{64}$ ]]
        printf '%s  %s\n' "$digest" "$file" | sha256sum -c -
        test ! -e "$out/$filename"
        install -m644 "$file" "$out/$filename"
    done
done
result="$work/newt/result"
(cd "$result"; sha256sum -c SHA256SUMS)
jq -e '.name=="libnewt" and .version=="0.52.25-2.1" and .source_pair_verified and .metadata_check_passed and .runtime_smoke_passed and (.release_approved==false)' "$result/STATUS.json"
for suffix in aarch64.pkg.tar.zst src.tar.gz; do
    name=libnewt-0.52.25-2.1-$suffix
    if [[ "$suffix" == src.tar.gz ]]; then name=libnewt-0.52.25-2.1.src.tar.gz; fi
    test ! -e "$out/$name"
    install -m644 "$result/$name" "$out/$name"
done
(cd "$out"; find . -maxdepth 1 -type f ! -name SHA256SUMS -printf '%P\0' | sort -z | xargs -0 sha256sum > SHA256SUMS; sha256sum -c SHA256SUMS)
