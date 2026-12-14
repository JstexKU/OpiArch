#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
umask 022
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo"
test "$(uname -m)" = aarch64
test "${GITHUB_ACTIONS:-}" = true
out="$repo/touch-candidate"
mkdir -p "$out"
# base-rootfs:ci is imported from the exact digest-verified Base artifact.
# Separate disposable container; no host devices and no first-boot accounts.
docker run --name opiarch-touch --platform linux/arm64 \
  --mount "type=bind,src=$repo/profiles/touch,dst=/profile,readonly" \
  opiarch-base-accepted:ci /bin/bash -euxo pipefail -c '
    test ! -e /var/lib/opiarch/admin-ready
    pacman-key --init
    pacman-key --populate archlinuxarm
    mapfile -t packages < /profile/packages.txt
    test "${#packages[@]}" -ge 8
    pacman -Syu --disable-sandbox-filesystem --noconfirm --needed "${packages[@]}"
    pacman -Q "${packages[@]}"
    pacman -Qk linux-opiarch opiarch-kernel-hooks uboot-opiarch
    test -s /boot/Image-opiarch-pciefix
    test -s /boot/initramfs-opiarch-pciefix.img
    opiarch-boot check --medium spi
    opiarch-boot check --medium sd-emmc
    # Arch packages may install session executables under /usr/lib or
    # /usr/libexec rather than expose them on PATH. Require the actual
    # package-owned executable, not simply a successful pacman -Q.
    verify_program() {
        local package="$1" program="$2" path listing found=0
        listing=$(pacman -Qlq "$package")
        while IFS= read -r path; do
            case "$path" in
                /usr/bin/*|/usr/lib/*|/usr/libexec/*) ;;
                *) continue ;;
            esac
            if [[ "${path##*/}" == "$program" && -f "$path" && -x "$path" ]]; then
                test "$(pacman -Qqo "$path")" = "$package"
                printf "PASS: %s executable owned by %s: %s\n" "$program" "$package" "$path"
                found=1
            fi
        done <<< "$listing"
        if [[ "$found" != 1 ]]; then
            echo "Missing executable $program in package $package" >&2
            pacman -Ql "$package" >&2
            return 1
        fi
    }
    verify_program phosh phosh
    verify_program phoc phoc
    verify_program squeekboard squeekboard
    verify_program gnome-console kgx
    # Do not start a graphical login before the first-boot wizard is ready.
    # Display-manager integration and hardware smoke tests are follow-up.
    systemctl --root=/ set-default multi-user.target
    test "$(systemctl --root=/ is-enabled sshd.service)" = enabled
    test "$(systemctl --root=/ is-enabled NetworkManager.service)" = enabled
    pacman -Scc --noconfirm
    rm -rf /etc/pacman.d/gnupg /root/.gnupg /root/.ssh
    rm -f /etc/ssh/ssh_host_* /var/lib/systemd/random-seed /root/.bash_history
    rm -rf /var/lib/NetworkManager/* /etc/NetworkManager/system-connections/*
    : > /etc/machine-id
    find /var/log -type f -delete
    test ! -e /var/lib/opiarch/admin-ready
    test ! -e /var/lib/opiarch/bootstrap-attempted
    test ! -e /etc/pacman.d/gnupg
    pacman -Q > /var/lib/opiarch-build-packages.txt
    echo "PASS: Touch package layer; graphical session not tested"
  '
docker cp opiarch-touch:/var/lib/opiarch-build-packages.txt "$out/packages.txt"
bash scripts/export-rootfs.sh opiarch-touch "$out/opiarch-touch-aarch64.rootfs.tar.zst"
docker rm opiarch-touch
git rev-parse HEAD > "$out/git-commit.txt"
printf '%s\n' 'Intermediate Touch rootfs; Phosh installed, console default, no graphical login or physical boot acceptance.' > "$out/STATUS.txt"
printf '%s\n' 'Base artifact 16182861797; CI 48091749810; commit 67913c001f8dc7c11418aa5a89a4cd437118369b' > "$out/base-provenance.txt"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
