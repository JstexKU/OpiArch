#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
variant=$1
archive=$2
dest=$3
read -r digest commit < <(jq -er --arg variant "$variant" \
    '[.variants[$variant].zip_sha256,.commit] | @tsv' installer/engineering-refresh-inputs.json)
printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
mkdir "$dest"
unzip -q "$archive" -d "$dest"
(cd "$dest"; sha256sum -c SHA256SUMS)
test "$(cat "$dest/git-commit.txt")" = "$commit"
