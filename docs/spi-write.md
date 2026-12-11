# OPI-010-SPI-WRITE — guarded engineering backend

[Русский](spi-write.ru.md)

**Writes remain disabled.** The independent RAM access path passed 11/11 on one reference board; no actual SPI write or restore was tested. No pinned SPI signer is enrolled and no existing SPI layout is approved. No CLI flag overrides this. Review the backend independently before enrollment or a physical test. Do not use the raw MTD write tools directly.

## Authorization

The fail-closed verifier expects schema 3 with exactly one operation and purpose. It binds the qualified board, MTD target, backup and candidate, Recovery, full before/desired digests, erase range, unique ID and two verification flags. Update and restore require separate signed grants. A current-boot clock anchor and reviewed keyring snapshot are mandatory; see OPI-010-FIRST-WRITE-QUALIFICATION below.

## Transaction behavior

The write path requires a foreground local virtual console and a qualified board identity. Both the signer and board allowlists are empty. The potential DT serial source requires physical qualification for uniqueness and provenance before use. A ready plan emits a confirmation tied to its grant and exact bytes. After the snapshot and final plan check, the backend records the grant in the external receipt store before opening a writable device. An interruption after consumption requires a fresh approval even if erase never began.

The store requires a dedicated writable ext4 filesystem on a direct USB block device mounted at `/var/lib/opiarch-spi-ledger`. The filesystem root must be root-owned and protected against group and other writes. The `receipts` directory must be root-owned with mode `0700`. A reviewed deployment enrolls the filesystem UUID in the backend, outside the rollback procedure. The stock backend ships without an enrolled UUID or receipts. Missing or mismatched mounts, a different UUID, and nonempty legacy SD state block the transaction. Preserve any legacy receipts and migrate them offline under review before using the external store. Recovery must preserve the ledger separately from Btrfs. A cloned or rolled-back copy of the ledger falls outside this guarantee.

The journal retains prepared, writing, verified and failure records separately. Backup files and their directory and parent are synced. If recording the failure also fails, the original exception stays primary. The MTD lock covers cooperating OpiArch processes. Runtime provenance, other writers, mount namespace isolation, off-board recoverability and the original Armbian layout remain open gates.

[RAM Recovery qualification](ram-recovery.md)

Offline scan, unsigned template and independent review task: [layout review](spi-layout-review.md). No signer enrolled.

For pinned artifact 16177464299 the update policy is fixed to payload [0,0x1b1600), maximum erase [0,0x1b2000), preserving the 2560-byte sector tail and all remaining bytes. The two vendor FIT slots and both residual GPT arrays/headers must remain unchanged. No cleanup or GPT repair. See [owner-reported layout evidence](spi-layout-review.md#owner-reported-original-spi-evidence--2026-12-09). The original environment is unresolved; this engineering policy does not approve the layout or authorize writes.

Follow-up acceptance: exact original ZIP 16177464299 was downloaded and SHA256-verified (da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5). Config SHA256 6d553ec40f121f94cbee616d2681ca2478ce6fddaa5397e4e8fcb0210f00dc90; SPI binman map SHA256 814ff60f316f756f8ad73b75e8b156005fe34f47058fee0c2349aafb007d971c. Both pinned; volatile environment and exact FIT/mkimage geometry checked. Privileged file reads walk anchored descriptors, reject symlinks and untrusted ancestors, enforce bounded regular files and check metadata stability. The independent physical-write gate remains false even if keys/board identities are later populated. This is software hardening, not proof of mount isolation, trusted time/key revocation distribution, exclusive writer control, persistence or old Armbian environment. Both enrollment and physical writes remain NO-GO.

Read-only remaining physical gates: [SPI physical qualification procedure](spi-physical-qualification.md).

## Final acceptance runtime checks

An approved geometry is required by the actual transaction planner for both update and restore, not only the informational plan. Immediately before a writable MTD open, the backend requires all thirteen B results from the installed read-only isolation probe and rechecks the active foreground Linux VT. The enrolled normalized DT identity must additionally pass the installed two-read OTP derivation check. These are point-in-time observations, not proof of exclusive access or hardware attestation. The ledger rechecks its pinned mount and receipts directory after receipt access; an ext4 UUID is not a cryptographic identity and cannot prevent rollback of the external volume itself.

Physical write qualification, approved layouts, signer/board enrollment and ledger enrollment remain disabled. No production authorization or receipt was created.

## OPI-010-FIRST-WRITE-QUALIFICATION — controlled ceremony, disabled

The public engineering and production builds keep the physical-write flag and the independent first-write flag false, all layout/board/signer/case lists empty, and ledger UUID and keyring review pins unset. Selecting `--qualification` on write-plan/update/restore selects a distinct policy, never overrides these gates. TUI continues to use the production policy only. The first-write case binds the exact qualified board identity, complete original and pinned candidate digest; its signer must be distinct from the production signer. The first-write mode rejects no-op transactions. Qualification cannot promote itself to production.

Before any physical ceremony, a separate owner decision and review of a private, non-distributed configuration are mandatory. Require the exact qualified RAM Recovery and trusted SD, active local HDMI VT, unchanged independent backups, hardware OTP, known NOR layout and stable power. Confirm that the externally enrolled ext4 USB ledger is present and not rolled back; never remove or replace it during the transaction. Preserve the off-board original outside the board. No direct MTD or RockUSB write fallback.

### Authorization and time

The unsigned offline templates use schema 3 and distinct purposes `production` and `first-write`. Legacy schema 2 is rejected. For update use the existing template command with the audit and original capture; for restore use `python3 bootloader/spi-approval.py restore-template ORIGINAL CURRENT OUTPUT` with two verified full managed captures (backup.json and spi-backup.bin). The optional `--qualification` selects first-write purpose. Both flags remain false and the board, unique ID, clock and expiry remain unset; these files cannot authorize anything. The restore tool computes before and desired digests from the actual full captures. First-write restore is restricted to the update erase envelope, and refuses any discrepancy outside it. A general production full restore requires its own separate policy.

In a later explicitly authorized private ceremony, obtain `opiarch-boot clock-sample` on the observed Recovery boot and record the corresponding UTC Unix second from an independently trusted workstation promptly (account for collection latency). Keep the boot ID and raw metadata private. The owner-reviewed signed clock object contains the sampled boot_id, boottime_ns and observed utc. Approval expiry must be within 900 seconds of this anchor. At authorization and just before writable open, the backend compares boot identity, nonnegative CLOCK_BOOTTIME elapsed time, expiry and board wall clock (15-second maximum skew). A reboot, rollback of wall time outside tolerance, elapsed/expired window or absent anchor fails closed. Never alter the clock to make an old grant pass; obtain a new review and authorization. This is a signed operator-observed time anchor, not a trusted RTC, secure boot or remote attestation.

Only a bounded keyring snapshot whose exact SHA256 is pinned and whose reviewed UTC validity window is at most 24 hours can be used. Before any ceremony the owner must review current revocations/expiry from an independently trusted source, pin the refreshed public snapshot in the separately reviewed private configuration, and check its review window; revoke/rotate via a new reviewed snapshot and signer list. If freshness or source cannot be established, stop. There is no live revocation service or protection against a hostile kernel. No secret key, real approval or real enrollment is part of this commit.

### Storage, preflight and acceptance

The transaction snapshot must be a new direct child of /var/lib/opiarch/backups. Parent and snapshot must be root-private, writable, with at least 32 MiB available and backed by the single qualified SD Btrfs member /dev/mmcblk1p2. The installed read-only storage probe and Python mount/inode checks are repeated around the snapshot and before receipt consumption/open. No fallback to NVMe, tmpfs or another volume. Failed preliminary B or storage checks do not consume an authorization; after receipt consumption, even a failed final check requires a fresh authorization. The final B sweep, revalidation of the signature/time, consumed receipt, storage and active VT precede opening writable MTD. On storage change, do not write failure records into an unverified path. The observations are point-in-time; no claim of exclusive kernel-wide access or survival of arbitrary power loss.

For the first separately authorized physical cycle: update only within [0,0x1b2000), preserve the original suffix and final-sector tail, verify two complete 16 MiB post-close reads, then cold-boot normally and verify the candidate bootloader. Re-enter independent MaskROM RAM Recovery and capture the actual current NOR twice. Prepare a new restore grant tied to that state; restore only within the envelope, verify the entire original byte for byte, and cold-boot Armbian normally. Do not deliberately interrupt the first cycle. On failure stop, preserve evidence and both backups, do not automatically retry, and independently assess recovery. Unexpected bytes outside the envelope require a new review, not a broadened erase. The production physical-write gate remains false until separate acceptance; no physical write has been performed by this change.
