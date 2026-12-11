#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Invoked inside the isolated, networkless target chroot; no existing package upgrades.
set -euo pipefail
export LC_ALL=C
: > /run/opiarch-console-selected.txt
missing=()
for name in kitty-terminfo ncurses kbd; do
    if ! pacman -Q "$name" >/dev/null 2>&1; then missing+=("$name"); fi
done
if (("${#missing[@]}")); then
    inputs=/run/opiarch-packages/console
    test -d "$inputs"
    (cd "$inputs"; sha256sum -c SHA256SUMS)
    shopt -s nullglob
    selected=()
    for name in "${missing[@]}"; do
        candidates=()
        for file in "$inputs"/*.pkg.tar.xz "$inputs"/*.pkg.tar.zst; do
            info=$(pacman -Qp "$file")
            if [[ "${info%% *}" == "$name" ]]; then candidates+=("$file"); fi
        done
        test "${#candidates[@]}" = 1
        file=${candidates[0]}
        test -f "$file.sig"
        pacman -Qp "$file" >> /run/opiarch-console-selected.txt
        selected+=("$file")
    done
    keyring=/run/opiarch-console-gnupg
    mkdir -m700 "$keyring"
    trap 'gpgconf --homedir "$keyring" --kill all || true; rm -rf -- "$keyring"' EXIT
    pacman-key --gpgdir "$keyring" --init
    pacman-key --gpgdir "$keyring" --populate archlinuxarm
    cat > /run/opiarch-console-pacman.conf <<'CONF'
[options]
Architecture = aarch64
SigLevel = Required TrustedOnly
LocalFileSigLevel = Required TrustedOnly
GPGDir = /run/opiarch-console-gnupg
CONF
    # No sync repositories, no network, no signature bypass, no partial upgrades.
    pacman --config /run/opiarch-console-pacman.conf -U --noconfirm "${selected[@]}"
    while read -r name version; do
        test "$(pacman -Q "$name")" = "$name $version"
    done < /run/opiarch-console-selected.txt
fi
pacman -Q kitty-terminfo ncurses kbd
infocmp xterm-kitty >/dev/null
test ! -e /etc/pacman.d/gnupg
