#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test "$#" = 1 || { echo "Usage: $0 /path/to/OPIARCH_BOOT" >&2; exit 2; }
boot=$(realpath -e -- "$1")
test -f "$boot/extlinux/extlinux.conf" || { echo "Expected an OpiArch boot partition." >&2; exit 2; }
destination="$boot/opiarch-bootstrap.hash"
for file in "$destination" "$boot/opiarch-bootstrap.allow-shared"; do
    if [[ -e "$file" || -L "$file" ]]; then
        echo "An existing bootstrap file must be reviewed first." >&2
        exit 2
    fi
done
command -v openssl >/dev/null
IFS= read -r -s -p 'Temporary SSH password (at least 12 characters): ' password </dev/tty
printf '\n' >&2
IFS= read -r -s -p 'Repeat password: ' repeated </dev/tty
printf '\n' >&2
[[ ${#password} -ge 12 && "$password" == "$repeated" ]] || { echo "Passwords must match and be at least 12 characters." >&2; exit 2; }
umask 077
temporary=$(mktemp "$boot/.opiarch-bootstrap.XXXXXX")
trap 'rm -f -- "$temporary"' EXIT
printf '%s\n' "$password" | openssl passwd -6 -stdin > "$temporary"
unset password repeated
grep -Eq '^\$6\$[^[:space:]]+$' "$temporary"
mv --no-clobber -- "$temporary" "$destination"
test ! -e "$temporary"
echo "Bootstrap hash written. Eject the card, boot OpiArch and connect over your trusted LAN."
