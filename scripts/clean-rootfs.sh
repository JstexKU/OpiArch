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
# Some inputs contain an empty root SSH directory. A populated directory or
# symlink is a bad input and must remain visible to the caller.
ssh="$root/root/.ssh"
if [[ -e "$ssh" || -L "$ssh" ]]; then
    [[ -d "$ssh" && ! -L "$ssh" && "$(realpath -e -- "$root/root")" == "$root/root" ]]
    rmdir -- "$ssh"
fi
