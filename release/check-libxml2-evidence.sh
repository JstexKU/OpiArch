#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Recover the exact recipe using prior verified evidence; do not execute recipes.
set -euo pipefail
export LC_ALL=C
test "$#" = 1
out=$(realpath -m "$1")
test ! -e "$out"
mkdir "$out"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
repo=JstexKU/OpiArch
id=16196646573
run=48124207291
digest=12e491ed3747d5f8e1d8830d2a10a046caf878154f0bc9d2df4c63fadfeca79c
gh api "repos/$repo/actions/artifacts/$id" |
    jq -e --arg digest "sha256:$digest" --argjson run "$run" \
    '.digest == $digest and .workflow_run.id == $run and (.expired|not)' > "$out/artifact.json"
gh api "repos/$repo/actions/artifacts/$id/zip" > "$work/evidence.zip"
printf '%s  %s\n' "$digest" "$work/evidence.zip" | sha256sum -c -
for file in BUILDINFO.txt PKGINFO.txt signature-status.txt; do
    mapfile -t members < <(unzip -Z1 "$work/evidence.zip" | grep -E "(^|/)libxml2/$file$")
    test "${#members[@]}" = 1
    unzip -p "$work/evidence.zip" "${members[0]}" > "$out/$file"
done
grep -Fx 'pkgname = libxml2' "$out/PKGINFO.txt"
grep -Fx 'pkgver = 2.15.4-1' "$out/PKGINFO.txt"
grep -Fx 'arch = aarch64' "$out/PKGINFO.txt"
grep -Fx 'provides = libxml2.so=16-64' "$out/PKGINFO.txt"
awk '$1=="[GNUPG:]" && $2=="VALIDSIG" && ($3=="68B3537F39A313B3E574D06777193F152BDBE6A6" || $NF=="68B3537F39A313B3E574D06777193F152BDBE6A6") {ok=1} END {exit !ok}' "$out/signature-status.txt"
recipe=$(awk '$1=="pkgbuild_sha256sum" && $2=="=" {print $3}' "$out/BUILDINFO.txt")
[[ "$recipe" =~ ^[a-f0-9]{64}$ ]]
printf '%s\n' "$recipe" > "$out/expected-pkgbuild.sha256"
# Unlike the previous raw URL attempts, examine the packaging repository history.
status=RECIPE_NOT_RESOLVED
if timeout 180 git clone --quiet --bare https://gitlab.archlinux.org/archlinux/packaging/packages/libxml2.git "$work/recipe.git"; then
    while read -r commit; do
        if git -C "$work/recipe.git" show "$commit:PKGBUILD" > "$work/PKGBUILD" 2>/dev/null &&
           [[ "$(sha256sum "$work/PKGBUILD" | cut -d' ' -f1)" == "$recipe" ]]; then
            cp "$work/PKGBUILD" "$out/PKGBUILD"
            printf '%s\n' "$commit" > "$out/recipe-commit.txt"
            git -C "$work/recipe.git" archive --format=tar.gz "$commit" > "$out/recipe-source.tar.gz"
            status=RECIPE_HASH_MATCH
            break
        fi
    done < <(git -C "$work/recipe.git" log --all --format=%H -- PKGBUILD)
else
    status=RECIPE_HISTORY_UNAVAILABLE
fi
printf '%s\n' "$status" > "$out/recipe-status.txt"
if timeout 90 git ls-remote --tags https://gitlab.gnome.org/GNOME/libxml2.git > "$out/upstream-tags.txt"; then
    printf 'AVAILABLE\n' > "$out/upstream-status.txt"
else
    printf 'UNAVAILABLE\n' > "$out/upstream-status.txt"
fi
for suffix in 137067 137068 137069 137072 137073 137074 137075 137082; do
    cve=CVE-2026-$suffix
    if curl -fsSL --retry 1 --max-time 30 --proto '=https' --proto-redir '=https' \
        "https://cveawg.mitre.org/api/cve/$cve" -o "$work/$cve.json" &&
        jq -e --arg cve "$cve" '.cveMetadata.cveId == $cve and .cveMetadata.state == "PUBLISHED"' "$work/$cve.json" >/dev/null; then
        cp "$work/$cve.json" "$out/$cve.json"
    else
        printf '%s\n' "$cve" >> "$out/unavailable-cves.txt"
    fi
done
jq -n --arg recipe "$status" \
    '{recipe_status:$recipe,security_fix_verified:false,binary_replacement_ready:false,release_approved:false}' > "$out/STATUS.json"
(cd "$out"; sha256sum -- * > SHA256SUMS; sha256sum -c SHA256SUMS)
