#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Run as the owner on the workstation holding the configured signing key.
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" != true
test "$#" = 2 || test "$#" = 3
bundle=$(realpath -e -- "$1")
fingerprint=${2^^}
[[ "$fingerprint" =~ ^([A-F0-9]{40}|[A-F0-9]{64})$ ]]
private=
if [[ $# = 3 ]]; then private=$(realpath -e -- "$3"); fi
cd "$bundle"
sha256sum -c SHA256SUMS
mapfile -t packages < <(python3 - <<'PY'
import json
from pathlib import Path
import re
r = json.loads(Path("build.json").read_text())
for name in ("opiarch-management", "opiarch-control-center", "opiarch-branding"):
    if name == "opiarch-branding" and name not in r["packages"]:
        continue
    filename = r["packages"][name]["filename"]
    if not re.fullmatch(name + r"-[a-zA-Z0-9_.+-]+-any\.pkg\.tar\.zst", filename):
        raise SystemExit("Invalid package filename")
    print(Path(filename).resolve())
PY
)
[[ "${#packages[@]}" == 2 || "${#packages[@]}" == 3 ]]
if [[ -n "$private" ]]; then
    python3 firmware/verify-ap6256-package.py "$private"
    packages+=("$private")
fi
for package in "${packages[@]}"; do
    test -f "$package"
    test ! -L "$package.sig"
    if [[ ! -e "$package.sig" ]]; then
        gpg --local-user "$fingerprint" --output "$package.sig" --detach-sign "$package"
    fi
    gpg --status-fd 1 --verify "$package.sig" "$package" | awk -v owner="$fingerprint" '
        $1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==owner || $NF==owner) { valid=1 }
        END { exit !valid }
    '
done
gpg --armor --export "$fingerprint" > owner-public.asc
test -s owner-public.asc
if [[ -n ${OPIARCH_SPI_ORIGINAL:-}${OPIARCH_SPI_IMAGE:-}${OPIARCH_SPI_EXPECTED:-} ]]; then
    python3 scripts/prepare-spi-release.py "${OPIARCH_SPI_ORIGINAL:?}" "${OPIARCH_SPI_IMAGE:?}" "$fingerprint"
fi
