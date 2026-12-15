#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test "$(uname -m)" = aarch64
test "$(docker info --format '{{.Architecture}}')" = aarch64
test "${GITHUB_ACTIONS:-}" = true
out="$repo/base-candidate"
mkdir -p "$out"
(cd base-input/kernel; sha256sum -c SHA256SUMS)
(cd base-input/uboot; sha256sum -c SHA256SUMS)
test "$(cat base-input/kernel/git-commit.txt)" = 7ec4f73f75e6ba593d2071e122308febf1396e47
test "$(cat base-input/kernel/hooks-build-commit.txt)" = 8e12e6ce23c6403c990ba1cab82f9ab6114080ec
test "$(cat base-input/uboot/package-build-commit.txt)" = f6ec78807ffbbfcd98257893f0aebe94deb6e228
work=$(mktemp -d)
export GNUPGHOME="$work/gnupg"
mkdir -m 700 "$GNUPGHOME"
trap 'rm -rf -- "$work"' EXIT
fetch() {
    curl --fail --show-error --silent --location --connect-timeout 15 \
      --retry 1 --retry-connrefused --retry-delay 2 --speed-limit 1024 --speed-time 60 \
      --proto '=https' --proto-redir '=https' -o "$2" "$1"
}
key=68B3537F39A313B3E574D06777193F152BDBE6A6
gpg --batch --keyserver hkps://keyserver.ubuntu.com --recv-keys "$key"
rootfs=ArchLinuxARM-aarch64-latest.tar.gz
source_url=
for mirror in https://mirror.ufscar.br/archlinux-arm/os https://mirror.math.princeton.edu/pub/archlinuxarm/os; do
    echo "Downloading signed rootfs from $mirror"
    rm -f "$work/$rootfs" "$work/$rootfs.sig"
    if fetch "$mirror/$rootfs.sig" "$work/$rootfs.sig" &&
       fetch "$mirror/$rootfs" "$work/$rootfs"; then
        source_url="$mirror/$rootfs"
        break
    fi
    echo "Rootfs mirror unavailable: $mirror" >&2
done
test -n "$source_url" || { echo "All HTTPS rootfs mirrors failed" >&2; exit 1; }
gpg --batch --status-fd 1 --verify "$work/$rootfs.sig" "$work/$rootfs" > "$out/rootfs-signature.txt"
awk -v fp="$key" '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3==fp || $NF==fp) {ok=1} END {exit !ok}' "$out/rootfs-signature.txt"
printf '%s\n' "$source_url" > "$out/rootfs-source.txt"
(cd "$work"; sha256sum "$rootfs") > "$out/upstream-rootfs.sha256"
docker import --platform linux/arm64 "$work/$rootfs" opiarch-base:ci
# The historical rootfs build needs the stock kernel as a build fixture.
# Installed OpiArch systems require only the separately supplied OpiArch kernel.
{
    python3 config/opiarch-config.py required
    printf '%s\n' linux-aarch64
} > "$work/required.txt"
# Only signed repository dependencies in the network-connected stage.
docker run --name opiarch-base-deps --platform linux/arm64 \
  --mount "type=bind,src=$work/required.txt,dst=/required.txt,readonly" \
  opiarch-base:ci /bin/bash -euxo pipefail -c '
    pacman-key --init
    pacman-key --populate archlinuxarm
    mapfile -t packages < /required.txt
    test "${#packages[@]}" -ge 25
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed "${packages[@]}"
    pacman -Q "${packages[@]}"
    pacman -Scc --noconfirm
  '
docker commit opiarch-base-deps opiarch-base-deps:ci
docker rm opiarch-base-deps
# Offline local-package transaction; no host block devices, /boot or SPI.
docker run --name opiarch-base-final --platform linux/arm64 --network none \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$repo/base-input,dst=/inputs,readonly" \
  --mount "type=bind,src=$repo/profiles/base,dst=/profile,readonly" \
  --mount "type=bind,src=$repo/config,dst=/config,readonly" \
  --mount "type=bind,src=$repo/overlays/base,dst=/overlay,readonly" \
  opiarch-base-deps:ci /bin/bash -euxo pipefail -c '
    install -Dm644 /overlay/etc/mkinitcpio.conf /etc/mkinitcpio.conf
    install -Dm644 /overlay/etc/systemd/zram-generator.conf /etc/systemd/zram-generator.conf
    install -Dm644 /profile/packages.json /usr/share/opiarch/packages.json
    install -Dm755 /config/opiarch-config.py /usr/bin/opiarch-config
    install -Dm755 /config/opiarch-firstboot.py /usr/bin/opiarch-firstboot
    install -Dm644 /overlay/etc/systemd/system/opiarch-bootstrap.service /etc/systemd/system/opiarch-bootstrap.service
    install -Dm644 /overlay/etc/systemd/system/sshd.service.d/opiarch.conf /etc/systemd/system/sshd.service.d/opiarch.conf
    install -Dm644 /overlay/etc/systemd/system/getty@tty1.service.d/opiarch.conf /etc/systemd/system/getty@tty1.service.d/opiarch.conf
    install -Dm755 /overlay/usr/lib/opiarch/console-login /usr/lib/opiarch/console-login
    install -d -m700 /var/lib/opiarch
    awk '\''/^[[:space:]]*LocalFileSigLevel[[:space:]]*=/ {next}
      {print}
      /^\[options\][[:space:]]*$/ {print "LocalFileSigLevel = Optional TrustedOnly"}'\'' \
      /etc/pacman.conf > /tmp/ci-pacman.conf
    pacman --config /tmp/ci-pacman.conf -U --noconfirm \
      /inputs/kernel/opiarch-kernel-hooks-1-1-any.pkg.tar.zst \
      /inputs/kernel/linux-opiarch-7.3.8-1-aarch64.pkg.tar.zst \
      /inputs/uboot/uboot-opiarch-2026.01-1-aarch64.pkg.tar.zst
    rm /tmp/ci-pacman.conf
    pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
    test -s /boot/Image-opiarch-pciefix
    test -s /boot/initramfs-opiarch-pciefix.img
    lsinitcpio /boot/initramfs-opiarch-pciefix.img > /tmp/initramfs.list
    grep -E "phy-rockchip-naneng-combphy\.ko([.]|$)" /tmp/initramfs.list
    rm /tmp/initramfs.list
    opiarch-boot check --medium spi
    opiarch-boot check --medium sd-emmc
    opiarch-config plan --profile cli --group console
    mapfile -t required < <(opiarch-config required)
    test "${#required[@]}" -ge 25
    pacman -Q "${required[@]}"
    # SSH starts only after the bootstrap prerequisite creates unique keys and config.
    systemctl --root=/ enable NetworkManager.service systemd-timesyncd.service
    systemctl --root=/ enable sshd.service
    test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
    systemctl --root=/ set-default multi-user.target
    test "$(systemctl --root=/ is-enabled NetworkManager.service)" = enabled
    # Strip generic rootfs login and all build-time identities. No default
    # credentials, host keys, or Pacman local signing private key in artifact.
    if id alarm >/dev/null 2>&1; then userdel -r alarm; fi
    usermod -p "!" root
    awk -F: '\''$1=="root" {exit ($2 != "!")}'\'' /etc/shadow
    awk -F: '\''$3>=1000 && $3<65534 {print "Unexpected user: " $1; bad=1} END {exit bad}'\'' /etc/passwd
    rm -f /etc/ssh/ssh_host_* /var/lib/systemd/random-seed /root/.bash_history
    rm -rf /etc/pacman.d/gnupg /var/lib/NetworkManager/* /etc/NetworkManager/system-connections/*
    rm -rf /root/.gnupg /root/.ssh /home/alarm
    : > /etc/machine-id
    rm -f /var/lib/dbus/machine-id
    ln -s /etc/machine-id /var/lib/dbus/machine-id
    find /var/log -type f -delete
    printf "opiarch\n" > /etc/hostname
    # Rootfs intermediate: disk image builder must create fstab/extlinux,
    # fresh identities, credentials, keyring and restricted SSH bootstrap.
    : > /etc/fstab
    pacman -Q > /var/lib/opiarch-build-packages.txt
    test ! -s /etc/machine-id
    test ! -e /etc/pacman.d/gnupg
    echo "PASS: Base dependencies, kernel/initramfs, U-Boot and offline configuration"
  '
docker cp opiarch-base-final:/var/lib/opiarch-build-packages.txt "$out/packages.txt"
bash scripts/export-rootfs.sh opiarch-base-final "$out/opiarch-base-aarch64.rootfs.tar.zst"
docker rm opiarch-base-final
git rev-parse HEAD > "$out/git-commit.txt"
cp profiles/base/packages.json "$out/"
printf '%s\n' 'Intermediate rootfs only: no bootable disk, first-boot implementation included; credentials/identity/keyring not provisioned.' > "$out/STATUS.txt"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
