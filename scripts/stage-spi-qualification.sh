#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Workstation-only transport. Board-side runnable code is verified again in root tmpfs.
set -euo pipefail
[[ $# == 5 ]] || {
    echo 'Usage: stage-spi-qualification.sh LOCAL_TOOLS PUBLIC_MANIFEST_SHA COMMIT ORIGINAL_SPI USER@BOARD' >&2
    exit 2
}
tools=$(realpath -- "$1")
manifest=$2 commit=$3 original=$4 host=$5
[[ $manifest =~ ^[0-9a-f]{64}$ && $commit =~ ^[0-9a-f]{40}$ &&
   $host =~ ^[a-zA-Z0-9_.-]+@[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]
printf '%s  %s\n' "$manifest" "$tools/SHA256SUMS" | sha256sum --strict --check --status -
(cd "$tools"; sha256sum --strict --check --status SHA256SUMS)
[[ $(cat "$tools/git-commit.txt") == "$commit" && -f $original && ! -L $original ]]
[[ $(stat -c '%u %a %s' -- "$original") == "$UID 600 16777216" ]]
stage=$(ssh -- "$host" 'set -eu; d=/run/user/$(id -u); [ "$(findmnt -rn -T "$d" -o FSTYPE,TARGET)" = "tmpfs $d" ]; umask 077; mktemp -d "$d/opiarch-spi.XXXXXX"')
[[ $stage =~ ^/run/user/[0-9]+/opiarch-spi\.[A-Za-z0-9]+$ ]]
scp -- "$tools/SHA256SUMS" "$tools/git-commit.txt" \
    "$tools/bootloader/opiarch-boot.py" "$tools/bootloader/opiarch-spi-evidence.py" \
    "$tools/bootloader/opiarch-spi-readonly-qualification.sh" "$host:$stage/"
sha256sum < "$original" | cut -d ' ' -f1 | ssh -- "$host" "umask 077; cat > '$stage/original.sha256'"
printf 'stage=%s\n' "$stage"
