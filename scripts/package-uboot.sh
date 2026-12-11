#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test "$(uname -m)" = aarch64
test "$(docker info --format '{{.Architecture}}')" = aarch64
test -n "$GITHUB_ACTIONS"
candidate="$repo/uboot-input"
(cd "$candidate"; sha256sum -c SHA256SUMS)
test "$(cat "$candidate/opiarch-commit.txt")" = b6de7104dadb4c4704730a9fa58937b860efccbe
python3 bootloader/opiarch-boot.py check "$candidate" --medium spi
python3 bootloader/opiarch-boot.py check "$candidate" --medium sd-emmc
work=$(mktemp -d)
export GNUPGHOME="$work/gnupg"
mkdir -m 700 "$GNUPGHOME"
trap 'rm -rf -- "$work"' EXIT
fetch() {
    curl --fail --show-error --silent --location --retry 3 \
      --proto '=https' --proto-redir '=https' -o "$2" "$1"
}
key=68B3537F39A313B3E574D06777193F152BDBE6A6
gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
rootfs=ArchLinuxARM-aarch64-latest.tar.gz
source_url=
for mirror in https://mirror.math.princeton.edu/pub/archlinuxarm/os https://mirror.ufscar.br/archlinux-arm/os; do
    rm -f "$work/$rootfs" "$work/$rootfs.sig"
    if fetch "$mirror/$rootfs.sig" "$work/$rootfs.sig" &&
       fetch "$mirror/$rootfs" "$work/$rootfs"; then
        source_url="$mirror/$rootfs"
        break
    fi
done
test -n "$source_url"
gpg --batch --status-fd 1 --verify "$work/$rootfs.sig" "$work/$rootfs" > "$work/status"
awk -v fp="$key" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' "$work/status"
echo "Verified rootfs: $source_url"
sha256sum "$work/$rootfs"
docker import --platform linux/arm64 "$work/$rootfs" opiarch-uboot-root:ci
docker run --name opiarch-uboot-setup --platform linux/arm64 \
  opiarch-uboot-root:ci /bin/bash -euxo pipefail -c '
    pacman-key --init
    pacman-key --populate archlinuxarm
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed base-devel python util-linux
    pacman -Scc --noconfirm
    pacman -Q pacman python
  '
docker commit opiarch-uboot-setup opiarch-uboot-ready:ci
docker rm opiarch-uboot-setup
mkdir -p "$repo/uboot-package"
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$candidate,dst=/input,readonly" \
  --mount "type=bind,src=$repo/packaging/uboot-opiarch,dst=/recipe,readonly" \
  --mount "type=bind,src=$repo/bootloader,dst=/tools,readonly" \
  --mount "type=bind,src=$repo/uboot-package,dst=/out" \
  opiarch-uboot-ready:ci /bin/bash -euxo pipefail -c '
    useradd -m -s /bin/bash opiarch-packager
    cd /home/opiarch-packager
    cp /recipe/PKGBUILD .
    cp /tools/{opiarch-boot.py,opiarch-spi-readonly-qualification.sh,opiarch-spi-evidence.py} .
    cp -a /input candidate
    cp /etc/makepkg.conf ci-makepkg.conf
    printf "\nPKGDEST=/home/opiarch-packager\nPKGEXT=.pkg.tar.zst\n" >> ci-makepkg.conf
    chown -R opiarch-packager:opiarch-packager /home/opiarch-packager
    runuser -u opiarch-packager -- env HOME=/home/opiarch-packager \
      makepkg --config ./ci-makepkg.conf --noconfirm
    pkg=uboot-opiarch-2026.01-3-aarch64.pkg.tar.zst
    pacman -Qp "$pkg"
    install -m644 "$pkg" /out/"$pkg"
    # CI-only local package allowance, no repository signature relaxation.
    awk '\''/^[[:space:]]*LocalFileSigLevel[[:space:]]*=/ {next}
      {print}
      /^\[options\][[:space:]]*$/ {print "LocalFileSigLevel = Optional TrustedOnly"}'\'' \
      /etc/pacman.conf > /tmp/ci-pacman.conf
    find /boot -type f -print0 | sort -z | xargs -0 -r sha256sum > /tmp/boot.before
    pacman --config /tmp/ci-pacman.conf -U --noconfirm "$pkg"
    pacman -Qk uboot-opiarch
    test "$(pacman -Qqo /usr/bin/opiarch-boot)" = uboot-opiarch
    pacman -Qlq uboot-opiarch > /tmp/package.paths
    if grep -E "^(/boot/|/dev/|/etc/|/usr/share/libalpm/hooks/)" /tmp/package.paths; then
      echo "Unexpected package path" >&2; exit 1
    fi
    if bsdtar -tf "$pkg" | grep -Eq "^(\./)?\.INSTALL$"; then exit 1; fi
    opiarch-boot status
    opiarch-boot check --medium spi
    opiarch-boot check --medium sd-emmc
    opiarch-boot plan --medium spi
    if opiarch-boot update; then exit 1; fi
    if opiarch-boot restore; then exit 1; fi
    cmp /input/u-boot-rockchip.bin /usr/share/opiarch/uboot/u-boot-rockchip.bin
    cmp /input/u-boot-rockchip-spi.bin /usr/share/opiarch/uboot/u-boot-rockchip-spi.bin
    pacman --config /tmp/ci-pacman.conf -U --noconfirm "$pkg"
    pacman -R --noconfirm uboot-opiarch
    test ! -e /usr/bin/opiarch-boot
    test ! -e /usr/share/opiarch/uboot/u-boot-rockchip-spi.bin
    find /boot -type f -print0 | sort -z | xargs -0 -r sha256sum > /tmp/boot.after
    cmp /tmp/boot.before /tmp/boot.after
    echo "PASS: package install/reinstall/remove, image identity, no boot writes"
  '
cp -a "$candidate" "$repo/uboot-package/source-candidate"
git rev-parse HEAD > "$repo/uboot-package/package-build-commit.txt"
(cd "$repo/uboot-package"; sha256sum -- *.pkg.tar.zst package-build-commit.txt > SHA256SUMS; sha256sum -c SHA256SUMS)
