#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Run as the owner on a disposable native aarch64 Linux build host.
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" != true
test "$(uname -m)" = aarch64
test "$(id -u)" -ne 0
if [[ $# != 3 && $# != 4 ]]; then
    echo "Usage: $0 BASE_ZIP TOUCH_ZIP NEW_OUTPUT_DIR [AUTHORIZED_FIRMWARE_DIRECTORY]" >&2
    exit 2
fi
base=$(realpath -e -- "$1")
touch=$(realpath -e -- "$2")
output=$(realpath -m -- "$3")
private=
if [[ $# == 4 ]]; then private=$(realpath -e -- "$4"); fi
visibility=public
if [[ -n "$private" ]]; then visibility=private; fi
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
bash scripts/package-engineering-refresh.sh engineering-packages "$private"
mkdir "$output"
for variant in base touch; do
    if [[ "$variant" == base ]]; then archive=$base; else archive=$touch; fi
    bash installer/unpack-engineering-input.sh "$variant" "$archive" sd-input
    sudo env GITHUB_ACTIONS=false OPIARCH_LOCAL_IMAGE=1 OPIARCH_IMAGE_VISIBILITY="$visibility" \
        bash installer/build-sd-image.sh "$variant" engineering
    sudo chown -R "$(id -u):$(id -g)" sd-output
    mv sd-output "$output/$variant"
    rm -rf -- sd-input
done
(cd "$output"; sha256sum */*.img.zst > SHA256SUMS; sha256sum -c SHA256SUMS)
