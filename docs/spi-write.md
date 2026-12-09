# OPI-010-SPI-WRITE — guarded engineering backend

[Русский](spi-write.ru.md)

**Writes remain disabled.** The independent RAM access path passed 11/11 on one reference board; no actual SPI write or restore was tested. No pinned SPI signer is enrolled and no existing SPI layout is approved. No CLI flag overrides this. Review the backend independently before enrollment or a physical test. Do not use the raw MTD write tools directly.

## Authorization

The fail-closed verifier expects schema 2 with exactly one operation. It binds the qualified private board identity, exact MTD target, backup and candidate digests, recovery version, before/desired full-image digests, erase range and two explicit verification flags. It requires a unique 32-character hexadecimal ID and an integer UTC Unix expiry within the next 24 hours. An update grant cannot authorize a restore, and a restore grant for an older flash state cannot authorize a different state. The offline tool emits only an unsigned update template. The future policy uses a pinned primary EdDSA signing key and SHA-256, SHA-384 or SHA-512. Signing subkeys are currently rejected. GnuPG checks against a bounded snapshot of the root-controlled keyring. Keyring renewal, revocation distribution and trustworthy recovery time remain prerequisites for any enrollment.

## Transaction behavior

The write path requires a foreground local virtual console and a qualified board identity. Both the signer and board allowlists are empty. The potential DT serial source requires physical qualification for uniqueness and provenance before use. A ready plan emits a confirmation tied to its grant and exact bytes. After the snapshot and final plan check, the backend consumes the grant in a private persistent receipt directory before opening a writable device. An interruption after consumption requires a fresh approval even if erase never began. Preserve the receipt directory across reboot and recovery. The recovery filesystem and the persistence of that directory still require physical qualification.

The journal retains prepared, writing, verified and failure records separately. Backup files and their directory and parent are synced. If recording the failure also fails, the original exception stays primary. The MTD lock covers cooperating OpiArch processes. Runtime provenance, other writers, mount namespace isolation, off-board recoverability and the original Armbian layout remain open gates.

[RAM Recovery qualification](ram-recovery.md)

Offline scan, unsigned template and independent review task: [layout review](spi-layout-review.md). No signer enrolled.

For pinned artifact 16177464299 the update policy is fixed to payload [0,0x1b1600), maximum erase [0,0x1b2000), preserving the 2560-byte sector tail and all remaining bytes. The two vendor FIT slots and both residual GPT arrays/headers must remain unchanged. No cleanup or GPT repair. See [owner-reported layout evidence](spi-layout-review.md#owner-reported-original-spi-evidence--2026-12-09). The original environment is unresolved; this engineering policy does not approve the layout or authorize writes.

Follow-up acceptance: exact original ZIP 16177464299 was downloaded and SHA256-verified (da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5). Config SHA256 6d553ec40f121f94cbee616d2681ca2478ce6fddaa5397e4e8fcb0210f00dc90; SPI binman map SHA256 814ff60f316f756f8ad73b75e8b156005fe34f47058fee0c2349aafb007d971c. Both pinned; volatile environment and exact FIT/mkimage geometry checked. Privileged file reads walk anchored descriptors, reject symlinks and untrusted ancestors, enforce bounded regular files and check metadata stability. The independent physical-write gate remains false even if keys/board identities are later populated. This is software hardening, not proof of mount isolation, trusted time/key revocation distribution, exclusive writer control, persistence or old Armbian environment. Both enrollment and physical writes remain NO-GO.

Read-only remaining physical gates: [SPI physical qualification procedure](spi-physical-qualification.md).
