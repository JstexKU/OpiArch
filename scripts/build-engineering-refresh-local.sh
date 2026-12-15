#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Run as the owner on a disposable native aarch64 Linux build host.
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" != true
test "$(uname -m)" = aarch64
test "$(id -u)" -ne 0
if [[ $# != 4 && $# != 5 ]]; then
    echo "Usage: $0 base|touch|both SOURCE_ZIP NEW_OUTPUT_DIR AP6256_PACKAGE|--public [TOUCH_ZIP_FOR_BOTH]" >&2
    exit 2
fi
variant=$1
case "$variant" in
    base|touch) test "$#" = 4; variants=("$variant") ;;
    both) test "$#" = 5; variants=(base touch) ;;
    *) exit 2 ;;
esac
final=${OPIARCH_LOCAL_FINAL:-false}
case "$final" in
    false) ;;
    true) test "$4" != --public || { echo "Final local AP6256 builds require owner firmware inputs" >&2; exit 2; } ;;
    *) exit 2 ;;
esac
source_zip=$(realpath -e -- "$2")
output=$(realpath -m -- "$3")
private=
visibility=public
if [[ "$4" != --public ]]; then
    private=$(realpath -e -- "$4")
    visibility=private
fi
touch_zip=
if [[ "$variant" == both ]]; then touch_zip=$(realpath -e -- "$5"); fi
repo=$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)
[[ "$output/" != "$repo/"* ]]
test ! -e "$output"
test -z "$(git -C "$repo" status --porcelain --untracked-files=no)"
work=$(mktemp -d)
cleanup() {
    local rc=$?
    if findmnt -rn -o TARGET | awk -v root="$work" '$0 == root || index($0, root "/") == 1 {found=1} END {exit !found}'; then
        printf 'Build workspace still mounted: %s\n' "$work" >&2
        exit 1
    fi
    sudo rm -rf -- "$work" || rc=1
    exit "$rc"
}
trap cleanup EXIT
git clone --quiet --shared -- "$repo" "$work/source"
cd "$work/source"
bash installer/check-desktop-packages.sh --sync-only desktop-package-resolution
if [[ "$final" == true ]]; then
    mkdir "$work/replacements" "$work/stage"
    pins=release/alpha-final-candidate-pins.json
    read -r id run commit digest < <(jq -er '.["stage-inputs"]|[.id,.run,.commit,.sha256]|@tsv' "$pins")
    gh api "repos/JstexKU/OpiArch/actions/artifacts/$id" |
        jq -e --arg digest "sha256:$digest" --argjson run "$run" --arg commit "$commit" \
        '.digest==$digest and .workflow_run.id==$run and .workflow_run.head_sha==$commit and (.expired|not)' >/dev/null
    gh api "repos/JstexKU/OpiArch/actions/artifacts/$id/zip" > "$work/stage.zip"
    printf '%s  %s\n' "$digest" "$work/stage.zip" | sha256sum -c -
    unzip -q "$work/stage.zip" -d "$work/stage"
    (cd "$work/stage/engineering-packages"; sha256sum -c SHA256SUMS)
    bash release/fetch-alpha-final-replacements.sh "$work/replacements"
    for package in "$work/stage/engineering-packages/third-party/"*.pkg.tar.zst; do
        test ! -e "$work/replacements/${package##*/}"
        install -m644 -- "$package" "$work/replacements/${package##*/}"
    done
    (cd "$work/replacements"; sha256sum -- *.pkg.tar.zst > SHA256SUMS)
fi
if [[ -d "$private" ]]; then
    bash firmware/build-ap6256-package.sh "$private" "$work/private-package"
    packages=("$work/private-package/"*.pkg.tar.zst)
    test "${#packages[@]}" = 1 && test -f "${packages[0]}"
    private=${packages[0]}
fi
replacements=
if [[ "$final" == true ]]; then replacements="$work/replacements"; fi
bash scripts/package-engineering-refresh.sh engineering-packages "$private" "$replacements"
mkdir "$output"
for variant in "${variants[@]}"; do
    archive=$source_zip
    if [[ "$variant" == touch && -n "$touch_zip" ]]; then archive=$touch_zip; fi
    bash installer/unpack-engineering-input.sh "$variant" "$archive" sd-input
    sudo env GITHUB_ACTIONS=false OPIARCH_LOCAL_IMAGE=1 OPIARCH_IMAGE_VISIBILITY="$visibility" \
        OPIARCH_OFFICIAL_ALPHA="$final" bash installer/build-sd-image.sh "$variant" engineering
    if [[ "$visibility" == private ]]; then
        grep -Fx 'opiarch-firmware-ap6256 0.1.d1d1061dc4275766-1' sd-output/packages.txt
        grep -Fx private sd-output/firmware-mode.txt
    fi
    sudo chown -R "$(id -u):$(id -g)" sd-output
    mv sd-output "$output/$variant"
    rm -rf -- sd-input
done
(cd "$output"; sha256sum */*.img.zst > SHA256SUMS; sha256sum -c SHA256SUMS)
