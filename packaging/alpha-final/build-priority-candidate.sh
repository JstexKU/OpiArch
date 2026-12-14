#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Rebuild only the selected package from verified, archived source materials.
# Candidates remain outside official image inputs and production signing.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test "$#" = 4
component=$1
inputs=$(realpath -e "$2")
prior=$(realpath -e "$3")
out=$(realpath -e "$4")
case "$component" in
    ghostscript) version=10.08.0; rel=1; arch=aarch64; sourcehash=d4f2e19d432c0e882197ef64e382120d547a537e284121b32ebde6a24467cce1; recipehash=3173ab1c37658ab735c4fa6f5da1c59de6787e24ffcf4fd5822c4352bfbc969f ;;
    ijs) version=0.35; rel=7; arch=aarch64; sourcehash=6c82f149f5d8a65af0b7a40cce34817a72c28961662a6b372522f869d3bd50fe; recipehash=0bc816a340e3735dff5cd5d9494e810fcb21a7e32c74164bbb98b75f62d4f820 ;;
    gsfonts) version=20200910; rel=6; arch=any; sourcehash=ca87865ed32f602e69bdc63501c0d4f89c8ab1390268dab63291d52b3431e27a; recipehash=5884c44ae00184ec2002ed6d08f14e0c8b7bfc50d1e6782277d064f31bdf62a3 ;;
    libraw) version=0.22.3; rel=1; arch=aarch64; sourcehash=e0682a473548648bc5b25478db36114756a69d0768220f742ede6d6febcc74ff; recipehash=c0b9fa737a9de262a36da685599880e5a3df2d2f6b6bba37fa37c63e03f450a1 ;;
    *) exit 2 ;;
esac
sourceball="$inputs/$component/$component-$version-$rel.src.tar.gz"
printf '%s  %s\n' "$sourcehash" "$sourceball" | sha256sum -c -
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
chmod 755 "$work"
bsdtar -xf "$sourceball" -C "$work"
cd "$work/$component"
printf '%s  PKGBUILD\n' "$recipehash" | sha256sum -c -
cp PKGBUILD "$out/PKGBUILD.arch"
cp "$prior/$component/PKGINFO.txt" "$out/original.PKGINFO"
if [[ "$component" == libraw ]]; then
    test "$(git --git-dir=LibRaw rev-parse '0.22.3^{}')" = cf02d66eb5c19d4e46df7aee0582e47a4918509a
fi
python3 - "$component" "$rel" <<'PY'
import pathlib
import re
import sys
name, rel = sys.argv[1:]
path = pathlib.Path("PKGBUILD")
text = path.read_text()
text, n = re.subn(r"(?m)^pkgrel=" + re.escape(rel) + r"$", "pkgrel=" + rel + ".1", text)
assert n == 1
if name != "gsfonts":
    text, n = re.subn(r"(?m)^arch=\((?:'x86_64'|x86_64)\)$", "arch=(aarch64)", text)
    assert n == 1
# Preserve actual upstream notices. Do not invent or replace license terms.
extra = {
    "ghostscript": r'''  install -Dm644 doc/COPYING "$pkgdir/usr/share/licenses/$pkgname/AGPL-COPYING"
  install -Dm644 DroidSansFallback.NOTICE "$pkgdir/usr/share/licenses/$pkgname/DroidSansFallback.NOTICE"''',
    "ijs": r'''  install -Dm644 README "$pkgdir/usr/share/licenses/$pkgname/UPSTREAM-README"
  for notice in ijs.c ijs.h ijs_client.c ijs_client.h ijs_server.c ijs_server.h; do
    test -f "$notice"
    sed -n '1,/^\*\*\//p' "$notice" > "$pkgdir/usr/share/licenses/$pkgname/$notice.notice"
    grep -F 'Permission is hereby granted' "$pkgdir/usr/share/licenses/$pkgname/$notice.notice"
  done''',
    "gsfonts": r'''  install -Dm644 COPYING "$pkgdir/usr/share/licenses/$pkgname/COPYING"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"''',
    "libraw": r'''  install -Dm644 COPYRIGHT "$pkgdir/usr/share/licenses/$pkgname/COPYRIGHT"
  install -Dm644 LICENSE.CDDL "$pkgdir/usr/share/licenses/$pkgname/LICENSE.CDDL"
  install -Dm644 LICENSE.LGPL "$pkgdir/usr/share/licenses/$pkgname/LICENSE.LGPL"''',
}[name]
# Existing recipe has a single trailing package() function.
assert re.search(r"\npackage\(\) \{", text)
assert text.rstrip().endswith("}")
text = text.rstrip()[:-1] + "\n" + extra + "\n}\n"
path.write_text(text)
PY
cp PKGBUILD "$out/PKGBUILD"
chown -R builder:builder "$work/$component" "$out"
runuser -u builder -- makepkg --printsrcinfo > "$out/SRCINFO"
awk '$1 ~ /^(depends|makedepends|checkdepends)(_(aarch64))?$/ && $2=="=" && NF>=3 {print $3}' "$out/SRCINFO" | sort -u > "$out/build-dependencies.txt"
mapfile -t dependencies < "$out/build-dependencies.txt"
if (( ${#dependencies[@]} )); then
    pacman -S --disable-sandbox-filesystem --noconfirm --needed "${dependencies[@]}"
fi
# All source files are already present in this verified sourceball.
# VCS sources must use the archived revision, not a fresh tag fetch.
runuser -u builder -- env SRCDEST="$PWD" PKGDEST="$out" SRCPKGDEST="$out" \
    makepkg --holdver --cleanbuild --noconfirm
runuser -u builder -- env SRCDEST="$PWD" PKGDEST="$out" SRCPKGDEST="$out" \
    makepkg --holdver --allsource --noconfirm
package="$out/$component-$version-$rel.1-$arch.pkg.tar.zst"
test -s "$package"
test -s "$out/$component-$version-$rel.1.src.tar.gz"
bsdtar -xOf "$package" .PKGINFO > "$out/PKGINFO"
bsdtar -xOf "$package" .BUILDINFO > "$out/BUILDINFO"
bsdtar -tf "$package" > "$out/files.txt"
grep -Fx "pkgname = $component" "$out/PKGINFO"
grep -Fx "pkgver = $version-$rel.1" "$out/PKGINFO"
grep -Fx "arch = $arch" "$out/PKGINFO"
diff -u <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$out/original.PKGINFO" | sort) \
    <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$out/PKGINFO" | sort)
grep -E "^usr/share/licenses/$component/" "$out/files.txt"
# Validate all packaged ELF objects without installing the candidate.
mkdir "$work/payload"
bsdtar -xf "$package" -C "$work/payload"
: > "$out/elf-dynamic.txt"
while IFS= read -r -d '' file; do
    if readelf -h "$file" > "$work/header" 2>/dev/null; then
        test "$arch" = aarch64
        grep -q 'Machine:.*AArch64' "$work/header"
        printf '%s\n' "${file#"$work/payload/"}" >> "$out/elf-dynamic.txt"
        readelf -d "$file" >> "$out/elf-dynamic.txt"
    fi
done < <(find "$work/payload/usr" -type f -print0)
case "$component" in
    ghostscript) grep -Eq 'SONAME.*\[libgs[.]so[.]' "$out/elf-dynamic.txt"; test -x "$work/payload/usr/bin/gs" ;;
    ijs) grep -Eq 'SONAME.*\[libijs-0[.]35[.]so\]' "$out/elf-dynamic.txt" ;;
    libraw) grep -Eq 'SONAME.*\[libraw[.]so[.]' "$out/elf-dynamic.txt"; grep -Eq 'SONAME.*\[libraw_r[.]so[.]' "$out/elf-dynamic.txt" ;;
    gsfonts) grep -Eq '^usr/share/fonts/gsfonts/.*[.]otf$' "$out/files.txt" ;;
esac
jq -n --arg name "$component" --arg version "$version-$rel.1" --arg source "$sourcehash" \
    '{name:$name,version:$version,archived_source_sha256:$source,build_passed:true,metadata_check_passed:true,notice_files_retained:true,source_review_complete:false,runtime_integration_verified:false,release_approved:false}' > "$out/STATUS.json"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
