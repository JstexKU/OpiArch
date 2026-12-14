# OPI-008 — release staging and signed package distribution

The [alpha-inputs.json](alpha-inputs.json) manifest identifies the current freeze and the expected CI receipts. The OPI-008 acceptance fixture is archived under history. Candidate artifacts are engineering-only until the owner explicitly approves release. Artifact expiry requires preservation or a reviewed replacement, never silently substituting bytes.

Next implementation: fetch exact archives and check ZIP digests, inner SHA256SUMS, package name/version/architecture and source provenance; stage a separate aarch64 Pacman repository containing only OpiArch packages. Native tests use an ephemeral test key, signatures for packages and database, verified client keyring and strict SigLevel, and prove that unsigned or tampered inputs fail. Production signing identity stays offline with the owner; no private key in GitHub or public CI. Separate stable/testing channel indexes. Select and test a durable HTTPS host before enabling clients; publish packages before a signed index, retain previous files, never publish directly from a build run. Release checksums/signatures for disk images and relevant sources/licensing. Physical boot, recovery, upgrade/rollback and security/privacy/licensing acceptance remain required before release promotion.

See [kernel lifecycle](../docs/kernel-lifecycle.md) for the full policy. No actual signing or publication implemented here.

## First signed staging acceptance

The stage script verifies the exact three accepted archives, source/build commit markers, package name/version/architecture, and creates detached signatures and signed `opiarch.db`/`opiarch.files` databases using the explicitly selected full GPG fingerprint. CI uses the exact accepted Base rootfs in a disposable native ARM64 container with no network or host devices. Its one-day test-only signing key is separate from the client's temporary keyring; explicit fingerprint enrollment and local trust are required. The fixture `opiarch-kernel-hooks` version 0-1 exists only inside the test container to exercise a real `pacman -Syu` upgrade to accepted 1-1. Install/reinstall the exact U-Boot/kernel packages and verify initramfs/stock coexistence. Negative cases: unknown key, unsigned or tampered database, unsigned package in signed database, tampered package. Use strict `Required TrustedOnly`; official repos are omitted only in the isolated offline test configuration, not on users' systems. The scoped Pacman filesystem sandbox workaround is CI-only. No candidate bytes rebuilt, no repo or key published, only evidence logs exported. CI pending. Actual owner fingerprint, secure offline signing flow, stable/testing promotion, HTTPS host, upgrade with official repositories and physical acceptance remain open. No real kernel-version upgrade is exercised by this fixture.

CI 48113506246 verified repository signing, rejection of an unknown key, the companion package upgrade, exact U-Boot/kernel installation, both initramfs and stock coexistence. Pacman correctly rejected the missing database signature (`failed retrieving file 'opiarch.db.sig'`), but the test matcher did not recognize the download diagnostic, so later negative cases were not reached. The corrected test requires exit code 1 and case-specific signature diagnostics, including missing signature filenames. It also compares hashes of installed package database and critical boot/package files across negative cases. Strict signature policy and signed package bytes are unchanged; follow-up CI pending.

CI 48114232589 passed signing, upgrade/reinstallation, unknown-key rejection, and unsigned/tampered database rejection. The appended-byte package mutation was rejected by Pacman's transport size limit, before cryptographic validation; the matcher incorrectly treated that rejection as a test failure. The next test separates oversized packages from same-size byte mutations, independently verifies the original GPG signature fails for the mutated bytes, and additionally checks a wrong package signature embedded in a newly signed database while package bytes stay genuine. Unsigned-package acceptance test remains pending. Installed database and critical-file checks now run after each negative case. Strict client policy is unchanged; follow-up CI pending.

CI 48114966789 passed all strict signature-negative cases and client upgrade/reinstallation, including unchanged installed files. Added local immutable snapshot staging, separately signed inventory and approval, strict fingerprint verification and byte-identical testing-to-stable promotion; engineering mode cannot authorize release mode. Approval gates are explicit owner attestations, not automated hardware evidence. Native CI exercises rejection of invalid approvals, tampering and overwrite, and local TLS with a temporary CA and Pacman. See [owner-only signing](owner-signing.md). No actual owner key, signed public release or HTTPS deployment; CI pending. No package or image rebuild.

CI 48116040614 accepted immutable local channels, owner-approval checks, and strict native Pacman HTTPS retrieval with a disposable CA. Initial hosting plan selects version-pinned GitHub Releases (see hosting.md); no public endpoint or mutable stable alias is active. Added exact ZIP/inner digest validation, detached compressed image signature and signed ordered SHA256 inventory, conditional 1 GiB splitting and reconstruction verification. CI tests both exact accepted compact images with disposable keys and negative cases, exporting only logs. Owner key, actual public HTTPS retrieval, production release approval and publication remain pending. No rebuilt images or packages.

CI 48117066544 accepted exact compressed image signing, ordered reconstruction and negative cases for both variants. Base 1,637,711,719 bytes, SHA256 07f00e43bf1f1755d738eba435a94d8aa58417414d2fcce6de0e0449530f419f; Touch 2,798,549,062 bytes, SHA256 b3195fff7201963b9417f11adce381c6b713a0c1534d301a241b9e12d20f31df (three assets of 1,073,741,824 / 1,073,741,824 / 651,065,414 bytes). Test-only signatures, not production release authorization. OPI-008 staging software acceptance complete; external hosting, owner signing and publication remain release gates. OPI-009 audit started.

## Official Alpha CI and manual acceptance

`official-alpha.yml` assembles Base, Touch, the exact six testing packages,
the compact update and source materials once from main. It checks the source
tree, inventories and screens both images against the Arch advisory feed,
checks the same package bytes across the output manifests and signs/verifies a
test generation of the exact official packages in a disposable keyring. It
retains the evidence even though release signing is a separate owner step.

Repository checks and Management remain automatic. Standalone signature,
repository, security and desktop acceptance take a successful official main CI
run ID when manually dispatched. They verify the artifact receipts before
consuming images or packages. Desktop acceptance works on writable loop copies
of the official images, with the original Btrfs subvolume mounts and a separate
FAT boot partition. The historical FIX-04.1 workflow checks out the source
revision and desktop tree from its archived freeze. Intermediate rootfs and
legacy SD builds are manual. Kernel and U-Boot source changes still trigger
their corresponding builds.
