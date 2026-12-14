#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Candidate build only. Do not publish or consume this binary in images.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
inputs=$(realpath -e "$1")
out=$(realpath -e "$2")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
chmod 755 "$work"
base=96498992efa48d52b0e8b83058bd88dbdaf153c1
mr=856a4c9c400540cb03aab8edfd5881090a0e700c
origin=https://gitlab.gnome.org/GNOME/libxml2.git
git init -q "$work/upstream"
# A shallow merge-base failure is not evidence of unrelated histories.
git -C "$work/upstream" fetch --no-tags "$origin" \
    refs/tags/v2.15.4:refs/tags/v2.15.4 refs/merge-requests/503/head:refs/heads/review-503
test "$(git -C "$work/upstream" rev-parse 'v2.15.4^{}')" = "$base"
test "$(git -C "$work/upstream" rev-parse refs/heads/review-503)" = "$mr"
test "$(git -C "$work/upstream" rev-parse --is-shallow-repository)" = false
# MR 503 is one reader-cleanup commit on a divergent upstream branch.
# Do not include unrelated changes inherited from the MR target branch.
parent=$(git -C "$work/upstream" rev-parse "$mr^")
test "$(git -C "$work/upstream" rev-list --parents -n 1 "$mr" | wc -w)" = 2
printf '%s\n' "$base" > "$out/upstream-commit.txt"
printf '%s\n' "$mr" > "$out/mr503-head.txt"
printf '%s\n' "$parent" > "$out/mr503-parent.txt"
git -C "$work/upstream" show --no-patch --format=fuller "$mr" > "$out/mr503-commits.txt"
grep -F 'xmlreader: Free per-document state when reusing a reader' "$out/mr503-commits.txt"
grep -F 'issues/1163' "$out/mr503-commits.txt"
git -C "$work/upstream" diff --stat "$parent" "$mr" > "$out/mr503-stat.txt"
git -C "$work/upstream" diff --binary "$parent" "$mr" > "$out/mr503-original.patch"
test -s "$out/mr503-original.patch"
git -C "$work/upstream" checkout -q --detach "$base"
# A clean three-way application is acceptable; unresolved conflicts stop CI.
git -C "$work/upstream" -c user.name=OpiArch -c user.email=engineering@example.invalid \
    cherry-pick --no-commit "$mr"
git -C "$work/upstream" diff --cached --check
git -C "$work/upstream" diff --cached --binary "$base" > "$out/mr503-candidate.patch"
test -s "$out/mr503-candidate.patch"
git -C "$work/upstream" diff --cached --name-only "$base" > "$out/backport-files.txt"
git -C "$work/upstream" diff --name-only "$parent" "$mr" > "$out/original-files.txt"
diff -u "$out/original-files.txt" "$out/backport-files.txt"
git -C "$work/upstream" reset --hard "$base"
git -C "$work/upstream" apply --check "$out/mr503-candidate.patch"
# Start a new package from the pinned Arch recipe, not from an unverified
# reconstructed historical ARM recipe.
mkdir "$work/recipe"
bsdtar -xf "$inputs/libxml2/recipe.tar.gz" -C "$work/recipe"
cd "$work/recipe"
printf '%s  %s\n' 3ec00c93e14e38db74e1ff21e173afb7214c5f7b6454b84bd57582b60f6aac2f PKGBUILD | sha256sum -c -
cp PKGBUILD "$out/PKGBUILD.arch"
cp "$out/mr503-candidate.patch" .
python3 - <<'PY'
from pathlib import Path
import hashlib
p = Path("PKGBUILD")
text = p.read_text()
for old, new in [
    ("pkgrel=1\n", "pkgrel=1.1\n"),
    ("arch=(x86_64)", "arch=(aarch64)"),
    ("  cd libxml2\n\n  # Use xmlconf", "  cd libxml2\n  git apply --check ../mr503-candidate.patch\n  git apply ../mr503-candidate.patch\n\n  # Use xmlconf"),
]:
    if text.count(old) != 1:
        raise SystemExit("Unexpected recipe: " + old)
    text = text.replace(old, new)
digest = hashlib.blake2b(Path("mr503-candidate.patch").read_bytes()).hexdigest()
text += "\nsource+=(mr503-candidate.patch)\nb2sums+=('" + digest + "')\n"
p.write_text(text)
PY
cp PKGBUILD "$out/PKGBUILD"
chown -R builder:builder "$work/recipe" "$out"
runuser -u builder -- makepkg --printsrcinfo > "$out/SRCINFO"
# SRCINFO may contain empty array declarations; never forward empty arguments.
awk '$1 ~ /^(depends|makedepends|checkdepends)(_(aarch64))?$/ && $2 == "=" && NF >= 3 && length($3) {print $3}' "$out/SRCINFO" \
    | sort -u | sed '/^libicuuc[.]so$/d' > "$out/build-dependencies.txt"
mapfile -t dependencies < "$out/build-dependencies.txt"
test "${#dependencies[@]}" -gt 0
printf 'Build dependency: %s\n' "${dependencies[@]}"
pacman -S --disable-sandbox-filesystem --noconfirm --needed "${dependencies[@]}"
# Retrieve only fingerprints explicitly pinned in the upstream recipe.
awk '$1 == "validpgpkeys" && $2 == "=" && NF == 3 {print $3}' "$out/SRCINFO" | sort -u > "$out/source-key-fingerprints.txt"
while IFS= read -r key; do
    [[ "$key" =~ ^[a-fA-F0-9]{40}$ ]]
    runuser -u builder -- gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
done < "$out/source-key-fingerprints.txt"
# Preserve the upstream recipe's existing integrity checks and check() function.
runuser -u builder -- env PKGDEST="$out" SRCPKGDEST="$out" makepkg --cleanbuild --noconfirm
runuser -u builder -- env PKGDEST="$out" SRCPKGDEST="$out" makepkg --allsource --noconfirm
package="$out/libxml2-2.15.4-1.1-aarch64.pkg.tar.zst"
bsdtar -xOf "$package" .PKGINFO > "$out/PKGINFO"
bsdtar -xOf "$package" .BUILDINFO > "$out/BUILDINFO"
bsdtar -tf "$package" > "$out/files.txt"
grep -Fx 'provides = libxml2.so=16-64' "$out/PKGINFO"
grep -Fx 'arch = aarch64' "$out/PKGINFO"
grep -Fx 'pkgver = 2.15.4-1.1' "$out/PKGINFO"
# Reject dependency drift, including an incompatible ICU SONAME.
diff -u <(grep -E '^(depend|provides|optdepend) = ' "$inputs/libxml2/PKGINFO.txt" | sort) \
    <(grep -E '^(depend|provides|optdepend) = ' "$out/PKGINFO" | sort)
grep -E '^usr/lib/python[^/]*/site-packages/.*libxml2' "$out/files.txt"
mkdir "$work/payload"
bsdtar -xf "$package" -C "$work/payload"
readelf -d "$work/payload/usr/lib/libxml2.so.16" > "$out/elf-dynamic.txt"
grep -E 'SONAME.*\[libxml2[.]so[.]16\]' "$out/elf-dynamic.txt"
jq -n --arg base "$base" --arg mr "$mr" \
    '{base:$base,mr503_head:$mr,upstream_tests_passed:true,abi_checks_passed:true,security_fix_verified:false,release_approved:false}' > "$out/STATUS.json"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
