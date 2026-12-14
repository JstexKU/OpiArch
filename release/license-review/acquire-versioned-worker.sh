#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Disposable unprivileged container; never build, install or execute packaged code.
# PKGBUILD is shell code, so even metadata and source acquisition stay here.
set -euo pipefail
export LC_ALL=C HOME=/tmp/home GNUPGHOME=/tmp/gnupg
umask 022
test "$(id -u)" = 1000
test "$(uname -m)" = aarch64
test "$#" = 3
base=$1
version=$2
packages=$3
mkdir -m700 "$HOME" "$GNUPGHOME"
mkdir /tmp/recipe /tmp/downloads /tmp/build /tmp/pkg
cd /tmp/recipe
bsdtar -xf /input/recipe.tar.gz
test -f PKGBUILD && test ! -L PKGBUILD
timeout 25 makepkg --printsrcinfo > /output/SRCINFO
python3 - "$base" "$version" "$packages" <<'PY'
import sys
from pathlib import Path
base, version, packages = sys.argv[1:]
fields = {}
names = set()
for line in Path("/output/SRCINFO").read_text().splitlines():
    key, sep, value = line.strip().partition(" = ")
    if not sep:
        continue
    if key == "pkgname":
        names.add(value)
    elif key in ("pkgbase", "pkgver", "pkgrel", "epoch"):
        fields.setdefault(key, value)
epoch = fields.get("epoch", "0")
actual = (epoch + ":" if epoch != "0" else "") + fields.get("pkgver", "") + "-" + fields.get("pkgrel", "")
if fields.get("pkgbase") != base or actual != version or not set(packages.split(",")).issubset(names):
    print("RECIPE_IDENTITY_MISMATCH", fields, sorted(names), flush=True)
    raise SystemExit(41)
PY
# Keep the original recipe and metadata intact. Transport alternatives only.
# makepkg 7.1 uses its own Git config, not ~/.gitconfig.
export MAKEPKG_GIT_CONFIG=/tmp/gitconfig
if [[ -f /etc/makepkg.d/gitconfig ]]; then
    cp /etc/makepkg.d/gitconfig "$MAKEPKG_GIT_CONFIG"
else
    touch "$MAKEPKG_GIT_CONFIG"
fi
git config --file "$MAKEPKG_GIT_CONFIG" http.version HTTP/1.1
git config --file "$MAKEPKG_GIT_CONFIG" pack.threads 1
git config --file "$MAKEPKG_GIT_CONFIG" pack.windowMemory 128m
git config --file "$MAKEPKG_GIT_CONFIG" protocol.file.allow never
case "$base" in
    diffutils|gzip|tar|findutils|libtool|enchant)
        for old in https://git.savannah.gnu.org/git/gnulib.git https://https.git.savannah.gnu.org/git/gnulib.git https://git.sv.gnu.org/gnulib.git https://git.savannah.gnu.org/git/gnulib https://git.sv.gnu.org/gnulib; do
            git config --file "$MAKEPKG_GIT_CONFIG" --add url.https://github.com/coreutils/gnulib.git.insteadOf "$old"
        done
        ;;
    gdbm)
        git config --file "$MAKEPKG_GIT_CONFIG" --add url.https://repo.or.cz/gdbm.mirror.git.insteadOf https://git.gnu.org.ua/gdbm.git
        ;;
    libcanberra)
        git config --file "$MAKEPKG_GIT_CONFIG" --add url.https://github.com/Distrotech/libcanberra.git.insteadOf https://git.0pointer.net/clone/libcanberra.git/
        git config --file "$MAKEPKG_GIT_CONFIG" --add url.https://github.com/Distrotech/libcanberra.git.insteadOf https://git.0pointer.net/clone/libcanberra.git
        ;;
    gmp)
        # GNU's official mirror has the same .lz payload and detached signature.
        for name in gmp-6.3.0.tar.lz gmp-6.3.0.tar.lz.sig; do
            curl -fL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 120 --retry 2 \
                "https://ftp.gnu.org/gnu/gmp/$name" -o "/tmp/downloads/$name"
        done
        ;;
    libnewt)
        # Try the read-only Pagure release store; original recipe hash still
        # has to validate the exact bytes, otherwise leave the group unresolved.
        for url in https://releases.pagure.org/newt/newt-r0-52-25.tar.gz https://releases.pagure.org/newt/newt-0.52.25.tar.gz; do
            if curl -fL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 120 "$url" -o /tmp/downloads/newt-r0-52-25.tar.gz; then
                break
            fi
        done
        ;;
esac
cat "$MAKEPKG_GIT_CONFIG"
if [[ "$base" == libgcrypt ]]; then
    curl -fL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 90 \
        https://gnupg.org/signature_key.asc -o /tmp/official-signing-keys.asc
    gpg --batch --import /tmp/official-signing-keys.asc
fi
# Use any public keys bundled with the exact versioned recipe, too.
if [[ -d keys/pgp ]]; then
    while IFS= read -r -d '' key; do
        gpg --batch --import "$key" || true
    done < <(find keys/pgp -maxdepth 1 -type f -name '*.asc' -print0)
fi
while read -r fingerprint; do
    [[ "$fingerprint" =~ ^[a-fA-F0-9]{40}$ ]] || exit 42
    if gpg --batch --with-colons --fingerprint "$fingerprint" 2>/dev/null | grep -qiF ":$fingerprint:"; then continue; fi
    for server in hkps://keyserver.ubuntu.com hkps://keys.openpgp.org hkps://pgp.mit.edu; do
        if timeout 25 gpg --batch --keyserver "$server" --recv-keys "$fingerprint"; then
            if gpg --batch --with-colons --fingerprint "$fingerprint" | grep -iF ":$fingerprint:"; then break; fi
        fi
    done
    # makepkg will still verify every declared signature and checksum.
done < <(awk '$1=="validpgpkeys" && $2=="=" {print $3}' /output/SRCINFO | sort -u)
export SRCDEST=/tmp/downloads SRCPKGDEST=/output BUILDDIR=/tmp/build PKGDEST=/tmp/pkg
# Prevent unbounded output files and do not use --skipchecksums or --skippgpcheck.
ulimit -f 1835008
# For the three very large VCS repositories, fetch only immutable refs named
# by the exact recipe. Preserve annotated tags and complete selected trees.
# Do not substitute a branch head; unpinned or unfamiliar refs use makepkg.
if [[ "$base" == gcc || "$base" == systemd || "$base" == texlive-bin ]]; then
    python3 - <<'PY'
from pathlib import Path
import os, re, subprocess
from urllib.parse import urlsplit
for line in Path("/output/SRCINFO").read_text().splitlines():
    k, sep, value = line.strip().partition(" = ")
    if not sep or k not in ("source", "source_aarch64") or "git+https://" not in value:
        continue
    alias, sep, raw = value.partition("::")
    if not sep:
        raw, alias = alias, ""
    url = urlsplit(raw.removeprefix("git+"))
    if url.scheme != "https" or url.username or url.password:
        continue
    kind, sep, ref = url.fragment.partition("=")
    if not sep or not ((kind == "commit" and re.fullmatch(r"[0-9a-f]{40}", ref)) or
                       (kind == "tag" and re.fullmatch(r"[A-Za-z0-9_.+/-]+", ref) and not ref.startswith("-"))):
        continue
    name = alias or Path(url.path).name.removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.+-]+", name) or name in (".", ".."):
        raise SystemExit("unsafe repository name")
    origin = url._replace(query="", fragment="").geturl()
    target = Path("/tmp/downloads") / name
    if target.exists():
        raise SystemExit("duplicate repository name")
    subprocess.run(["git", "init", "--bare", str(target)], check=True)
    git = ["git", "-C", str(target)]
    subprocess.run(git + ["remote", "add", "origin", origin], check=True)
    selected = "refs/tags/" + ref if kind == "tag" else ref
    dest = "refs/tags/" + ref if kind == "tag" else "refs/heads/opiarch-pinned"
    subprocess.run(git + ["-c", "http.version=HTTP/1.1", "-c", "pack.threads=1",
                         "fetch", "--depth=1", "--no-tags", "origin", selected + ":" + dest], check=True)
    subprocess.run(git + ["symbolic-ref", "HEAD", "refs/heads/opiarch-pinned"], check=True)
    if kind == "tag":
        subprocess.run(git + ["update-ref", "refs/heads/opiarch-pinned", selected + "^{commit}"], check=True)
    actual = subprocess.check_output(git + ["rev-parse", dest + "^{commit}"], text=True).strip()
    if kind == "commit" and actual != ref:
        raise SystemExit("commit differs")
    subprocess.run(git + ["fsck", "--connectivity-only"], check=True)
    print("PINNED VCS", name, selected, actual, flush=True)
PY
fi
# A cached immutable source is not updated; all declared checksums and
# signatures are still checked by makepkg. A failed verification is not accepted.
if makepkg --allsource --holdver --nodeps --noconfirm --ignorearch; then
    exit 0
fi
if [[ "$base" != libcloudproviders && "$base" != pygobject ]]; then
    exit 1
fi
# GNOME's maintainer handbook documents public keys at user profile .gpg URLs.
# Derive the candidate account from the release tag's public tagger address;
# also try WKD. Only recipe-listed full fingerprints may satisfy makepkg.
while IFS= read -r email; do
    [[ "$email" =~ ^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$ ]] || continue
    timeout 25 gpg --batch --auto-key-locate clear,wkd --locate-external-keys "$email" || true
    account=$(printf '%s' "$email" | cut -d@ -f1)
    if [[ "$account" =~ ^[A-Za-z0-9_.-]+$ ]]; then
        if curl -fL --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 30 \
            "https://gitlab.gnome.org/$account.gpg" -o /tmp/gnome-candidate.asc; then
            gpg --batch --import /tmp/gnome-candidate.asc || true
        fi
    fi
done < <(for repo in /tmp/downloads/*; do
    [[ -d "$repo/objects" ]] || continue
    git -C "$repo" for-each-ref --format='%(taggeremail:trim)' refs/tags
done | sort -u | head -40)
makepkg --allsource --holdver --nodeps --noconfirm --ignorearch
