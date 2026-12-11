#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test "$(uname -m)" = aarch64
test "$(docker info --format '{{.Architecture}}')" = aarch64
df -h .
docker system df
mkdir -p build-logs kernel-candidate
# Work only in a fresh directory, never in the checked-out recipe.
work=$(mktemp -d)
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
chmod 700 "$GNUPGHOME"
cleanup() {
    rm -rf -- "$GNUPGHOME" "$work" || true
}
trap cleanup EXIT
mkdir "$work/recipe" "$work/out"
cp -a kernel/. "$work/recipe/"
if [[ ${1:-} == --engineering ]]; then
    mkdir "$work/uboot"
    cp packaging/uboot-opiarch/PKGBUILD "$work/uboot/"
    cp bootloader/{opiarch-boot.py,opiarch-spi-readonly-qualification.sh,opiarch-spi-evidence.py} "$work/uboot/"
    cp -a uboot-input "$work/uboot/candidate"
    cp uboot-input-provenance.txt "$work/out/"
fi
fetch() {
    curl --fail --show-error --silent --location --retry 3 \
      --proto '=https' --proto-redir '=https' -o "$2" "$1"
}
# Full fingerprints published at kernel.org/signature.html and
# archlinuxarm.org/about/downloads; no trust-on-first-use or short IDs.
kernel_key=647F28654894E3BD457199BE38DBBDC86092693E
sasha_key=E27E5D8A3403A2EF66873BBCDEA66FF797772CDC
alarm_key=68B3537F39A313B3E574D06777193F152BDBE6A6
gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$kernel_key" "$sasha_key" "$alarm_key"
verify_status() {
    local status=$1
    shift
    local fp
    for fp in "$@"; do
        if awk -v fp="$fp" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' "$status"; then
            return 0
        fi
    done
    echo "Signature not made by an allowed primary key" >&2
    return 1
}
version=7.3.8
archive="linux-$version.tar.xz"
fetch "https://cdn.kernel.org/pub/linux/kernel/v7.x/$archive" "$work/recipe/$archive"
fetch "https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-$version.tar.sign" "$work/linux.tar.sign"
python3 "$work/recipe/check_inputs.py" --require-tarball
xz -dc "$work/recipe/$archive" | gpg --batch --status-fd 1 --verify "$work/linux.tar.sign" - > "$work/out/linux-signature.txt"
verify_status "$work/out/linux-signature.txt" "$kernel_key" "$sasha_key"
cp "$work/linux.tar.sign" "$work/out/linux-$version.tar.sign"
rootfs=ArchLinuxARM-aarch64-latest.tar.gz
# The upstream download hostname has a TLS name mismatch. Use HTTPS
# mirrors with the same signed generic rootfs, never disable TLS checks.
rootfs_mirrors=(
    'https://mirror.math.princeton.edu/pub/archlinuxarm/os'
    'https://mirror.ufscar.br/archlinux-arm/os'
)
rootfs_source=
for mirror in "${rootfs_mirrors[@]}"; do
    echo "Downloading signed rootfs from $mirror"
    rm -f -- "$work/$rootfs" "$work/$rootfs.sig"
    if fetch "$mirror/$rootfs.sig" "$work/$rootfs.sig" &&
       fetch "$mirror/$rootfs" "$work/$rootfs"; then
        rootfs_source="$mirror/$rootfs"
        break
    fi
    echo "Rootfs mirror unavailable: $mirror" >&2
done
test -n "$rootfs_source" || { echo "All HTTPS rootfs mirrors failed" >&2; exit 1; }
printf '%s\n' "$rootfs_source" > "$work/out/rootfs-source.txt"
# Signature failures are fatal, not a reason to bypass verification.
gpg --batch --status-fd 1 --verify "$work/$rootfs.sig" "$work/$rootfs" > "$work/out/rootfs-signature.txt"
verify_status "$work/out/rootfs-signature.txt" "$alarm_key"
(cd "$work"; sha256sum "$rootfs" > out/rootfs.sha256)
cp "$work/$rootfs.sig" "$work/out/rootfs.sig"
# Import only the authenticated rootfs. The latest rootfs and rolling
# repositories are not immutable; record their identity and package versions.
docker import --platform linux/arm64 "$work/$rootfs" opiarch-rootfs:ci
rm "$work/$rootfs"
docker image inspect --format '{{.Id}} {{.Architecture}}' opiarch-rootfs:ci > "$work/out/rootfs-image.txt"
uid=$(id -u)
gid=$(id -g)
docker run --name opiarch-setup --platform linux/arm64 \
  opiarch-rootfs:ci /bin/bash -euxo pipefail -c '
    test "$(uname -m)" = aarch64
    pacman-key --init
    pacman-key --populate archlinuxarm
    # Docker blocks pacman Landlock setup; retain syscall filtering and DownloadUser.
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed base-devel bc bison flex openssl libelf pahole python dtc zstd xz cpio perl kmod mkinitcpio linux-firmware
    pacman -Scc --noconfirm
    groupadd -o -g "$2" opiarch-build
    useradd -m -o -u "$1" -g opiarch-build -s /bin/bash opiarch-build
    printf "MAKEFLAGS=\"-j4\"\n" > /home/opiarch-build/.makepkg.conf
    chown opiarch-build:opiarch-build /home/opiarch-build/.makepkg.conf
  ' bash "$uid" "$gid"
docker commit opiarch-setup opiarch-builder:ci
docker rm opiarch-setup
df -h "$work"
# No secrets, host devices, privileged mode, host Docker socket, or network
# during compilation. Run makepkg as a non-root user.
docker run --rm --platform linux/arm64 --network none --cap-drop ALL \
  --security-opt no-new-privileges --user "$uid:$gid" \
  -e HOME=/home/opiarch-build \
  --mount "type=bind,src=$work,dst=/work" \
  opiarch-builder:ci /bin/bash -euxo pipefail -c '
    cd /work/recipe
    test "$(id -u)" != 0
    export LC_ALL=C PKGDEST=/work/out
    export SOURCE_DATE_EPOCH="$1"
    pacman -Q > /work/out/build-packages.txt
    gcc --version > /work/out/compiler.txt
    # Explicit config and environment: do not assume the distribution default
    # package extension or output directory. Verify both before compiling.
    cp /etc/makepkg.conf /work/makepkg.conf
    printf "\nPKGDEST=/work/out\nPKGEXT=.pkg.tar.zst\nMAKEFLAGS=-j4\n" >> /work/makepkg.conf
    export PKGDEST=/work/out PKGEXT=.pkg.tar.zst
    expected=$(makepkg --config /work/makepkg.conf --packagelist)
    printf "Expected kernel package: %s\n" "$expected"
    test "$expected" = /work/out/linux-opiarch-7.3.8-2-aarch64.pkg.tar.zst
    # Exercise actual makepkg output (not just its filename prediction).
    mkdir /work/probe
    cd /work/probe
    cat > PKGBUILD <<EOF
pkgname=opiarch-ci-probe
pkgver=1
pkgrel=1
pkgdesc="CI packaging smoke test"
arch=(aarch64)
license=(GPL-3.0-only)
package() {
    install -Dm644 /dev/null "\$pkgdir/usr/share/opiarch-ci-probe/empty"
}
EOF
    probe=$(makepkg --config /work/makepkg.conf --packagelist)
    test "$probe" = /work/out/opiarch-ci-probe-1-1-aarch64.pkg.tar.zst
    makepkg --config /work/makepkg.conf --noconfirm
    test -s "$probe"
    pacman -Qp "$probe"
    rm -- "$probe"
    echo "Packaging preflight PASS"
    cd /work/recipe
    makepkg --config /work/makepkg.conf --cleanbuild --noconfirm --log
    if ! test -s "$expected"; then
        echo "Package missing at predicted path: $expected" >&2
        find /work -maxdepth 4 -type f -name "*.pkg.tar*" -print >&2
        exit 1
    fi
    cp src/linux-7.3.8/.config /work/out/config-built
    make -s -C src/linux-7.3.8 ARCH=arm64 LOCALVERSION= kernelrelease > /work/out/kernelrelease.txt
    pacman -Qip "$expected" > /work/out/package-info.txt
    cp /work/makepkg.conf /work/out/makepkg.conf
    if [[ -d /work/uboot ]]; then
        cd /work/uboot
        test "$(makepkg --config /work/makepkg.conf --packagelist)" = /work/out/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst
        makepkg --config /work/makepkg.conf --noconfirm
        test -s /work/out/uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst
    fi
    # Keep the prepared source, generated headers and native Kbuild tools.
    # Large build products are unnecessary for this non-BTF configuration.
    cd /work/recipe/src/linux-7.3.8
    grep -Fx CONFIG_DEBUG_INFO_NONE=y .config
    test -s Module.symvers
    cp Module.symvers /work/out/
    tar -I "zstd -T2 -3" -cf /work/out/prepared-kbuild.tar.zst \
      --exclude="*.o" --exclude="*.a" --exclude="*.ko" --exclude="*.mod" \
      --exclude="*.mod.c" --exclude="*.dtb" --exclude="*.dtbo" \
      --exclude="./vmlinux" --exclude="./.tmp_vmlinux*" --exclude="./arch/arm64/boot/Image*" .
    cd /work
    rm -rf /work/recipe/src/linux-7.3.8
    mkdir /work/prepared /work/external
    tar -xf /work/out/prepared-kbuild.tar.zst -C /work/prepared
    cmp /work/out/config-built /work/prepared/.config
    cmp /work/out/Module.symvers /work/prepared/Module.symvers
    printf "obj-m := opiarch-build-probe.o\n" > /work/external/Makefile
    printf "#include <linux/module.h>\nMODULE_LICENSE(\"GPL\");\n" > /work/external/opiarch-build-probe.c
    make -C /work/prepared ARCH=arm64 LOCALVERSION= M=/work/external modules
    modinfo -F vermagic /work/external/opiarch-build-probe.ko | tee /work/out/kbuild-smoke.txt
    grep -F "$(cat /work/out/kernelrelease.txt) " /work/out/kbuild-smoke.txt
  ' bash "$(git show -s --format=%ct HEAD)"
shopt -s nullglob
packages=("$work"/out/linux-opiarch-*.pkg.tar.zst)
test "${#packages[@]}" -eq 1
cp kernel/{reference.sha256,sources.sha256,PKGBUILD,config-original,config-final,rockchip-pcie-fix.patch,linux-opiarch.preset} "$work/out/"
git rev-parse HEAD > "$work/out/git-commit.txt"
# Preserve exact output and provenance. This is a CI candidate, not a release.
(cd "$work/out"; sha256sum -- * > "$work/SHA256SUMS"; mv "$work/SHA256SUMS" .; sha256sum -c SHA256SUMS)
cp -a "$work/out/." kernel-candidate/
echo "Unvalidated candidate saved; independent validation is required."
