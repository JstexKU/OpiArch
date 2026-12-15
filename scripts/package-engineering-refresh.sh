#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Sign only disposable engineering package inputs. Export no signing secret.
set -euo pipefail
out=$(realpath -m -- "$1")
private=${2:-}
replacements=${3:-}
if [[ -n "$replacements" ]]; then
    test "${GITHUB_ACTIONS:-}" != true
    test -n "$private"
    replacements=$(realpath -e -- "$replacements")
    (cd "$replacements"; sha256sum -c SHA256SUMS)
fi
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
bash scripts/package-management.sh build "$out" "$work/makepkg.conf"
cp -r branding "$work/"
cp packaging/opiarch-branding/PKGBUILD "$work/"
rsvg-convert -w 72 -h 65 "$work/branding/logo.svg" -o "$work/branding/gdm/logo.png"
rsvg-convert -w 180 -h 162 "$work/branding/logo.svg" -o "$work/branding/plymouth/logo.png"
rsvg-convert "$work/branding/plymouth/indicator.svg" -o "$work/branding/plymouth/indicator.png"
(cd "$work"; PKGDEST="$out" makepkg --config "$work/makepkg.conf" --nodeps --noconfirm)
if [[ -n "$private" ]]; then
    install -m600 -- "$private" "$out/${private##*/}"
fi
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
    'OpiArch disposable engineering image inputs <engineering@example.invalid>' ed25519 sign 1d
gpg --batch --export > "$out/engineering-pubkey.gpg"
for package in "$out"/*.pkg.tar.zst; do
    gpg --batch --detach-sign "$package"
done
if [[ -n "$replacements" ]]; then
    mkdir "$out/third-party"
    for package in "$replacements/"*.pkg.tar.zst; do
        install -m644 -- "$package" "$out/third-party/${package##*/}"
        gpg --batch --detach-sign "$out/third-party/${package##*/}"
    done
fi
git rev-parse HEAD > "$out/package-build-commit.txt"
(cd "$out"; find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
