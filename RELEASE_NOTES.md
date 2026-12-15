# OpiArch 0.1.0-alpha.1

**OPI-033 · private Alpha.** [Installation and acceptance](docs/opi-033.md). Features are frozen. Base and Touch include private AP6256. SPI writes from microSD require signed owner acceptance materials. Publication and merge await acceptance.

## Previous build history

**English** · [Русский](RELEASE_NOTES.ru.md)

First Alpha candidate for **Orange Pi 3B v2.1 (RK3566, AArch64)**. Base starts at a console. Touch starts in OpiArch Phosh. XFCE is the recommended desktop profile. GNOME and Plasma are optional.

Both images include Linux `7.3.8-opiarch-pciefix`, an Arch Linux ARM fallback kernel, U-Boot 2026.01, first-boot setup, the EN/RU Control Center, full signed Pacman updates, Btrfs snapshots and recovery tools, and encrypted backup support. Use Restic 0.20.0 or later for backup restoration. The compact update is for an existing Touch installation. Updates use the OpiArch testing channel after its signed repository is published.
The official candidate is built from a single `main` commit. The CI release kit records the exact build commit, run, artifact IDs and SHA256 in `release-inputs.json`. Base, Touch and testing use Branding 0.1.0-8.

## Acceptance

The five jobs in [CI 49188639011](https://github.com/JstexKU/OpiArch/actions/runs/49188639011) passed for commit `cf7b8550cf5117be43762298e68b05bf4b403cab`. On an installed Touch system, the signed upgrade installed Management 0.1.0-15 and Control Center 0.1.0-13 and preserved Branding and the private AP6256 package. The RTC timer was enabled and active after reboot. NTP-to-UTC write and readback reported `verified=true` with zero measured drift. The OpiArch kernel booted with zero failed systemd units. Visual acceptance of the final OPI-022 interface changes was not separately recorded.

## Known limits

- Use Ethernet for initial setup. Public images omit the private AP6256 firmware package. Owners can install it locally where permitted. The Keenetic Wi-Fi association failure remains open.
- PanVK and the independent Recovery Kit are experimental. Physical boot from a restored image, NVMe or eMMC is unqualified.
- RTC retention through complete power loss is unconfirmed.
- Public SPI writes are disabled. The release channel is testing. Stable remains unpublished.

[Installation and integrity checks](docs/installation.md) · [Touch update and private firmware](docs/touch-update.md) · [Recovery and backup](docs/backup.md) · [Hardware limits](docs/hardware-integration.md)
