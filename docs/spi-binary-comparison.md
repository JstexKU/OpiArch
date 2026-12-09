# OPI-010-SPI — Armbian and OpiArch binary comparison

[Русский](spi-binary-comparison.ru.md) · [Independent comparative review task](codex-spi-comparison-review.md)

## Evidence and scope

The reference Orange Pi 3B v2.1 / RK3566 has a 16 MiB NOR, `mtd0` / `spi4.0`, with 4096-byte erase sectors. Three local 16 MiB files compared equal byte for byte: both copies of the original and the managed qualification backup. The owner's physical evidence also records two matching USB readbacks, equality with the full `/dev/mtd0ro` digest, and an off-board comparison. The earlier Radxa transport discrepancy in [RAM Recovery evidence](ram-recovery.md) applies to that earlier procedure. The later matches are owner evidence for their specific reads. Recovery passed 11/11 on one reference board, booted `2026.01-opiarch-ram-recovery-1c4495317d5c+`, and the owner reports that original SPI remained unchanged. This establishes RAM boot and read access on that board.

| Input | Exact identity |
|---|---|
| Armbian package binary | `linux-u-boot-orangepi3b-vendor 26.11.0-trunk.81`, `/usr/lib/linux-u-boot-vendor-orangepi3b/u-boot-rockchip-spi.bin`, 1,775,104 bytes, SHA-256 `b5b22e669a3c911abbdc210bbe1380eb2a955c079389f01e85c1644d36dab84f` |
| OpiArch candidate | `u-boot-rockchip-spi.bin`, 1,775,104 bytes, SHA-256 `4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12`, OpiArch build `b6de7104dadb4c4704730a9fa58937b860efccbe`, U-Boot `127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3`, rkbin `98f106532c684c1741c10d027566bfd3662a4698` |
| OpiArch candidate sidecars | Config SHA-256 `6d553ec40f121f94cbee616d2681ca2478ce6fddaa5397e4e8fcb0210f00dc90`, SPI map SHA-256 `814ff60f316f756f8ad73b75e8b156005fe34f47058fee0c2349aafb007d971c` |

The read-only Armbian microSD was already mounted. Its package binary matches **every byte** of original SPI `[0,0x1b1600)`. The OpiArch SPI binary and sidecars were extracted from the existing frozen Base Alpha archive into RAM-backed scratch and match the pinned digests. The package checksums and `opiarch-boot spi-layout` passed. The [pinned CI artifact](https://github.com/JstexKU/OpiArch/actions/runs/48225885141) is the independent source for those candidate pins. Its engineering provenance and internal hashes establish integrity. Release authentication remains open. The raw original, its private digest, GUIDs and environment values stay with the owner.

## IDB, binman and FIT

All ranges are half-open and absolute SPI offsets, unless marked as lengths. The modern container in both images is Rockchip IDB v2 (RKNS) at `0x8000`. Recomputed SHA-256 matched each IDB header and both declared entry digests in each image. The header hash covers the first `0x600` bytes. Its entries use 512-byte units and resolve to contiguous byte ranges in both actual files. Applying the older alternating 2 KiB SPI interleave to these bytes fails both component hashes. The shared OpiArch map places mkimage at `[0x8000,0x39000)` and the FIT at `[0x60000,0x1b1600)`. Its mkimage child coordinates report TPL `0x8048`, SPL `0x16848` and SPL DTB `0x374a8`. Use the decoded IDB below for raw slicing, since those child map coordinates differ from the packed component positions. An original Armbian binman map was unavailable. Its positions below come from the actual header and FDT bytes.

| Component | Absolute start Armbian → OpiArch | Length Armbian → OpiArch | Byte and structure result |
|---|---|---|---|
| TPL / DRAM initialization | `0x8800` | `0xe800` | Identical entire IDB entry. Armbian package metadata names RK3566 DDR 1056 MHz v1.21. |
| SPL IDB slot | `0x17000` | `0x22000` | Same slot, including code, DTB and padding. |
| SPL executable bytes before its DTB | `0x17000` | `0x20c90 → 0x20c60` | Changed, 113,496 differing positions over the common length. |
| SPL DTB | `0x37c90 → 0x37c60` | `0x1310` | Identical DTB moved 48 bytes earlier within the slot. |
| FIT header | `0x60000` | `0x1200` | Changed at 138 positions. Three configurations and the same default `config-1`; v2.1 uses `config-3`. Both headers have the same topology and same component starts. |
| Main U-Boot | `0x61200` | `0xd7d70 → 0xd7c98` | Changed and 216 bytes shorter. Same load/entry `0x800000`, uncompressed. |
| ATF 1–6 | `0x139000, 0x162000, 0x164000, 0x169000, 0x173000, 0x175000` | `0x29000, 0x1eec, 0x4f43, 0xa000, 0x2000, 0x2000` | All six byte-identical with identical load addresses. ATF 1 starts at load/entry `0x40000`. Armbian metadata names RK3568 BL31 v1.44. |
| FIT DTB / 3B | `0x177000` | `0x13470 → 0x13418` | Changed. Original DTB is 78,960 bytes. |
| FIT DTB / 3B v1.1 | `0x18a600` | `0x135c0 → 0x13568` | Changed. |
| FIT DTB / 3B v2.1 | `0x19dc00` | `0x138e0 → 0x13890` | Changed. End `0x1b14e0 → 0x1b1490`. |

For both modern FITs, the data-offset base is `0x61200`, all ten image starts are 512-byte aligned and all ten SHA-256 image records match the actual payloads. Each configuration loads BL31 as firmware and the main U-Boot plus the other ATF segments as loadables, with the respective board DTB. Modern FITs contain no OP-TEE node. Sorted DTS comparisons show that all three candidate DTBs remove the forced boot/always-on flags from the NPU and PCIe 3.3 V regulators, remove the NPU initial-voltage property and disable SATA at `0xfc800000`. The two packaged configs both enable NVMe PCI and Rockchip PCIe. The candidate changes boot delay 1 → 3, the Rockchip boot-mode register 0 → `0xfdc20200`, and disables DWC AHCI. These changes, the different compiler builds, and changed SPL/U-Boot require separate physical boot compatibility evidence. An unchanged TPL or ATF does not establish that compatibility. [U-Boot FIT format](https://docs.u-boot.org/en/latest/usage/fit/source_file_format.html)

## Original SPI beyond the candidate

The sector scan produced `[0x8000,0x39000)`, `[0x60000,0x51a000)`, `[0x800000,0xd00000)` and `[0xffb000,0x1000000)`. The modern Armbian FIT starts at `0x60000`. The two legacy U-Boot 2017.09-g1861e3c #orangepi FITs are at `0x800000` and `0xa80000`, with 0xe00-byte FDT headers. Both full 0x280000-byte slots match exactly. Legacy 2 has main U-Boot at `0x801000`, six ATF entries from `0x94ec00`, OP-TEE `[0x98bc00,0x9fb598)`, kernel DTB `[0x9fb600,0xa18670)` and boot DTB `[0xa18800,0xa1c67a)`. Add `0x280000` to each range for legacy 3. Legacy U-Boot length is `0x14db88`. ATF start/length pairs in legacy 2 are `0x94ec00/0x28000`, `0x976c00/0xa000`, `0x980c00/0x4f2b`, `0x985c00/0x2000`, `0x987c00/0x2000`, and `0x989c00/0x1e34`. These entries are outside the candidate and remain untouched. Their runtime fallback role is unproven.

Two additional FDT blobs outside the modern FIT were decoded independently: Orange Pi 3B at `[0x1edc00,0x1f46fb)` and Orange Pi 5 / RK3588 at `[0x209e00,0x20d19b)`. Neither is a fourth FIT. Both are outside the engineering erase cap. Other non-erased data in the large extent remains unclassified. The new FIT declares no component outside the candidate, while dependencies on unclassified data or the board boot chain cannot be excluded from this alone.

Raw GPT headers and arrays passed CRC32 recomputation using a 512-byte logical sector. The MBR sector and LBA 1 are entirely erased. A scan found exactly these two aligned GPT headers.

| Header / entry array | LBA checks and interpretation |
|---|---|
| `0x3ffe00` / `[0x3fbe00,0x3ffe00)` | 8191 / alternate 1, usable 34–8158, 128 × 128-byte entries. idbloader LBA 64–1023 and uboot LBA 1024–7167 are individually in bounds and do not overlap. The modern FIT starts inside the declared idbloader range and crosses into the declared uboot range. The 4 MiB table reflects an older geometry. |
| `0xfffe00` / `[0xffbe00,0xfffe00)` | 32767 / alternate 1, usable 34–32734, 128 × 128-byte entries. security LBA 8192–16383 and uboot LBA 16384–28671 fit. The latter covers both legacy slots. Eleven entries from trust through super exceed the chip, with trust starting inside it. userdata is inverted (8343552–32734). Ordered entries do not overlap each other. The Android-style names and extents indicate a larger-media layout was reused, but the original generator, media and runtime use remain unproven. |

Both are residual metadata, with no established active GPT or original provisioning provenance. CRC checks establish byte integrity. They cannot establish semantic validity or a boot role.

## Environment and update decision

The Armbian package records `u-boot-config-target-1` for the binary above. That file and the installed full config at `/usr/lib/u-boot/orangepi-3b-rk3566_defconfig` match byte for byte. Config SHA-256 is `60eb10cc3c36efeb5c65bd43bb4a19b2af28df730eb058d7a8284abdf689da3b`. Both modern builds have `CONFIG_ENV_IS_NOWHERE=y`, `CONFIG_ENV_IS_DEFAULT=y` and `CONFIG_ENV_SIZE=0x1f000`. SPI flash, MMC, MTD, FAT, EXT4 and other listed persistent backends and redundancy are disabled. The `nowhere` driver imports defaults and has no save callback. Presence of an environment command and the size constant supply no persistent offset. `/etc/fw_env.config` is absent on the Armbian microSD. No configured persistent SPI/MMC environment for the **matched modern Armbian build** intersects the update range. The legacy 2017.09 loader configs and any historical environment or unrelated metadata remain unclassified. [U-Boot nowhere driver](https://github.com/u-boot/u-boot/blob/127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3/env/nowhere.c)

Of 1,775,104 candidate bytes, 966,638 differ from the exact installed prefix. The first and last differing offsets are `0x80e8` and `0x1b04dd`. There are **310 changed sectors**, with first and last sector starts `0x8000` and `0x1b0000`. The outer engineering cap remains `[0,0x1b2000)`, 434 sectors, derived by rounding `0x1b1600` up to 4096. The final sector `[0x1b1000,0x1b2000)` need not be erased for this exact input pair. Its 2560-byte tail `[0x1b1600,0x1b2000)` must be preserved in every case. Bytes from `0x1b2000` to the end of NOR are outside the cap, including both GPTs, legacy slots and extra DTBs. The expected full readback is candidate prefix plus the original 15,002,112-byte suffix. An unconditional erase of the full cap would not satisfy the changed-sector strategy.

With the exact private bytes and backend sector engine on a RAM-only mock, the update touched 310 sectors. Full readback matched the intended 16 MiB. A separate full-image restore plan using the managed backup touched 310 sectors and produced a complete byte-for-byte match to the original. Fault injection after the first erase left only that sector erased and a new mock restore reproduced all original bytes. An injected out-of-range byte change failed full readback. This validates the byte transformation and backup content. NOR interruption, physical restore, actual OpiArch SPI boot, storage/console/recovery isolation and authenticated release acceptance still require evidence. **Structural integrity PASS. Bounded byte strategy and simulated recovery PASS for this exact pair. Physical compatibility and restore unqualified. Key enrollment and physical writes NO-GO.**
