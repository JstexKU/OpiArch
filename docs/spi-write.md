# OPI-010-SPI-WRITE — guarded engineering backend

[Русский](spi-write.ru.md)

**Writes remain disabled.** The independent RAM access path passed 11/11 on one reference board; no actual SPI write or restore was tested. No pinned SPI signer is enrolled and no existing SPI layout is approved. No CLI flag overrides this. Review the backend independently before enrollment or a physical test. Do not use the raw MTD write tools directly.

## Authorization

The future reviewed enrollment must pin the release/owner OpenPGP fingerprint(s) in TRUSTED_SPI_SIGNERS and install a root-controlled keyring at /usr/share/opiarch/keys/spi-release.gpg. The root-controlled approval directory holds approval.json and approval.json.sig, a detached signature. The signed JSON must bind schema 1, the exact target object from spi-audit, original_sha256 of the entire independently verified private backup, candidate_sha256 of the pinned SPI image, exact recovery_version, layout_reviewed=true, offboard_backup_verified=true, and operations ["update","restore"]. The signer must independently review existing environment/layout and erase extent, authenticate the exact candidate, and verify an off-board backup. A local manifest or SHA alone is not authorization. Do not publish private hashes or backup contents. There is no enrollment or signing command in this milestone.

## Transaction behavior

Only the observed whole NOR mtd0 (spi4.0, 16 MiB, 4096-byte erase, exact sysfs identity) and the qualified RAM Recovery version with SD root and boot and unmounted NVMe are allowed. The original backup must be root-owned/private and match device identity and signed hash. For update the current full image must equal the original backup. Restore requires the entire signed original, not a prefix; it may be used on a changed SPI. Each operation requires a fresh private pre-operation snapshot and a confirmation token bound to the exact operation, target, before/desired bytes and original backup. An advisory process lock excludes concurrent OpiArch writers; other root tools are not controlled. Do not use other MTD tools concurrently.

A future authorized operator runs write-plan with --operation update or restore, --device mtd0, --backup ORIGINAL, --approval APPROVAL. It returns blockers and a confirmation token, never writes. Only after independent review, signed authorization and explicit physical consent can the corresponding update/restore command receive the same arguments (except --operation), a new --snapshot directory and --confirm TOKEN. The TUI exposes the guarded menu; it refuses before invoking a writer if enrollment is absent. Current builds cannot execute a real transaction. Do not try to bypass this.

The backend rechecks the plan and signature after creating and syncing a full snapshot and durable journal, verifies character device and kernel MTD geometry, erases changed sectors only, preserves the partial final sector and every byte outside the update range, verifies each erase/write and the full device, closes the MTD handle and re-reads independently twice. Restore uses the full extent. No automatic retry, unlock, rollback or reboot. On any failure stop, preserve snapshot/journal, power carefully and use qualified RAM Recovery for further diagnosis; a failed write may leave the SPI unbootable. Journaling cannot guarantee recovery from power loss. Actual physical write/readback and restore require separate approval and tests; current CI uses mock data only.

[RAM Recovery qualification](ram-recovery.md)

Offline scan, unsigned template and independent review task: [layout review](spi-layout-review.md). No signer enrolled.

For pinned artifact 16177464299 the update policy is fixed to payload [0,0x1b1600), maximum erase [0,0x1b2000), preserving the 2560-byte sector tail and all remaining bytes. The two vendor FIT slots and both residual GPT arrays/headers must remain unchanged. No cleanup or GPT repair. See [owner-reported layout evidence](spi-layout-review.md#owner-reported-original-spi-evidence--2026-12-09). The original environment is unresolved; this engineering policy does not approve the layout or authorize writes.
