#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Sign only disposable engineering package inputs. Export no signing secret.
set -euo pipefail
out=$(realpath -m -- "$1")
private=${2:-}
verified=${3:-}
accepted_management=${4:-}
if [[ -n "$private" ]]; then
    test "${GITHUB_ACTIONS:-}" != true
    private=$(realpath -e -- "$private")
    python3 firmware/verify-ap6256-package.py "$private"
fi
test ! -e "$out"
mkdir -m 700 "$out"
work=$(mktemp -d)
trap 'gpgconf --homedir "$work/gpg" --kill all || true; rm -rf -- "$work"' EXIT
mkdir -m 700 "$work/gpg"
export GNUPGHOME="$work/gpg"
cp /etc/makepkg.conf "$work/makepkg.conf"
printf "\nPKGEXT=.pkg.tar.zst\n" >> "$work/makepkg.conf"
if [[ -n "$accepted_management" ]]; then
    test -n "$verified" && test -z "$private"
    accepted_management=$(realpath -e -- "$accepted_management")
    test "${accepted_management##*/}" = opiarch-management-0.1.0-17-any.pkg.tar.zst
    install -m644 -- "$accepted_management" "$out/${accepted_management##*/}"
    bash scripts/package-management.sh build "$out" "$work/makepkg.conf" opiarch-control-center
else
    bash scripts/package-management.sh build "$out" "$work/makepkg.conf"
fi
cp -r branding "$work/"
cp packaging/opiarch-branding/PKGBUILD "$work/"
rsvg-convert -w 72 -h 65 "$work/branding/logo.svg" -o "$work/branding/gdm/logo.png"
rsvg-convert -w 180 -h 162 "$work/branding/logo.svg" -o "$work/branding/plymouth/logo.png"
rsvg-convert "$work/branding/plymouth/indicator.svg" -o "$work/branding/plymouth/indicator.png"
(cd "$work"; PKGDEST="$out" makepkg --config "$work/makepkg.conf" --nodeps --noconfirm)
if [[ -n "$private" ]]; then
    install -m600 -- "$private" "$out/${private##*/}"
fi
if [[ -n "$verified" ]]; then
    test -z "$private"
    verified=$(realpath -e -- "$verified")
    (cd "$verified"; sha256sum -c SHA256SUMS)
    mkdir "$out/third-party"
    for package in wget-1.25.0-6.1-aarch64.pkg.tar.zst \
        {alsa-card-profiles,libpipewire,pipewire,pipewire-audio,pipewire-pulse}-1-1.6.12-1.1-aarch64.pkg.tar.zst \
        libnewt-0.52.25-2.1-aarch64.pkg.tar.zst ghostscript-10.08.0-1.1-aarch64.pkg.tar.zst \
        ijs-0.35-7.1-aarch64.pkg.tar.zst gsfonts-20200910-6.1-any.pkg.tar.zst libraw-0.22.3-1.1-aarch64.pkg.tar.zst; do
        install -m644 -- "$verified/$package" "$out/third-party/$package"
    done
fi
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
    'OpiArch disposable engineering image inputs <engineering@example.invalid>' ed25519 sign 1d
gpg --batch --export > "$out/engineering-pubkey.gpg"
for package in "$out"/*.pkg.tar.zst; do
    gpg --batch --detach-sign "$package"
done
if [[ -n "$verified" ]]; then
    for package in "$out/third-party/"*.pkg.tar.zst; do
        gpg --batch --detach-sign "$package"
    done
fi
git rev-parse HEAD > "$out/package-build-commit.txt"
(cd "$out"; find . -type f ! -name SHA256SUMS -printf '%P\0' | sort -z | xargs -0 sha256sum > SHA256SUMS)
