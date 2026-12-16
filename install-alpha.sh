#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname -m) == aarch64 && $EUID == 0 ]] || { echo "Run as root on Arch Linux ARM aarch64"; exit 1; }
key=A30BF37012B0B7661B338760BE1435946A58BC9B
echo '4789d8fb8ca1c60fee8e7ff0537b5d3f2877d4eeca3980f0650c6991f9aca845  owner-public.asc' | sha256sum -c
pacman-key --add owner-public.asc
pacman-key --lsign-key "$key"
conf=$(mktemp)
trap 'rm -f "$conf"' EXIT
cp /etc/pacman.conf "$conf"
if pacman-conf --repo-list | grep -Fxq opiarch; then
  echo "Existing opiarch repository detected. Use the existing Update Manager."
  exit 1
fi
cat >> "$conf" <<'EOF'

[opiarch]
SigLevel = Required TrustedOnly
Server = https://github.com/JstexKU/OpiArch/releases/download/opiarch-testing-000000003
EOF
pacman --config "$conf" -Syu --needed opiarch/opiarch-management opiarch/opiarch-branding opiarch/opiarch-control-center
