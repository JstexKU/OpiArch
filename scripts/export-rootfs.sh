#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
container="$1"
output="$2"
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
echo "Exporting Docker rootfs through PAX-preserving filter"
docker export "$container" | python3 "$repo/scripts/filter-rootfs-tar.py" > "$work/rootfs.tar"
echo "Checking cleaned TAR structure"
tar -tf "$work/rootfs.tar" > "$work/entries"
if grep -E '^(\./)*(\.dockerenv|run/\.containerenv|run/systemd/container)/?$' "$work/entries"; then
    echo "Container marker leaked into rootfs" >&2
    exit 1
fi
zstd -T2 -6 "$work/rootfs.tar" -o "$output"
