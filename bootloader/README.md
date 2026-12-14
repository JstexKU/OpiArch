# bootloader — OPI-004

Scope agreed for Alpha: support Orange Pi 3B v2.1 with a board-specific reproducible U-Boot build/package (proposed name uboot-opiarch), boot menu and an explicit update/recovery utility (proposed name opiarch-boot). The reference uses Armbian U-Boot 2026.01 in SPI; inspect exact source revision/configuration and Rockchip DDR/TPL/BL31 dependencies before selecting a candidate. Do not assume another board revision or arbitrary existing firmware is compatible. Derive build and licensing from pinned upstream/Armbian inputs; no redistribution of raw personal SPI backups.

## Implementation block

- Build and preserve signed/checksummed, board-specific SPI and SD/eMMC bootloader artifacts where supported. Verify their layout and provenance; do not reuse one medium's image for another.
- Read-only inventory and compatibility check: board model/revision (require user confirmation if not reliably detectable), current bootloader version when reliable (otherwise report unknown), target medium, SPI geometry/partition layout, boot chain, and available recovery. Refuse unknown or unsupported hardware/layout.
- Utility status/check/backup/update/restore/menu operations, initially console based, with a dry-run plan. Keep local backup, digest and target identity; verify backup is readable and recovery can actually access the device. Never upload user SPI contents.
- Updates are explicitly authorized and use a pinned, authenticated candidate for the selected board and medium. Pacman upgrades may install firmware files but must never trigger SPI/eMMC/raw disk flashing automatically. Check power/recovery readiness, require explicit target selection and final confirmation; validate image fit and flash layout before write, verify readback. On mismatch stop, report recovery instructions; do not promise automatic recovery from power loss. Unknown/unsupported environment layout is a blocker for writes.
- Keep a bootable recovery SD and documented board-specific recovery path (including MaskROM where applicable) independent of the installed NVMe system. A bad SPI loader may prevent normal SD boot, so prove recovery before first SPI update on physical hardware. Never write the owner's existing SPI without explicit consent.
- Reuse extlinux; verify menu, NVMe and SD boot. HDMI/USB input if the chosen build supports them; touch and sophisticated automatic rollback remain enhancements, not mandatory for the first usable alpha.

## Lean acceptance

One focused CI for build and utility tests (mock devices, invalid target, wrong signature/board/layout, backup/readback failure, no implicit writes), followed by one consolidated physical acceptance on approved spare media: boot candidate, verify NVMe and SD recovery, confirm backup/restore procedure and approved update/readback before offering the write operation publicly. Reuse evidence; repeat only affected checks after changes. No destructive tests on the reference installation. Until these gates pass, ship only read-only functionality and clearly label update as unavailable/experimental. No implementation or physical flash has happened in this documentation commit.

References:
- https://github.com/armbian/build/blob/main/config/boards/orangepi3b.csc
- https://docs.u-boot.org/en/stable/board/rockchip/rockchip.html
- https://docs.armbian.com/build-framework/switches/kernel-uboot/
- [Kernel lifecycle and recovery](../docs/kernel-lifecycle.md)

## Installer integration

The SD image is the initial working system. First-boot configuration precedes the optional explicit U-Boot update and storage migration. Verify SD boot override/recovery when existing SPI or eMMC firmware is incompatible; the updater inside Linux cannot fix firmware that prevents Linux from booting. For each target, validate the boot chain before exposing migration. See [SD-first installer](../installer/README.md).

## First candidate implementation

Mainline U-Boot v2026.01 pinned at 127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3, orangepi-3b-rk3566_defconfig (upstream runtime board revision selection). Armbian rkbin pinned at 98f106532c684c1741c10d027566bfd3662a4698; RK3566 DDR 1056MHz v1.21 and RK3568 BL31 v1.44 match the Armbian family defaults inspected for this candidate. This is not a byte-for-byte reconstruction of the reference SPI image or Armbian's patched build. Git revisions and firmware blob IDs are pinned, not independently signature-authenticated; release source/licensing and signing gate remains open. Build changes bootdelay to 3 seconds. Separate binman SD/eMMC and SPI artifacts plus layout, config, firmware input hashes (no standalone vendor blobs), license notices, source archive and SHA256SUMS; no generated binaries committed. `python3 bootloader/opiarch-boot.py status` inspects local board/storage; `check DIRECTORY --medium spi` (or sd-emmc) checks local candidate integrity; `plan` reports compatibility and blocked status. No authenticated release or write backend yet; update/restore fail closed. Backup, package integration, boot menu validation and guarded flash/recovery remain subsequent implementation work. Physical board untouched.

Rockchip binary license in the pinned Armbian rkbin tree prohibits standalone redistribution; retain only input hashes and source references, not separate vendor binaries. Board-specific combined candidate images are for qualification; public release remains subject to license review. Upstream Rockchip binman maps are emitted at build time (`simple-bin.map`, `simple-bin-spi.map`); the images do not contain an fdtmap for post-build `binman ls`.

## Package and guarded lifecycle

Build CI 48080143563 passed for b6de7104dadb4c4704730a9fa58937b860efccbe; artifact 16177464299 (ZIP SHA256 da23a481cb4a577ec7b019e8f8a10a5c742ab22c65981e98b51507d8288cd6b5). Package workflow reuses exact images, verifies provenance and hashes, builds only uboot-opiarch-2026.01-1-aarch64 in native ARM64 and tests Pacman install/reinstall/remove without host devices. Installed files are under /usr/share/opiarch/uboot, /usr/share/licenses/uboot-opiarch and /usr/bin/opiarch-boot; no package install scripts/hooks, no /boot files, no flash. Corresponding source archive remains in the original candidate preserved alongside the package. Candidate is unsigned, not a public release.

`opiarch-boot status`, `opiarch-boot check --medium spi`, `opiarch-boot backup --device mtdN --output NEW_DIRECTORY` and `opiarch-boot plan --medium spi --device mtdN --backup DIRECTORY` (use an explicit positively identified target; do not assume mtd0). Backup reads only the selected NOR MTD character device, verifies identity, size and repeated read/digest, uses a new private local directory, rejects wrong board/non-NOR, and records the exact extent, not necessarily whole flash. Never upload backups. Incomplete backups lack verified metadata. Store backup on separate recovery-accessible media; actual restoration access remains a physical gate. SD/eMMC raw writes remain installer-specific.

Update preflight checks board, medium, fit, exact layout approval and backup/current-content match. No approved layouts or trusted release signing key yet. Tests simulate the erase/write/readback protocol with an injected fake backend, including failed authorization, geometry, changed target and readback. This is not a production flash implementation: update/restore remain blocked with no CLI override until authenticated artifacts, exact layout/environment and proven independent recovery are available. No physical writes or backup of the reference device performed. Package CI 48083793919 and build CI 48083794032 passed, including 7 utility tests and package lifecycle. Accepted package artifact 16179375482, ZIP SHA256 e8cd3b4f3414e3e192589ab9abdfdb95001ba555062c899cf16f09c20e59a2a5. Software acceptance complete for implemented features; physical gates and live write backend remain open. The container setup emitted a nonfatal sshd restart hook warning because systemd was not PID 1.

## OPI-010-SPI qualification

Owner reported two matching full 16 MiB SPI reads and an independently transferred matching backup. Installed prefix differs from pinned candidate; actual boot source and independent recovery are not established. Original candidate 16177464299 is reused without rebuilding U-Boot. New spi-layout, spi-audit and restore-plan commands verify exact pinned image/map/config, compare current SPI twice and compute erase-rounded intended bytes and full readback hash; update/restore remain blocked. Tests exercise full restore with an injected NOR backend only. Configurator exposes read-only audit and explicit local verified backup. No live MTD write backend enabled; do not flash until independent recovery and layout/authentication are approved. Frozen Alpha images remain tied to 8f8885a; SPI tooling is a separate qualification overlay, not physically accepted. Keep backups private.

## OPI-010-RECOVERY / SPI-WRITE
Independent RAM boot and normal return passed on the reference v2.1 board. See [RAM recovery](../docs/ram-recovery.md) and [guarded SPI transaction](../docs/spi-write.md). Live operation remains blocked until signed approval, layout review and owner authorization; no physical write/restore has been tested.
