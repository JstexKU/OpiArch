#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test "$(uname -m)" = aarch64
test "$(docker info --format '{{.Architecture}}')" = aarch64
test -n "$GITHUB_ACTIONS"
candidate="$repo/install-candidate"
package=linux-opiarch-7.3.8-1-aarch64.pkg.tar.zst
test "$(cat "$candidate/git-commit.txt")" = 7ec4f73f75e6ba593d2071e122308febf1396e47
test "$(cat "$candidate/kernelrelease.txt")" = 7.3.8-opiarch-pciefix
(cd "$candidate"; sha256sum -c SHA256SUMS)
python3 tests/check_kernel_package.py "$candidate/$package"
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
docker import --platform linux/arm64 "$work/$rootfs" opiarch-install-root:ci
# Setup only, no candidate or host devices mounted. Use the same scoped
# Landlock workaround as the successful build, retaining repository signatures.
docker run --name opiarch-install-setup --platform linux/arm64 \
  opiarch-install-root:ci /bin/bash -euxo pipefail -c '
    pacman-key --init
    pacman-key --populate archlinuxarm
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed linux-aarch64 mkinitcpio kmod linux-firmware btrfs-progs base-devel
    pacman -Scc --noconfirm
    pacman -Q linux-aarch64 mkinitcpio kmod
  '
docker commit opiarch-install-setup opiarch-install-ready:ci
docker rm opiarch-install-setup
# Build only the tiny companion package, with no kernel source or compiler
# invocation. Use a non-root makepkg user and an offline container.
mkdir "$work/hook-out"
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$repo/packaging/opiarch-kernel-hooks,dst=/recipe,readonly" \
  --mount "type=bind,src=$work/hook-out,dst=/out" \
  opiarch-install-ready:ci /bin/bash -euxo pipefail -c '
    useradd -m -s /bin/bash opiarch-packager
    cp /recipe/PKGBUILD /home/opiarch-packager/
    chown opiarch-packager:opiarch-packager /home/opiarch-packager/PKGBUILD
    cd /home/opiarch-packager
    cp /etc/makepkg.conf ./ci-makepkg.conf
    printf "\nPKGDEST=/home/opiarch-packager\nPKGEXT=.pkg.tar.zst\n" >> ./ci-makepkg.conf
    chmod 644 ./ci-makepkg.conf
    runuser -u opiarch-packager -- env HOME=/home/opiarch-packager \
      makepkg --config ./ci-makepkg.conf --noconfirm
    pkg=opiarch-kernel-hooks-1-1-any.pkg.tar.zst
    pacman -Qp "$pkg"
    install -m644 "$pkg" /out/"$pkg"
  '
companion=opiarch-kernel-hooks-1-1-any.pkg.tar.zst
cp "$work/hook-out/$companion" "$candidate/$companion"
git rev-parse HEAD > "$candidate/hooks-build-commit.txt"
(cd "$candidate"; sha256sum "$companion" hooks-build-commit.txt >> SHA256SUMS; sha256sum -c SHA256SUMS)
# Test only inside a disposable native container, offline, with the candidate
# and test script mounted read-only. No host /boot, disk devices or SPI.
docker run --rm --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$candidate,dst=/candidate,readonly" \
  --mount "type=bind,src=$repo/tests/kernel-install-in-container.sh,dst=/test-install.sh,readonly" \
  opiarch-install-ready:ci /bin/bash -euxo pipefail /test-install.sh
