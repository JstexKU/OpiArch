#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Only a mounted offline image; never the host root or a running container.
set -euo pipefail
root=$(realpath -e -- "$1")
[[ "$root" != / && -d "$root/etc" && -d "$root/usr" ]]
for path in .dockerenv run/.containerenv run/systemd/container; do
    parent=$(realpath -m -- "$root/$(dirname "$path")")
    [[ "$parent" == "$root" || "$parent" == "$root/"* ]]
    rm -f -- "$root/$path"
    [[ ! -e "$root/$path" && ! -L "$root/$path" ]]
done
