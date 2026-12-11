#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Reuse a validated kernel artifact; repackage only the unchanged U-Boot binaries.
set -euo pipefail
umask 022
test "${GITHUB_ACTIONS:-}" = true
test "${GITHUB_REPOSITORY:-}" = JstexKU/OpiArch
test "$(uname -m)" = aarch64
cd "$(dirname "$0")/.."
build=56cd3d7786c5356ae1e47af9f667f7299444bff5
validated=653d148bed09034b14d8234b1fe4ea4422c91fdc
run=48701645457
kernel_id=16481127999
kernel_digest=4b4c47608eb1292b2ee55b7cd019c78a36f285f30a5f2473daf44db53e5a11e1
uboot_id=16177464299
uboot_digest=da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5
head=$(git rev-parse HEAD)
git merge-base --is-ancestor "$build" "$head"
git merge-base --is-ancestor "$validated" "$head"
git diff --exit-code "$build" "$head" -- kernel
git show "$build:scripts/build-kernel-arm64.sh" |
  sed 's/uboot-opiarch-2026\.01-2-aarch64\.pkg\.tar\.zst/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst/g' |
  cmp - scripts/build-kernel-arm64.sh
gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run" |
  jq -e --arg sha "$validated" '.conclusion == "success" and .event == "workflow_dispatch" and .head_sha == $sha and .path == ".github/workflows/kernel-arm64.yml"'
fetch() {
    local id=$1 digest=$2 dest=$3 zip
    zip=$(mktemp)
    gh api "repos/$GITHUB_REPOSITORY/actions/artifacts/$id/zip" > "$zip"
    printf '%s  %s\n' "$digest" "$zip" | sha256sum -c -
    mkdir "$dest"
    unzip -q "$zip" -d "$dest"
    rm "$zip"
    (cd "$dest"; sha256sum -c SHA256SUMS)
}
fetch "$kernel_id" "$kernel_digest" kernel-input
test "$(cat kernel-input/git-commit.txt)" = "$build"
test "$(cat kernel-input/validation-commit.txt)" = "$validated"
test "$(cat kernel-input/kernelrelease.txt)" = 7.3.8-opiarch-pciefix
grep -Fx CONFIG_NVMEM_ROCKCHIP_OTP=m kernel-input/config-built
test -s kernel-input/Module.symvers
test -s kernel-input/prepared-kbuild.tar.zst
grep -F '7.3.8-opiarch-pciefix ' kernel-input/kbuild-smoke.txt
kernel=kernel-input/linux-opiarch-7.3.8-2-aarch64.pkg.tar.zst
kernel_sha=$(sha256sum "$kernel" | cut -d' ' -f1)
python3 tests/check_kernel_package.py --otp "$kernel"
cp kernel-input/SHA256SUMS kernel-input/prior-kernel-SHA256SUMS
cp kernel-input/validation-commit.txt kernel-input/prior-validation-commit.txt
# The previous tools package is deliberately not reused.
test -f kernel-input/uboot-opiarch-2026.01-2-aarch64.pkg.tar.zst
rm kernel-input/uboot-opiarch-2026.01-2-aarch64.pkg.tar.zst
fetch "$uboot_id" "$uboot_digest" uboot-input
bash scripts/package-uboot.sh
(cd uboot-package; sha256sum -c SHA256SUMS)
test "$(cat uboot-package/package-build-commit.txt)" = "$head"
cp uboot-package/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst kernel-input/
cp uboot-package/package-build-commit.txt kernel-input/uboot-package-build-commit.txt
printf 'artifact_id=%s\nzip_sha256=%s\n' "$uboot_id" "$uboot_digest" > kernel-input/uboot-input-provenance.txt
bash scripts/fetch-image-console-inputs.sh
bash scripts/package-branding.sh
printf '%s\n' "$head" > kernel-input/validation-commit.txt
jq -n --arg run "$run" --arg id "$kernel_id" --arg zip "$kernel_digest" \
  --arg build "$build" --arg previous "$validated" --arg current "$head" \
  --arg kernel_sha "$kernel_sha" --arg uid "$uboot_id" --arg uzip "$uboot_digest" \
  '{kernel:{run_id:$run,artifact_id:$id,zip_sha256:$zip,build_sha:$build,prior_validation_sha:$previous,package_sha256:$kernel_sha},uboot:{artifact_id:$uid,zip_sha256:$uzip,package_build_sha:$current},validation_sha:$current,signed_input_resolution:"sync/"}' \
  > kernel-input/input-provenance.json
test "$(sha256sum "$kernel" | cut -d' ' -f1)" = "$kernel_sha"
(cd kernel-input; find . -type f ! -path ./SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "PASS: original kernel bytes, re-packaged U-Boot bytes, checksum-bound sync metadata for signed inputs"
