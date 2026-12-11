# Read-only SPI layout and owner authorization preparation

[Русский](spi-layout-review.ru.md)

[Exact binary comparison and revised environment findings](spi-binary-comparison.md) supersede earlier uncertainties about the matched modern Armbian package in this historical evidence record. The original qualification report and physical gates remain applicable.

Exact candidate ZIP 16177464299 SHA256 da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5 inspected independently: binman root 0x1b1600 bytes, mkimage 0x8000..0x39000, FIT 0x60000..0x1b1600, erase-rounded end 0x1b2000 (exclusive). Candidate CONFIG_ENV_IS_NOWHERE=y, CONFIG_ENV_SIZE=0x1f000, CONFIG_ENV_IS_IN_SPI_FLASH unset, CONFIG_ENV_REDUNDANT unset. This is not evidence about the installed Armbian environment. Current Armbian board recipe uses upstream v2026.01 and board defconfig but its exact installed patched config and environment backend are not established; the owner-reported original image layout is recorded below. Sources: https://github.com/armbian/build/blob/main/config/boards/orangepi3b.csc and https://github.com/armbian/build/blob/main/lib/functions/compilation/uboot.sh (current recipes, not exact installed revision).

On host, run the offline scanner on the previously verified raw MTD backup: python3 bootloader/spi-approval.py scan /path/to/spi-original.bin . It emits only ranges, plausible FDT headers and CRC-valid environment candidates (no values/hashes); ranges have exclusive end. Compare with candidate extent; no match is NOT proof of absence. Obtain exact installed build .config or boot package evidence and check persistent environment backend, offsets, redundancy, sector sizes; do not use fw_setenv/saveenv or guess offsets. If available, inspect /etc/fw_env.config on the already running original OS (read-only, do not mount or write NVMe for this task). Do not publish private dumps or environment values. Require independent reviewer to reconcile original and candidate layout and approve the overwritten range, including legacy content.

For an unsigned approval template only, collect a managed private backup (existing opiarch-boot backup command) and spi-audit --device mtd0 --backup ORIGINAL output in a private file. Copy both to the trusted offline host without publishing them. Run python3 bootloader/spi-approval.py template audit.json ORIGINAL approval-template.json . Both approval flags default false; output is private and cannot pass validate_approval. No production key enrollment or signing in this milestone. After review, owner chooses dedicated key kept offline; export public key and verify full primary fingerprint independently, pin in reviewed backend commit only after explicit authorization. Use a detached signature over exact reviewed approval JSON; verify with pinned keyring, not a public key supplied alongside untrusted candidate. Separate approval required before actual SPI test. Existing verifier tested with disposable GPG key only; no real approvals generated.

[Independent review task](codex-spi-review.md)

The schema-2 template binds the update only. Board identity, expiry and unique grant ID are intentionally blank and both verification flags are false. Restore needs a separate grant tied to its exact pre-operation readback.

## Owner-reported original SPI evidence — 2026-12-09

Scope: one reference Orange Pi 3B v2.1, original 16 MiB Linux MTD backup, 4096-byte erase sectors. Evidence is the owner's console output from the offline scanner, fdtget inspection of extracted FDT headers, byte comparison of FIT slots, and GPT CRC/entry parsing. No raw dump, private hash, GPT GUID, environment value or identifying data is included. This is not a second independent examination of the raw dump. All ranges below are half-open [start,end), with byte offsets from the start of the raw MTD extent.

### Observed layout

| Range or offset | Owner-reported result |
|---|---|
| 0x008000–0x039000 | Non-erased DDR/SPL area, consistent with the new binman map; old DDR/SPL contents not independently classified |
| 0x060000–0x51a000 | Contiguous non-erased sectors containing the modern FIT and additional data; not a single FIT extent |
| 0x060000 | FIT, FDT header size 0x1200; U-Boot, six ATF entries, three DTBs |
| 0x177000 | First embedded DTB, not another FIT |
| 0x800000–0xd00000 | Two identical 0x280000-byte slots with vendor FITs |
| 0xffb000–0x1000000 | Non-erased sectors at end of flash, including a GPT entry array and header |

The modern FIT's extracted U-Boot version matches the observed ordinary boot version: 2026.01_armbian-2026.01-S127a-Pf040-H1795-Vba38-B56a7-R448a (2026-10-08). Its last declared external component fdt-3 has data-offset 0x13ca00 and data-size 0x138e0. With external data base 0x060000 + 0x1200, the computed last component end is 0x1b14e0. This is the end of the declared payload, not proof that all later bytes are unused. The first DTB is at 0x060000 + 0x1200 + 0x115e00 = 0x177000.

The FITs at 0x800000 and 0xa80000 both contain U-Boot 2017.09-g1861e3c #orangepi (2023-08-24), six ATF entries, OP-TEE, kern-fdt and fdt. Their final declared component ends at slot-relative 0x218800 + 0x3e7a = 0x21c67a; absolute ends 0xa1c67a and 0xc9c67a. Both FIT payload ranges and the entire slots [0x800000,0xa80000) and [0xa80000,0xd00000) compared equal. This establishes duplicated vendor contents, not a proven active fallback mechanism.

### GPT structures

| Header offset | Current/alternate LBA | Entry array | CRC results |
|---|---|---|---|
| 0x3ffe00 | 8191 / 1 | [0x3fbe00,0x3ffe00), 128 x 128 bytes | Header PASS; array PASS |
| 0xfffe00 | 32767 / 1 | [0xffbe00,0xfffe00), 128 x 128 bytes | Header PASS; array PASS |

The 4 MiB geometry declares usable byte range [0x4400,0x3fbe00), idbloader [0x8000,0x80000) and uboot [0x80000,0x380000). The modern FIT starts at 0x60000, inside the older idbloader partition, so this is not a reliable map for the modern boot chain.

The 16 MiB geometry declares usable [0x4400,0xffbe00), security [0x400000,0x800000), uboot [0x800000,0xe00000) and trust [0xe00000,0x1200000), followed by Android-style misc, dtbo, vbmeta, boot, recovery, backup, cache, metadata, baseparameter, super and userdata entries. Multiple entries exceed the physical 16 MiB extent; userdata starts at 0xfea00000 and has reported exclusive end 0xffbe00, i.e. inverted bounds. Valid CRCs prove stored bytes match the recorded checksums, not semantic validity. A full 512-byte-aligned signature scan reported only the two backup header offsets, not a primary GPT at LBA 1. Treat both as residual structures; their historical origin and runtime use remain hypotheses. Neither is authorization to partition or erase this NOR.

### Locked engineering strategy, not write approval

For the pinned candidate 16177464299 only:

- Payload range [0x000000,0x1b1600), 1,775,104 bytes.
- Maximum erase range [0x000000,0x1b2000), 1,777,664 bytes / 434 sectors; erase changed sectors only.
- Preserve the original 2,560 bytes [0x1b1600,0x1b2000) in the final erase sector.
- Preserve every byte [0x1b2000,0x1000000), 14,999,552 bytes. Total original bytes retained, including the final sector tail: 15,002,112.
- Both vendor slots, both GPT headers and entry arrays are outside the erase range. Unclassified data beyond the modern FIT must also remain unchanged. No whole-chip erase, cleanup, GPT repair or repartitioning for update.
- The declared old FIT end is 288 bytes before the pinned candidate end; this numerical fit is not proof of layout approval. Full 16 MiB readback must equal candidate prefix + original suffix. A separately authorized full-extent restore is a different operation and is not qualified by this evidence.

The scanner reported zero CRC-valid environment candidates at the scanned aligned offsets/sizes. That does not exclude other sizes/offsets, formats, redundancy schemes, a corrupted environment or a different storage backend. The old exact Armbian environment configuration and possible metadata inside the update area remain unresolved; the candidate's volatile environment is not evidence about the old build. Require independent Codex review and sufficient old-build/environment evidence before any signer enrollment or write authorization. No production key enrolled; layout_approved=false; physical write/restore NO-GO. No hardware writes or new image builds in this analysis.

Prior CI for b9e635c: 48220350625 (SPI, 34 tests), 48220350593 (Base/Touch firmware), 48220350580 (repository), 48220350582 (wizard), 48220350609 (Recovery freeze), 48220350705 (Alpha freeze) all completed successfully. Freeze checks skipped rebuild jobs.

Follow-up acceptance: exact original ZIP 16177464299 was downloaded and SHA256-verified (da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5). Config SHA256 6d553ec40f121f94cbee616d2681ca2478ce6fddaa5397e4e8fcb0210f00dc90; SPI binman map SHA256 814ff60f316f756f8ad73b75e8b156005fe34f47058fee0c2349aafb007d971c. Both pinned; volatile environment and exact FIT/mkimage geometry checked. Privileged file reads walk anchored descriptors, reject symlinks and untrusted ancestors, enforce bounded regular files and check metadata stability. The independent physical-write gate remains false even if keys/board identities are later populated. This is software hardening, not proof of mount isolation, trusted time/key revocation distribution, exclusive writer control, persistence or old Armbian environment. Both enrollment and physical writes remain NO-GO.

Current policy: schema 3 replaces the historical template; unsigned restore-template derives the exact before/desired hashes from two full captures. First-write qualification remains disabled. See [SPI write policy](spi-write.md).
