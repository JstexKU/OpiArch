#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Native ARM64 replacement candidate only, not a release or image mutation.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
input=$(realpath -e "$1")
out=$(realpath -e "$2")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
chmod 755 "$work"
src="$input/000-libnewt/alternate-upstream.tar.gz"
recipe="$input/000-libnewt/recipe.tar.gz"
printf '%s  %s\n' ef0ca9ee27850d1a5c863bb7ff9aa08096c9ed312ece9087b30f3a426828de82 "$src" \
    2d9b43bc5e6c1bb4b6fa3af43acd122e568161682fecb69300abbb2ccf4cc752 "$recipe" | sha256sum -c -
printf '%s  %s\n' 23f239ff599f63fdfec83ba32256a4b4e081d84fe7844a32a9770a0776df7e200315f794d031bca0f7c3526a9730fb3f62973bad40bf96618de6e336e97a8096 "$src" | sha512sum -c -
mkdir "$work/build" "$work/original" "$work/candidate"
cd "$work/build"
bsdtar -xf "$recipe"
printf '%s  PKGBUILD\n' df8e87b4e5b0753c6a25bad86d4783173090fda8598ee58fd9f264c3ae72a0a5 | sha256sum -c -
cp PKGBUILD "$out/PKGBUILD.arch"
cp "$src" newt-0.52.25.tar.gz
# Both historical Buildroot checksums agree with the new upstream release.
# Preserve the historical recipe separately; explicitly update the candidate.
python3 - <<'PY'
from pathlib import Path
p = Path("PKGBUILD")
s = p.read_text()
changes = {
    "pkgrel=2\n": "pkgrel=2.1\n",
    "arch=(x86_64)": "arch=(aarch64)",
    "url='https://pagure.io/newt'": "url='https://gitlab.com/newt-ui/newt'",
    'source=("https://pagure.io/newt/archive/r$_pkgver/newt-r$_pkgver.tar.gz")':
        'source=("https://gitlab.com/newt-ui/newt/-/releases/$pkgver/downloads/newt-$pkgver.tar.gz")',
    "d6bdc09589e409687cc56a0a7e4e3d943e8026c769d9f95ef1e9af693b51c818af32700270d117c5796b52ed3f14417753e6db1e7377118054960721c3b9bb15":
        "d134559555f734ef6bdbc56aeec5b7764beb179720d21c49852b13259d68474a4505bca410dc49b36b1cc57f734510fd9b3974ad70a9e51740489834a5fc6441",
    '"newt-r$_pkgver"': '"newt-$pkgver"',
}
for old, new in changes.items():
    assert old in s, old
    s = s.replace(old, new)
assert s.rstrip().endswith("}")
s = s.rstrip()[:-1] + '  install -Dm644 "newt-$pkgver/COPYING" "$pkgdir/usr/share/licenses/$pkgname/COPYING"\n  install -Dm644 "newt-$pkgver/AUTHORS" "$pkgdir/usr/share/licenses/$pkgname/AUTHORS"\n}\n'
p.write_text(s)
PY
cp PKGBUILD "$out/PKGBUILD"
diff -u "$out/PKGBUILD.arch" "$out/PKGBUILD" > "$out/recipe-changes.diff" || test "$?" = 1
# Fetch the original exact signed ARM binary, not an unversioned substitute.
key=68B3537F39A313B3E574D06777193F152BDBE6A6
export GNUPGHOME="$work/gpg"
mkdir -m700 "$GNUPGHOME"
gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
original="$out/libnewt-0.52.25-2-aarch64.pkg.tar.xz"
url=
for mirror in https://mirror.math.princeton.edu/pub/archlinuxarm https://mirror.ufscar.br/archlinux-arm; do
  for repo in core extra alarm; do
    for ext in xz zst; do
      candidate_url="$mirror/aarch64/$repo/libnewt-0.52.25-2-aarch64.pkg.tar.$ext"
      if curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 8 --max-time 60 "$candidate_url.sig" -o "$work/original.sig" &&
         curl -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 8 --max-time 60 "$candidate_url" -o "$work/original.pkg"; then
        url=$candidate_url
        original="$out/$(basename "$url")"
        break 3
      fi
    done
  done
done
test -n "$url"
gpg --batch --status-fd 1 --verify "$work/original.sig" "$work/original.pkg" > "$out/original-signature.txt"
awk -v fp="$key" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' "$out/original-signature.txt"
if grep -Eq '^\[GNUPG:\] (BADSIG|REVKEYSIG|EXPKEYSIG|EXPSIG|ERRSIG) ' "$out/original-signature.txt"; then exit 1; fi
cp "$work/original.pkg" "$original"
cp "$work/original.sig" "$original.sig"
printf '%s\n' "$url" > "$out/original-url.txt"
bsdtar -xOf "$original" .PKGINFO > "$out/original.PKGINFO"
bsdtar -xOf "$original" .BUILDINFO > "$out/original.BUILDINFO"
grep -Fx 'pkgname = libnewt' "$out/original.PKGINFO"
grep -Fx 'pkgver = 0.52.25-2' "$out/original.PKGINFO"
grep -Fx 'arch = aarch64' "$out/original.PKGINFO"
# Dependencies are resolved from the candidate recipe; do not bypass checks.
chown -R builder:builder "$work/build" "$out"
runuser -u builder -- makepkg --printsrcinfo > "$out/SRCINFO"
pacman -S --disable-sandbox-filesystem --noconfirm --needed gpm popt slang tcl python
runuser -u builder -- env SRCDEST="$PWD" PKGDEST="$out" SRCPKGDEST="$out" \
    makepkg --holdver --cleanbuild --noconfirm
runuser -u builder -- env SRCDEST="$PWD" PKGDEST="$out" SRCPKGDEST="$out" \
    makepkg --holdver --allsource --noconfirm
pkg="$out/libnewt-0.52.25-2.1-aarch64.pkg.tar.zst"
sourcepkg="$out/libnewt-0.52.25-2.1.src.tar.gz"
test -s "$pkg" && test -s "$sourcepkg"
bsdtar -xOf "$pkg" .PKGINFO > "$out/PKGINFO"
bsdtar -xOf "$pkg" .BUILDINFO > "$out/BUILDINFO"
grep -Fx 'pkgver = 0.52.25-2.1' "$out/PKGINFO"
grep -Fx 'arch = aarch64' "$out/PKGINFO"
diff -u <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$out/original.PKGINFO" | sort) \
    <(grep -E '^(depend|provides|optdepend|conflict|replaces|license) = ' "$out/PKGINFO" | sort)
bsdtar -xOf "$sourcepkg" libnewt/PKGBUILD > "$work/source-PKGBUILD"
cmp "$out/PKGBUILD" "$work/source-PKGBUILD"
grep -Fx "pkgbuild_sha256sum = $(sha256sum "$work/source-PKGBUILD" | cut -d' ' -f1)" "$out/BUILDINFO"
bsdtar -xOf "$sourcepkg" libnewt/newt-0.52.25.tar.gz > "$work/source-payload.tar.gz"
cmp "$src" "$work/source-payload.tar.gz"
bsdtar -xf "$original" -C "$work/original"
bsdtar -xf "$pkg" -C "$work/candidate"
for kind in original candidate; do
    root="$work/$kind"
    test -f "$root/usr/lib/libnewt.so.0.52.25"
    test -x "$root/usr/bin/whiptail"
    readelf -h "$root/usr/lib/libnewt.so.0.52.25" | grep 'Machine:.*AArch64'
    readelf -d "$root/usr/lib/libnewt.so.0.52.25" > "$out/$kind-dynamic.txt"
    grep -F 'Library soname: [libnewt.so.0.52]' "$out/$kind-dynamic.txt"
    readelf --dyn-syms --wide "$root/usr/lib/libnewt.so.0.52.25" |
        awk '$1 ~ /^[0-9]+:$/ && ($5=="GLOBAL" || $5=="WEAK") && ($6=="DEFAULT" || $6=="PROTECTED") && $7!="UND" && NF>=8 {print $8, $4}' |
        sort -u > "$out/$kind-symbols.txt"
    test -s "$out/$kind-symbols.txt"
    (cd "$root"; find usr -type f -o -type l | sort) > "$out/$kind-files.txt"
done
comm -23 "$out/original-symbols.txt" "$out/candidate-symbols.txt" > "$out/missing-symbols.txt"
test ! -s "$out/missing-symbols.txt"
comm -23 "$out/original-files.txt" "$out/candidate-files.txt" > "$out/missing-files.txt"
test ! -s "$out/missing-files.txt"
# Smoke-test only the new candidate with its library path, without installing it.
root="$work/candidate"
cmp "$root/usr/share/licenses/libnewt/COPYING" <(bsdtar -xOf "$src" newt-0.52.25/COPYING)
test -s "$root/usr/share/licenses/libnewt/AUTHORS"
LD_LIBRARY_PATH="$root/usr/lib" "$root/usr/bin/whiptail" --version | tee "$out/whiptail-version.txt"
LD_LIBRARY_PATH="$root/usr/lib" python - "$root" <<'PY'
import ctypes, sys
from pathlib import Path
root = Path(sys.argv[1])
lib = ctypes.CDLL(str(root / "usr/lib/libnewt.so.0.52.25"))
for name in ("newtInit", "newtFinished", "newtForm", "newtButton"):
    assert getattr(lib, name)
mods = list(root.glob("usr/lib/python*/site-packages/_snack*.so"))
assert len(mods) == 1
sys.path.insert(0, str(mods[0].parent))
import _snack
print("libnewt and Python extension load: PASS")
PY
jq -n '{name:"libnewt",version:"0.52.25-2.1",build_passed:true,source_pair_verified:true,metadata_check_passed:true,exported_symbols_retained:true,original_files_retained:true,runtime_smoke_passed:true,notice_files_retained:true,original_recipe_checksum_verified:false,upstream_release_hashes_verified:true,source_review_complete:false,runtime_integration_verified:false,release_approved:false}' > "$out/STATUS.json"
(cd "$out"; find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS; sha256sum -c SHA256SUMS)
