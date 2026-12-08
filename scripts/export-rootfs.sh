#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
container="$1"
output="$2"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
docker export "$container" > "$work/rootfs.tar"
tar -tf "$work/rootfs.tar" > "$work/entries"
mapfile -t markers < <(grep -E '^(\./)?(\.dockerenv|run/\.containerenv|run/systemd/container)$' "$work/entries" || true)
if (("${#markers[@]}")); then
    tar --delete -f "$work/rootfs.tar" -- "${markers[@]}"
fi
tar -tf "$work/rootfs.tar" > "$work/entries"
if grep -E '^(\./)?(\.dockerenv|run/\.containerenv|run/systemd/container)$' "$work/entries"; then
    echo "Container marker leaked into rootfs" >&2
    exit 1
fi
zstd -T2 -6 "$work/rootfs.tar" -o "$output"
