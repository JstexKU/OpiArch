#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
export LC_ALL=C
test "$#" = 1
out=$(realpath -m "$1")
mkdir -- "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
inputs=release/official-alpha-inputs.json
base=$(jq -er .accepted_image_build "$inputs")
# A boot source/recipe change requires separate qualification and a new pinned input.
git diff --exit-code "$base" HEAD -- kernel bootloader packaging/uboot-opiarch packaging/opiarch-kernel-hooks \
    scripts/build-kernel-arm64.sh scripts/build-uboot.sh scripts/package-uboot.sh
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
fetch() {
    local section=$1 id run commit digest
    read -r id run commit digest < <(jq -er --arg section "$section" '.[$section]|[.artifact,.run,.commit,.zip_sha256]|@tsv' "$inputs")
    gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id" |
        jq -e --arg digest "sha256:$digest" --arg commit "$commit" --arg run "$run" \
        '.digest == $digest and (.workflow_run.id|tostring) == $run and .workflow_run.head_sha == $commit and (.expired|not)'
    gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id/zip" > "$work/$section.zip"
    printf '%s  %s\n' "$digest" "$work/$section.zip" | sha256sum -c -
}
mkdir "$work/verified-opi-025"
bash release/check-opi-025-inputs.sh "$work/verified-opi-025"
bash release/fetch-alpha-final-replacements.sh "$work/verified-opi-025"
bash release/check-pinned-management.sh "$work/management"
management_commit=$(jq -er .management.commit "$inputs")
management_package="$work/management/opiarch-management-0.1.0-17-any.pkg.tar.zst"
management_source="opiarch-management-source-$management_commit.tar.zst"
bash scripts/package-engineering-refresh.sh "$out/engineering" "" "$work/verified-opi-025" "$management_package"
(cd "$out/engineering"; sha256sum -c SHA256SUMS)
test -z "$(find "$out/engineering" -name 'opiarch-firmware*' -print -quit)"
mkdir "$out/testing"
cp -- "$out/engineering/"*.pkg.tar.zst "$out/testing/"
for section in boot hooks; do
    fetch "$section"
    while IFS=$'\t' read -r file sum; do
        unzip -p "$work/$section.zip" "$file" > "$out/testing/$file"
        printf '%s  %s\n' "$sum" "$out/testing/$file" | sha256sum -c -
    done < <(jq -er --arg section "$section" '.[$section].packages|to_entries[]|[.key,.value]|@tsv' "$inputs")
done
bash scripts/build-touch-update.sh "$out/compact" "$out/testing"
mkdir -p "$out/sources/"{opiarch,kernel,uboot,notices,third-party}
cp "$work/verified-opi-025/"*.src.tar.gz "$out/sources/third-party/"
cp "$work/verified-opi-025/SHA256SUMS" "$out/sources/third-party/accepted-inputs.sha256"
source_archive() {
    local commit=$1 name=$2
    git archive --format=tar --prefix="opiarch-$commit/" "$commit" | gzip -n > "$out/sources/opiarch/$name.tar.gz"
}
source_archive "$(git rev-parse HEAD)" official-main
cp "$work/management/$management_source" "$work/management/BUILDINFO" "$out/sources/opiarch/"
source_archive "$(jq -er .hooks.commit "$inputs")" kernel-hooks
source_archive "$(jq -er .kernel_source_commit "$inputs")" kernel-build
source_archive "$(jq -er .uboot_source.commit "$inputs")" uboot-build
source_archive "$(jq -er .boot.commit "$inputs")" uboot-packaging
for file in PKGBUILD config-built config-final config-original linux-7.3.8.tar.sign rockchip-pcie-fix.patch linux-opiarch.preset sources.sha256 makepkg.conf compiler.txt build-packages.txt input-provenance.json; do
    unzip -p "$work/boot.zip" "$file" > "$out/sources/kernel/$file"
    test -s "$out/sources/kernel/$file"
done
curl -fsSL --retry 2 --max-time 180 --proto '=https' --proto-redir '=https' \
    https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.3.8.tar.xz -o "$out/sources/kernel/linux-7.3.8.tar.xz"
(cd "$out/sources/kernel"; awk '$2=="linux-7.3.8.tar.xz"' sources.sha256 | sha256sum -c -)
bsdtar -xOf "$out/sources/kernel/linux-7.3.8.tar.xz" linux-7.3.8/COPYING > "$out/sources/notices/Linux-COPYING"
fetch uboot_source
for file in uboot-source.tar.gz uboot.config compiler.txt firmware-inputs.sha256 uboot-commit.txt rkbin-commit.txt opiarch-commit.txt; do
    unzip -p "$work/uboot_source.zip" "$file" > "$out/sources/uboot/$file"
    test -s "$out/sources/uboot/$file"
done
for file in rkbin-LICENSE.TXT uboot-Licenses-README; do
    unzip -p "$work/uboot_source.zip" "$file" > "$out/sources/notices/$file"
    bsdtar -xOf "$out/testing/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst" "usr/share/licenses/uboot-opiarch/$file" |
        cmp - "$out/sources/notices/$file"
done
cp LICENSE "$out/sources/notices/OpiArch-GPL-3.0.txt"
cp release/{official-alpha-inputs.json,alpha-source-notices.md} "$out/sources/"
git rev-parse HEAD > "$out/sources/git-commit.txt"
(
    cd "$out/sources"
    find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    sha256sum -c SHA256SUMS
)
tar -C "$out" -cf - sources | zstd -q -o "$out/opiarch-alpha.1-opiarch-sources.tar.zst"
(
    cd "$out/testing"
    sha256sum -- *.pkg.tar.zst > SHA256SUMS
    sha256sum -c SHA256SUMS
)
