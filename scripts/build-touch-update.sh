#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Public packages and migration tooling only. Signing is a separate owner action.
set -euo pipefail
[[ "$#" = 1 || "$#" = 2 ]]
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
out=$(realpath -m -- "$1")
test ! -e "$out"
mkdir -- "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp /etc/makepkg.conf "$work/makepkg.conf"
printf '\nPKGEXT=.pkg.tar.zst\n' >> "$work/makepkg.conf"
mkdir -p "$work/pacman-db/local"
printf '[options]\nArchitecture = auto\nSigLevel = Required TrustedOnly\n' > "$work/pacman.conf"
cat > "$work/pacman-query" <<'SH'
#!/usr/bin/env bash
exec /usr/bin/pacman --config "${0%/*}/pacman.conf" --dbpath "${0%/*}/pacman-db" "$@"
SH
chmod 700 "$work/pacman-query"
if [[ $# = 2 ]]; then
    inputs=$(realpath -e -- "$2")
    for name in opiarch-management opiarch-control-center opiarch-branding; do
        if [[ "$name" == opiarch-branding ]] && ! compgen -G "$inputs/$name-*.pkg.tar.zst" >/dev/null; then
            continue
        fi
        packages=("$inputs/$name"-*.pkg.tar.zst)
        test "${#packages[@]}" = 1 && test -f "${packages[0]}"
        cp -- "${packages[0]}" "$out/"
    done
else
    PACMAN="$work/pacman-query" bash "$repo/scripts/package-management.sh" build "$out" "$work/makepkg.conf"
fi
for path in scripts/prepare-spi-release.py scripts/migrate-management.py scripts/sign-touch-update.sh \
    packaging/management-alpha-overlays.json firmware/confirmed.sha256 \
    firmware/build-ap6256-package.sh firmware/prepare-local-package.py firmware/verify-ap6256-package.py \
    docs/opi-033.md docs/opi-033.ru.md docs/spi-alpha.md docs/spi-alpha.ru.md docs/opi-032-final.ru.md docs/touch-update.md docs/touch-update.ru.md docs/installation.md docs/installation.ru.md \
    docs/backup.md docs/backup.ru.md docs/alpha-acceptance.md docs/alpha-acceptance.ru.md \
    installer/alpha-freeze.json release/alpha-catalog.json release/alpha-inputs.json \
    installer/backup-recovery.py installer/migrate-offline-image.sh installer/copy-system.py \
    installer/migration-target.py installer/image-layout.py bootloader/opiarch-boot.py \
    desktop/management/__init__.py desktop/management/backup.py desktop/management/core.py \
    desktop/management/packages.py desktop/management/snapshots.py; do
    install -Dm644 "$repo/$path" "$out/$path"
done
(
    cd "$out"
    python3 - "$(git -C "$repo" rev-parse HEAD)" <<'PY'
import hashlib
import json
from pathlib import Path
import subprocess
import sys

packages = {}
for path in sorted(Path(".").glob("*.pkg.tar.zst")):
    raw = subprocess.check_output(["bsdtar", "-xOf", str(path), ".PKGINFO"], text=True)
    metadata = dict(line.split(" = ", 1) for line in raw.splitlines() if " = " in line)
    name, version = metadata["pkgname"], metadata["pkgver"]
    if name in packages or metadata["arch"] != "any" or path.name != f"{name}-{version}-any.pkg.tar.zst":
        raise SystemExit("Unexpected package")
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    packages[name] = {"version": version, "filename": path.name, "arch": metadata["arch"], "sha256": checksum,
                      "depends": sorted(line.split(" = ", 1)[1] for line in raw.splitlines()
                                        if line.startswith("depend = "))}
required = {"opiarch-management", "opiarch-control-center"}
if not required <= packages.keys() <= required | {"opiarch-branding"}:
    raise SystemExit("Unexpected public package set")
Path("build.json").write_text(json.dumps({"schema": 1, "source_commit": sys.argv[1],
                                         "packages": packages}, indent=2) + "\n")
PY
    find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    sha256sum -c SHA256SUMS
    cat SHA256SUMS
)
