# Owner-only signing and local promotion

No production signing key or public endpoint exists yet. The ZIP digests in the archived input manifest and the current CI receipts identify engineering artifacts. Release authorization remains separate. Fetch them separately and verify SHA256 before extraction; verify inner SHA256SUMS and review provenance and licenses. Use a trusted Arch host with Pacman, repo-add, GnuPG, Python and libarchive. Keep the dedicated private key offline, encrypted and backed up, and export only its public key. Record its full independently verified fingerprint (40 uppercase hex characters). Do not use CI keys, upload secret keys, or enroll trust automatically.

Example commands (replace paths and fingerprint; owner executes locally, no production action in CI):

```sh
export GNUPGHOME=/path/to/offline-signing-home
FP=YOUR_VERIFIED_FULL_FINGERPRINT
bash release/stage-pacman-repo.sh /path/to/kernel /path/to/uboot /path/to/stage "$FP"
python3 release/channels.py prepare /path/to/stage /path/to/testing-snapshot "$FP" v0.1.0-alpha.1 --mode release
gpg --local-user "$FP" --detach-sign /path/to/testing-snapshot/snapshot.json
python3 release/channels.py verify /path/to/testing-snapshot /path/to/stage/signing-public.asc "$FP"
python3 release/channels.py approval-template /path/to/testing-snapshot /path/to/approval.json --mode release
```

All approval gates default to false. Only after documented physical acceptance, security/license review, upgrade/rollback acceptance and explicit owner approval, edit those gates to true and sign the exact approval document locally. Keep a copy with review evidence. Then:

```sh
gpg --local-user "$FP" --detach-sign /path/to/approval.json
python3 release/channels.py promote /path/to/testing-snapshot /path/to/stage/signing-public.asc "$FP" /path/to/approval.json /path/to/new-stable-snapshot --mode release
```

Promotion verifies exact snapshot digest, required gates and all signatures against the independently supplied fingerprint; copies package and index bytes unchanged. The tool does not verify physical evidence itself: the owner is responsible for truthful gate declarations. Engineering mode is never release authorization. The current allowlist is specific to alpha.1, so future versions require a reviewed manifest/code update. This is local staging, not deployment. A failed stage may leave an incomplete local directory; never serve it. Do not overwrite or delete prior accepted generations.

## HTTPS layout

Use distinct channel roots, same repo name (select ONE channel):

```ini
[opiarch]
SigLevel = Required TrustedOnly
Server = https://APPROVED-HOST/opiarch/stable/$arch
```

Testing uses /testing/$arch instead. Keep official Arch Linux ARM repository configuration intact. Import and locally sign only the independently verified public key after owner approval. Do not install this placeholder configuration.

Store signed snapshots as immutable generation directories on the selected HTTPS host. Serve package and signature files before publishing the new signed DB and files indexes. Mutable channel endpoints need consistent switching of index/signature pairs (avoid mismatched cache generations); retain older referenced package files and document rollback. The tested tool does NOT implement a remote atomic switch, retention, deploy credentials, key rotation/revocation or production hosting. Local CI serves the two staged snapshots via TLS with a disposable CA and tests native Pacman. Select durable hosting and validate real client TLS/cache behavior before activation. Release image signing and publishing remain separate gates.

## Image assets and release hosting

See [hosting decision](hosting.md). For each exact accepted ZIP, use `python3 release/image-release.py stage base /path/to/accepted-base.zip /path/to/new-base-assets "$GNUPGHOME" "$FP" --mode release` (replace base with touch for Touch). It verifies the pinned ZIP and every inner checksum, verifies zstd, signs the exact compressed image, and signs the ordered asset manifest. Assets are split only when required by the 2 GiB limit. Verify using `python3 release/image-release.py verify base /path/to/new-base-assets /path/to/public.asc "$FP" --mode release` and optionally `--output /path/to/new-verified-base.img.zst` to reconstruct. Verification requires independently verified public key, not a key received with an untrusted download. These are local preparation tools, not evidence that release gates passed. No flash or publication. Keep the signed package approval and physical/security evidence separately; image signing alone does not authorize distribution.
