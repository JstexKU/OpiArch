#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
out=$(realpath -e "$1")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
repo=JstexKU/OpiArch
commit=aded94ceccffa4009774c53ed4447dd809db9cfb
run=49294112796
fetch() {
    local id=$1 name=$2 digest=$3
    gh api "repos/$repo/actions/artifacts/$id" |
        jq -e --arg sha "$commit" --arg digest "sha256:$digest" --argjson run "$run" \
            '.expired == false and .digest == $digest and .workflow_run.head_sha == $sha and .workflow_run.id == $run' >/dev/null
    gh api "repos/$repo/actions/artifacts/$id/zip" > "$work/$name.zip"
    printf '%s  %s\n' "$digest" "$work/$name.zip" | sha256sum -c -
    unzip -q "$work/$name.zip" -d "$work/$name"
    (cd "$work/$name"; sha256sum -c SHA256SUMS)
}
fetch 16752654817 wget e447b72d784e3a5b39e43d3a7d741ae3456c68af917679bd75cf6e3902c7640f
fetch 16754233595 pipewire 53290006222c2ce95eb4a8b083d87540d5d7c0bb1ef2ffcb527361a57f3adc1e
tar -xf "$work/pipewire/opiarch-pipewire-aarch64-$commit.tar" -C "$work/pipewire"
(cd "$work/pipewire"; sha256sum -c SHA256SUMS)
cp "$work/wget/"wget-1.25.0-6.1{-aarch64.pkg.tar.zst,.src.tar.gz} "$out/"
for name in alsa-card-profiles libpipewire pipewire pipewire-audio pipewire-pulse; do
    pkg="$name-1:1.6.12-1.1-aarch64.pkg.tar.zst"
    # GitHub artifact paths reject colons. Keep the epoch in the package metadata.
    cp "$work/pipewire/$pkg" "$out/${pkg/:/-}"
    cp "$work/pipewire/$name.PKGINFO" "$out/"
done
cp "$work/pipewire/pipewire-1:1.6.12-1.1.src.tar.gz" "$out/pipewire-1-1.6.12-1.1.src.tar.gz"
grep -Fx 'depend = pipewire-audio=1:1.6.12-1.1' "$out/pipewire-pulse.PKGINFO"
if grep -Eh '^depend = libfdk-aac' "$out/"*.PKGINFO; then exit 1; fi
gh api "repos/$repo/releases/tags/opiarch-testing-000000002" |
    jq -e 'select(.immutable == true) | {tag_name, immutable, assets: [.assets[] | select(.name | startswith("opiarch-management-0.1.0-16-any.pkg.tar.zst")) | {name, digest}]} | select(.assets | length == 2)' > "$out/testing-2-release.json"
package=opiarch-management-0.1.0-16-any.pkg.tar.zst
gh release download opiarch-testing-000000002 -R "$repo" -p "$package" -p "$package.sig" -D "$out"
while IFS=$'\t' read -r name digest; do
    [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
    printf '%s  %s\n' "${digest#sha256:}" "$out/$name" | sha256sum -c -
done < <(jq -er '.assets[] | [.name, .digest] | @tsv' "$out/testing-2-release.json")
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
