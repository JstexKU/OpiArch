#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
component=$1
out=$(realpath -e "$2")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export PKGDEST="$out" SRCPKGDEST="$out"
case "$component" in
    wget)
        cp "$(dirname "$0")"/wget/* "$work/"
        cd "$work"
        nettle_fix=fd4487b629edea789fc22baac8a6b641e942bb49
        git init -q upstream
        git -C upstream fetch --depth=2 https://gitlab.com/gnuwget/wget.git "$nettle_fix"
        test "$(git -C upstream rev-parse FETCH_HEAD)" = "$nettle_fix"
        git -C upstream show --format=email "$nettle_fix" -- src/ > nettle-4.patch
        test -s nettle-4.patch
        sed -i "s/NETTLE_PATCH_SHA256/$(sha256sum nettle-4.patch | cut -d' ' -f1)/" PKGBUILD
        rm -r upstream
        ;;
    pipewire)
        origin=https://gitlab.archlinux.org/archlinux/packaging/packages/pipewire.git
        # Arch serializes the epoch in its packaging tag with a hyphen.
        tag=1-1.6.12-1
        git clone --quiet --depth=1 --branch "$tag" "$origin" "$work/upstream"
        cd "$work/upstream"
        expected=c0b217fba7c1a8bdb8caf65896dfcb55e4721dff
        test "$(git rev-parse HEAD)" = "$expected"
        printf '%s\n' "$expected" > "$out/arch-recipe-commit.txt"
        cp PKGBUILD "$out/PKGBUILD.arch"
        grep -Fx pkgver=1.6.12 PKGBUILD
        grep -Fx pkgrel=1 PKGBUILD
        python3 - <<'PYTHON'
from pathlib import Path
import re

recipe = Path('PKGBUILD')
text = recipe.read_text()
text = re.sub(r'^pkgrel=1$', 'pkgrel=1.1', text, flags=re.M)
text = re.sub(r'^arch=.*$', "arch=('aarch64')", text, flags=re.M)
text = re.sub(r"""(?<![\w.-])(?:['"])?libfdk-aac(?:\.so)?(?:['"])?(?![\w.-])""", '', text)
# The accepted ARM64 Touch inventory has neither the ONNX split nor its runtime.
text = re.sub(r"""(?<![\w.-])(?:['"])?onnxruntime(?:['"])?(?![\w.-])""", '', text)
text = re.sub(r"""(?m)^([ \t]*)['"]?pipewire-onnx['"]?[ \t]*$""", '', text)
# Arch moves the optional plugin into a separate split during package_pipewire().
text, onnx_pick = re.subn(r'(?m)^[ \t]*_pick[ \t]+(?:pipewire-)?onnx\b[^\n]*\n', '', text)
if onnx_pick != 1:
    raise SystemExit('Expected one ONNX plugin split in the pinned PipeWire recipe')
text = re.sub(r'-D\s*(?:bluez5-codec-aac|onnxruntime)=[\w-]+', '', text)
text, count = re.subn(r'^(\s*arch-meson)[ \t]+', r'\1 -Dbluez5-codec-aac=disabled -Donnxruntime=disabled ', text, flags=re.M)
if count != 1 or 'libfdk-aac' in text or not re.search(r'^epoch=[\'"]?1[\'"]?$', text, flags=re.M):
    raise SystemExit('The pinned PipeWire recipe has an unexpected epoch, AAC dependency, or arch-meson invocation')
recipe.write_text(text)
PYTHON
        if [[ $(id -u) == 0 ]]; then
            chmod 755 "$work"
            chown -R builder:builder "$work/upstream"
            runuser -u builder -- makepkg --printsrcinfo > "$work/srcinfo"
            mapfile -t dependencies < <(awk '$1 ~ /^(makedepends|checkdepends)(_(aarch64))?$/ {print $3}' "$work/srcinfo" | sort -u)
            test "${#dependencies[@]}" -gt 0
            if grep -Eq '^pkgname = pipewire-onnx$' "$work/srcinfo"; then
                echo 'Unexpected ONNX split remains in the ARM64 recipe' >&2
                exit 1
            fi
            pacman -S --disable-sandbox-filesystem --noconfirm --needed "${dependencies[@]}"
            while read -r key; do
                runuser -u builder -- gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
            done < <(awk '$1 == "validpgpkeys" {print $3}' "$work/srcinfo")
        fi
        ;;
    *) exit 2 ;;
esac
cp PKGBUILD "$out/"
build=(makepkg)
if [[ $(id -u) == 0 ]]; then build=(runuser -u builder -- makepkg); fi
"${build[@]}" --noconfirm --cleanbuild
"${build[@]}" --noconfirm --allsource
if [[ "$component" == wget ]]; then
    package="$out/wget-1.25.0-6.1-aarch64.pkg.tar.zst"
    bsdtar -xOf "$package" .PKGINFO > "$out/wget.PKGINFO"
    grep -Fx 'depend = libnettle.so=9-64' "$out/wget.PKGINFO"
    grep -Fx 'arch = aarch64' "$out/wget.PKGINFO"
else
    for name in alsa-card-profiles libpipewire pipewire pipewire-audio pipewire-pulse; do
        package="$out/$name-1:1.6.12-1.1-aarch64.pkg.tar.zst"
        test -f "$package"
        bsdtar -xOf "$package" .PKGINFO > "$out/$name.PKGINFO"
        bsdtar -tf "$package" > "$out/$name.files"
        if grep -Eq '^depend = libfdk-aac' "$out/$name.PKGINFO" ||
           grep -Eq 'libspa-codec-bluez5-aac[.]so|libfdk-aac' "$out/$name.files"; then exit 1; fi
    done
    grep -Fx 'depend = pipewire-audio=1:1.6.12-1.1' "$out/pipewire-pulse.PKGINFO"
fi
