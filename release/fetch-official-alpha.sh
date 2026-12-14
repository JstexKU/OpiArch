#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Read from a verified successful official build. Used by manual acceptance jobs.
set -euo pipefail
test "$#" = 3
run=$1
asset=$2
out=$(realpath -m "$3")
repo=JstexKU/OpiArch
[[ "$run" =~ ^[1-9][0-9]*$ ]]
case "$asset" in base|touch|testing) ;; *) exit 2;; esac
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
sha=$(gh api "repos/$repo/actions/runs/$run" | jq -er '
    select(.path == ".github/workflows/official-alpha.yml" and .head_branch == "main" and
           .status == "completed" and .conclusion == "success") | .head_sha')
[[ "$sha" =~ ^[a-f0-9]{40}$ ]]
gh api "repos/$repo/actions/runs/$run/artifacts?per_page=100" > "$work/artifacts.json"
fetch() {
    local name=$1 file=$2 id digest
    read -r id digest < <(jq -er --arg name "$name" '
        [.artifacts[] | select(.name == $name and (.expired | not))] |
        if length == 1 then .[0] | [.id, (.digest | sub("^sha256:"; ""))] | @tsv
        else error("Expected one official artifact") end' "$work/artifacts.json")
    [[ "$id" =~ ^[1-9][0-9]*$ && "$digest" =~ ^[a-f0-9]{64}$ ]]
    gh api "repos/$repo/actions/artifacts/$id/zip" > "$file"
    printf '%s  %s\n' "$digest" "$file" | sha256sum -c - >&2
    printf '%s %s\n' "$id" "$digest"
}
fetch "opiarch-alpha-release-kit-$sha" "$work/kit.zip"
unzip -p "$work/kit.zip" release-inputs.json > "$work/release-inputs.json"
jq -e --arg sha "$sha" --arg run "$run" '
    .target_branch == "main" and .accepted_candidate == {commit:$sha,run:($run|tonumber)}' "$work/release-inputs.json"
mkdir -- "$out"
if [[ "$asset" == testing ]]; then
    name="opiarch-alpha-testing-1-$sha"
else
    name="opiarch-$asset-alpha-$sha"
fi
read -r id digest < <(fetch "$name" "$out/$asset.zip")
jq -e --arg asset "$asset" --arg id "$id" --arg hash "$digest" '
    (if $asset == "testing" then .testing else (.images[] | select(.variant == $asset)) end) |
    (.artifact_id|tostring) == $id and .zip_sha256 == $hash' "$work/release-inputs.json"
cp "$work/release-inputs.json" "$out/"
if [[ "$asset" == testing ]]; then
    unzip -p "$work/kit.zip" catalog.json > "$out/catalog.json"
fi
