#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# CI-only staging transaction. No new SD image or physical target is created.
set -euo pipefail
export LC_ALL=C
test "${GITHUB_ACTIONS:-}" = true
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test "$#" = 1
variant=$1
case "$variant" in base|touch) ;; *) exit 2 ;; esac
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
# The private mount namespace limits the temporary bind mount and source loops.
if [[ "${OPIARCH_STAGE_NAMESPACE:-}" != yes ]]; then
    exec unshare --mount --propagation private env OPIARCH_STAGE_NAMESPACE=yes bash "$repo/installer/check-alpha-stage.sh" "$variant"
fi
work=$(mktemp -d)
root="$work/root"
output="$repo/stage-output"
mkdir "$root" "$output"
cleanup() {
    local rc=$?
    trap - EXIT
    if mountpoint -q "$root"; then umount "$root" || rc=1; fi
    if ! findmnt -rn -o TARGET | grep -q "^$work/"; then
        rm -rf -- "$work"
    else
        rc=1
    fi
    exit "$rc"
}
trap cleanup EXIT
mount --bind "$root" "$root"
OPIARCH_STAGE_ONLY=true OPIARCH_IMAGE_VISIBILITY=public OPIARCH_OFFICIAL_ALPHA=true \
    bash installer/stage-engineering-root.sh "$variant" "$work" "$output"
# Record the final staged package and notice inventory, not the old image list.
python3 - "$root" "$output" "$variant" <<'PY'
import json
from pathlib import Path
import runpy
import sys
root, out = map(Path, sys.argv[1:3])
variant = sys.argv[3]
audit = runpy.run_path("security/audit-image.py")
packages = audit["packages"](root)
expected = dict(line.split() for line in (out / "packages.txt").read_text().splitlines())
assert {p["name"]: p["version"] for p in packages} == expected
notices = root / "usr/share/licenses"
directories = sorted(p.name for p in notices.iterdir() if p.is_dir())
rows = []
for p in packages:
    rows.append({**p, "notice_directories": sorted(set(directories) & {p["name"], p["base"]}),
                 "source_review": "pending", "notice_review": "pending"})
(out / "source-review-inventory.json").write_text(json.dumps({
    "variant": variant, "package_count": len(rows), "packages": rows,
    "license_directories": directories, "release_approved": False,
    "note": "Exact staged inventory; metadata and notice-directory presence do not establish corresponding-source closure."
}, indent=2) + "\n")
PY
test ! -e "$work/opiarch-$variant-aarch64.img"
(cd "$output"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "PASS: isolated Alpha package transaction; no final image built"
