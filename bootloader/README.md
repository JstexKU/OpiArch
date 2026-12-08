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
