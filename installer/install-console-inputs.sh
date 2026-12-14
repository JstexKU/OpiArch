#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
export LC_ALL=C
inputs=/run/opiarch-signed-inputs
(cd "$inputs"; sha256sum -c SHA256SUMS)
: > /run/opiarch-console-selected.txt
shopt -s nullglob
selected=("$inputs"/*.pkg.tar.xz "$inputs"/*.pkg.tar.zst)
if (("${#selected[@]}")); then
    for file in "${selected[@]}"; do
        test -f "$file.sig"
        info=$(pacman -Qp "$file")
        if pacman -Q "${info%% *}" >/dev/null 2>&1; then exit 1; fi
        printf '%s\n' "$info" >> /run/opiarch-console-selected.txt
    done
    keyring=/run/opiarch-console-gnupg
    mkdir -m700 "$keyring"
    trap 'gpgconf --homedir "$keyring" --kill all || true; rm -rf -- "$keyring"' EXIT
    pacman-key --gpgdir "$keyring" --init
    pacman-key --gpgdir "$keyring" --populate archlinuxarm
    mkdir /run/opiarch-console-hooks
    for hook in /usr/share/libalpm/hooks/*mkinitcpio*.hook; do
        [[ -e "$hook" ]] || continue
        ln -s /dev/null "/run/opiarch-console-hooks/${hook##*/}"
    done
    cat > /run/opiarch-console-pacman.conf <<'CONF'
[options]
Architecture = aarch64
HookDir = /run/opiarch-console-hooks
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
GPGDir = /run/opiarch-console-gnupg
CONF
    pacman --config /run/opiarch-console-pacman.conf -U --noconfirm "${selected[@]}"
    while read -r name version; do
        test "$(pacman -Q "$name")" = "$name $version"
    done < /run/opiarch-console-selected.txt
fi
pacman -Q kitty-terminfo ncurses kbd fastfetch pacman-contrib fakeroot
infocmp xterm-kitty >/dev/null
test ! -e /etc/pacman.d/gnupg
