#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Reuse the accepted native ARM64 package, without rebuilding it.
set -euo pipefail
export LC_ALL=C
test "$#" = 1
out=$(realpath -m "$1")
test ! -e "$out"
mkdir "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
inputs=release/official-alpha-inputs.json
read -r id run commit digest < <(jq -er '.management|[.artifact,.run,.commit,.zip_sha256]|@tsv' "$inputs")
gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id" |
    jq -e --arg digest "sha256:$digest" --arg commit "$commit" --arg run "$run" \
    '.digest == $digest and (.workflow_run.id|tostring) == $run and .workflow_run.head_sha == $commit and (.expired|not)'
gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id/zip" > "$work/management.zip"
printf '%s  %s\n' "$digest" "$work/management.zip" | sha256sum -c -
management_commit=$(jq -er .management.commit "$inputs")
# The accepted Management binary may be reused only with identical payload sources.
git diff --exit-code "$management_commit" HEAD -- desktop config profiles docs branding \
    packaging/opiarch-management installer/backup-recovery.py installer/migrate-offline-image.sh \
    installer/copy-system.py installer/migration-target.py installer/image-layout.py installer/rebuild-migrated-initramfs.sh
while IFS=$'\t' read -r file sum; do
    unzip -p "$work/management.zip" "$file" > "$out/$file"
    printf '%s  %s\n' "$sum" "$out/$file" | sha256sum -c -
done < <(jq -er '.management.packages|to_entries[]|[.key,.value]|@tsv' "$inputs")
management_package="$out/opiarch-management-0.1.0-17-any.pkg.tar.zst"
management_source="opiarch-management-source-$management_commit.tar.zst"
unzip -p "$work/management.zip" "$management_source" > "$out/$management_source"
printf '%s  %s\n' "$(jq -er .management.source_sha256 "$inputs")" "$out/$management_source" | sha256sum -c -
bsdtar -xOf "$management_package" .BUILDINFO > "$out/BUILDINFO"
grep -Eq '^installed = pacman-.+-aarch64$' "$out/BUILDINFO"
grep -Eq '^installed = fakeroot-.+-aarch64$' "$out/BUILDINFO"
for file in migration-target.py image-layout.py migrate-offline-image.sh rebuild-migrated-initramfs.sh; do
    bsdtar -xOf "$management_package" "usr/lib/opiarch/installer/$file" | cmp - "installer/$file"
done
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
