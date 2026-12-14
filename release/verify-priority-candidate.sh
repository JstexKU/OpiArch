#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Verify the already compiled candidates, without executing package code.
set -euo pipefail
export LC_ALL=C
name=$1
input=$(realpath -e "$2")
out=$(realpath -e "$3")
case "$name" in
  ghostscript) version=10.08.0-1.1; arch=aarch64 ;;
  ijs) version=0.35-7.1; arch=aarch64 ;;
  gsfonts) version=20200910-6.1; arch=any ;;
  libraw) version=0.22.3-1.1; arch=aarch64 ;;
  *) exit 2 ;;
esac
pkg="$input/$name-$version-$arch.pkg.tar.zst"
src="$input/$name-$version.src.tar.gz"
test -s "$pkg" && test -s "$src"
if [[ "$name" != ijs ]]; then
    (cd "$input"; sha256sum -c SHA256SUMS)
    jq -e '.build_passed and .metadata_check_passed and .notice_files_retained and (.release_approved == false)' "$input/STATUS.json"
fi
bsdtar -xOf "$pkg" .PKGINFO > "$out/PKGINFO"
bsdtar -xOf "$pkg" .BUILDINFO > "$out/BUILDINFO"
cmp "$out/PKGINFO" "$input/PKGINFO"
cmp "$out/BUILDINFO" "$input/BUILDINFO"
grep -Fx "pkgname = $name" "$out/PKGINFO"
grep -Fx "pkgver = $version" "$out/PKGINFO"
grep -Fx "arch = $arch" "$out/PKGINFO"
diff -u <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$input/original.PKGINFO" | sort) \
    <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$out/PKGINFO" | sort)
bsdtar -tf "$src" > "$out/source-files.txt"
mapfile -t recipes < <(grep -E '(^|/)PKGBUILD$' "$out/source-files.txt")
test "${#recipes[@]}" = 1
bsdtar -xOf "$src" "${recipes[0]}" > "$out/PKGBUILD"
cmp "$out/PKGBUILD" "$input/PKGBUILD"
recipe_hash=$(sha256sum "$out/PKGBUILD" | cut -d' ' -f1)
grep -Fx "pkgbuild_sha256sum = $recipe_hash" "$out/BUILDINFO"
bsdtar -tf "$pkg" > "$out/files.txt"
grep -E "^usr/share/licenses/$name/" "$out/files.txt"
if [[ "$name" == ijs ]]; then
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    bsdtar -xOf "$pkg" usr/lib/libijs-0.35.so > "$work/libijs.so"
    readelf -h "$work/libijs.so" | grep -E 'Machine:.*AArch64'
    readelf -d "$work/libijs.so" > "$out/elf-dynamic.txt"
    grep -E 'SONAME.*\[libijs-0[.]35[.]so\]' "$out/elf-dynamic.txt"
    for member in ijs.c ijs.h ijs_client.c ijs_client.h ijs_server.c ijs_server.h; do
        bsdtar -xOf "$pkg" "usr/share/licenses/ijs/$member.notice" > "$out/$member.notice"
        grep -F 'Permission is hereby granted' "$out/$member.notice"
    done
    grep -Fx usr/share/licenses/ijs/UPSTREAM-README "$out/files.txt"
else
    cp "$input/elf-dynamic.txt" "$out/elf-dynamic.txt"
fi
sha256sum "$pkg" "$src" > "$out/accepted-files.sha256"
jq -n --arg name "$name" --arg version "$version" \
    '{name:$name,version:$version,build_artifact_verified:true,recipe_matches_buildinfo:true,metadata_check_passed:true,runtime_integration_verified:false,source_review_complete:false,release_approved:false}' > "$out/STATUS.json"
cat "$out/STATUS.json"
