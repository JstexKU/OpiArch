#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Export the authenticated packaging root's sync metadata. Each image resolves
# against its own installed inventory and verifies every selected package.
set -euo pipefail
umask 022
test "${GITHUB_ACTIONS:-}" = true
test "$(uname -m)" = aarch64
cd "$(dirname "$0")/.."
dest="$PWD/kernel-input/sync"
mkdir "$dest"
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$dest,dst=/out" \
  opiarch-uboot-ready:ci bash -ec '
    for repo in core extra; do
        test -s "/var/lib/pacman/sync/$repo.db"
        install -m644 "/var/lib/pacman/sync/$repo.db" "/out/$repo.db"
    done
  '
