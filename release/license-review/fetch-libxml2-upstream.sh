#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Obtain actual upstream source and the published fix candidate without
# claiming the remaining advisories have been resolved.
set -euo pipefail
export LC_ALL=C
out=$(realpath -m "$1")
mkdir "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
repo=https://gitlab.gnome.org/GNOME/libxml2.git
base=96498992efa48d52b0e8b83058bd88dbdaf153c1
git init -q "$work/upstream"
git -C "$work/upstream" fetch --no-tags --depth=1 "$repo" refs/tags/v2.15.4:refs/tags/v2.15.4
test "$(git -C "$work/upstream" rev-parse 'v2.15.4^{}')" = "$base"
git -C "$work/upstream" archive --format=tar.gz --prefix=libxml2-2.15.4/ "$base" > "$out/libxml2-2.15.4-upstream.tar.gz"
printf '%s\n' "$base" > "$out/upstream-commit.txt"
status=MR_UNAVAILABLE
# Fetch the referenced MR head from upstream, not an arbitrary third-party patch.
# The merge base is required before extracting a candidate patch.
if timeout 180 git -C "$work/upstream" fetch --no-tags --depth=1000 "$repo" \
    refs/merge-requests/503/head:refs/heads/review-503 refs/tags/v2.15.4:refs/tags/v2.15.4; then
    head=$(git -C "$work/upstream" rev-parse refs/heads/review-503)
    printf '%s\n' "$head" > "$out/mr503-head.txt"
    if ancestor=$(git -C "$work/upstream" merge-base "$base" "$head"); then
        printf '%s\n' "$ancestor" > "$out/mr503-merge-base.txt"
        git -C "$work/upstream" diff --binary "$ancestor" "$head" > "$out/mr503-candidate.patch"
        if [[ -s "$out/mr503-candidate.patch" ]]; then
            git -C "$work/upstream" checkout --quiet --detach "$base"
            if git -C "$work/upstream" apply --check "$out/mr503-candidate.patch" > "$out/mr503-apply.log" 2>&1; then
                status=PATCH_APPLIES_REVIEW_AND_TEST_REQUIRED
            else
                status=PATCH_REQUIRES_REVIEWED_BACKPORT
            fi
        else
            status=EMPTY_DIFF_NO_FIX_PROVEN
        fi
    else
        status=NO_VERIFIED_MERGE_BASE
    fi
fi
jq -n --arg status "$status" \
    '{upstream_source_obtained:true,mr503_status:$status,security_fix_verified:false,release_approved:false}' > "$out/STATUS.json"
cat "$out/STATUS.json"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
