#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
test -f /.dockerenv
test "$(uname -m)" = aarch64
work=$(mktemp -d)
export GNUPGHOME="$work/signing"
mkdir -m700 "$GNUPGHOME"
server=
cleanup() {
    if [[ -n "$server" ]]; then kill "$server" || true; wait "$server" || true; fi
    gpgconf --kill all || true
    rm -rf "$work"
}
trap cleanup EXIT
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
 'OpiArch disposable channel CI (NOT FOR RELEASE)' rsa2048 sign 1d
fp=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')
bash /release/stage-pacman-repo.sh /inputs/kernel /inputs/uboot "$work/stage" "$fp"
key="$work/stage/signing-public.asc"
channel() { python3 /release/channels.py "$@"; }
sign() { gpg --batch --yes --local-user "$fp" --detach-sign "$1"; }
reject() {
    local label="$1"; shift
    if "$@"; then echo "FAIL: unexpectedly accepted $label" >&2; exit 1; fi
    echo "PASS: rejected $label"
}
mkdir -p "$work/www/testing" "$work/www/stable"
testing="$work/www/testing/aarch64"
stable="$work/www/stable/aarch64"
channel prepare "$work/stage" "$testing" "$fp" v0.1.0-alpha.1 --mode engineering
sign "$testing/snapshot.json"
channel verify "$testing" "$key" "$fp"
approval="$work/approval.json"
channel approval-template "$testing" "$approval" --mode engineering
sign "$approval"
reject "unapproved gates" channel promote "$testing" "$key" "$fp" "$approval" "$stable" --mode engineering
test ! -e "$stable"
python3 - "$approval" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); d=json.loads(p.read_text())
d["gates"]={k:True for k in d["gates"]}
p.write_text(json.dumps(d,indent=2,sort_keys=True)+"\n")
PY
reject "changed approval without signature" channel promote "$testing" "$key" "$fp" "$approval" "$stable" --mode engineering
sign "$approval"
reject "engineering approval used for release" channel promote "$testing" "$key" "$fp" "$approval" "$stable" --mode release
reject "wrong fingerprint" channel verify "$testing" "$key" 0000000000000000000000000000000000000000
cp -a "$testing" "$work/tampered"
printf corrupt >> "$work/tampered/opiarch.db.tar.gz"
reject "tampered snapshot" channel promote "$work/tampered" "$key" "$fp" "$approval" "$stable" --mode engineering
test ! -e "$stable"
channel promote "$testing" "$key" "$fp" "$approval" "$stable" --mode engineering
diff -qr "$testing" "$stable"
reject "stable overwrite" channel promote "$testing" "$key" "$fp" "$approval" "$stable" --mode engineering
diff -qr "$testing" "$stable"
# Local HTTPS transport check. Test CA stays within this disposable container.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=OpiArch CI CA' \
    -keyout "$work/ca.key" -out "$work/ca.crt"
openssl req -newkey rsa:2048 -nodes -subj '/CN=localhost' \
    -keyout "$work/server.key" -out "$work/server.csr"
printf 'subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n' > "$work/server.ext"
openssl x509 -req -in "$work/server.csr" -CA "$work/ca.crt" -CAkey "$work/ca.key" \
    -CAcreateserial -days 1 -extfile "$work/server.ext" -out "$work/server.crt"
python3 - "$work" <<'PY' &
import functools,http.server,ssl,sys
from pathlib import Path
p=Path(sys.argv[1])
handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(p/"www"))
server=http.server.ThreadingHTTPServer(("127.0.0.1",8443),handler)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(p/"server.crt",p/"server.key")
server.socket=ctx.wrap_socket(server.socket,server_side=True)
server.serve_forever()
PY
server=$!
for i in {1..20}; do
    if curl --silent --fail --cacert "$work/ca.crt" https://localhost:8443/testing/aarch64/opiarch.db -o "$work/download.db"; then break; fi
    sleep 1
done
cmp "$work/download.db" "$testing/opiarch.db"
if curl --silent --fail https://localhost:8443/testing/aarch64/opiarch.db -o /dev/null; then
    echo "FAIL: untrusted TLS CA accepted" >&2; exit 1
fi
echo "PASS: HTTPS requires trusted CA"
install -Dm644 "$work/ca.crt" /etc/ca-certificates/trust-source/anchors/opiarch-ci.crt
update-ca-trust
client="$work/client"
mkdir -m700 "$client"
pacman-key --gpgdir "$client" --init
pacman-key --gpgdir "$client" --add "$key"
pacman-key --gpgdir "$client" --lsign-key "$fp"
mkdir "$work/cache"
for name in testing stable; do
    cat > "$work/pacman.conf" <<EOF
[options]
Architecture = aarch64
GPGDir = $client
CacheDir = $work/cache
SigLevel = Required TrustedOnly
[opiarch]
Server = https://localhost:8443/$name/aarch64
EOF
    rm -f /var/lib/pacman/sync/opiarch.db /var/lib/pacman/sync/opiarch.db.sig
    rm -f "$work/cache/"*
    pacman --config "$work/pacman.conf" --disable-sandbox-filesystem --noconfirm -Syy
    pacman --config "$work/pacman.conf" -Sl opiarch
    pacman --config "$work/pacman.conf" --disable-sandbox-filesystem --noconfirm -Sw opiarch-kernel-hooks
    cmp "$work/cache/opiarch-kernel-hooks-1-1-any.pkg.tar.zst" "$stable/opiarch-kernel-hooks-1-1-any.pkg.tar.zst"
    echo "PASS: strict Pacman HTTPS sync and signed package download from $name"
done
echo "PASS: immutable local channel promotion and HTTPS client acceptance; no publication"
