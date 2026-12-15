# Changelog

**OPI-033 · private Alpha.** [Installation and acceptance](docs/opi-033.md). Features are frozen. Base and Touch include private AP6256. SPI writes from microSD require signed owner acceptance materials. Publication and merge await acceptance.

**English** · [Русский](CHANGELOG.ru.md)

## 0.1.0-alpha.1 — candidate

- OPI-020 freezes features, separates historical image inputs from new candidate receipts and records exact image audits and dependencies.
- System update plans are checked again after a required external backup. Restore requires Restic 0.20.0 or later.
- OPI-016/017 deliver signed in-place updates, EDID and boot lifecycle integration, and prepare new regular NVMe/eMMC image files.
- OPI-018 adds signed testing/stable generations, reviewed client configuration and a shared Update Manager.
- OPI-019 adds encrypted local and SFTP backups and an independent file/image Recovery Kit.

### OPI-022

- Enable the RK808 synchronization timer and verify the character device against its bound platform driver before UTC write and readback.
- Preserve supported display scaling and use an advertised fallback for a stale scale. Keep Phosh unlock controls scrollable and put display settings on the monitor row.
- Retire a managed EDID initramfs only after its active and boot references are gone. Use OK for informational dialogs.
- Accept formatting-equivalent stock fstab and use the proposed SD image capacity when validating the loader layout.

### OPI-023

- Pin the accepted Base, Touch and compact inputs to CI 49188639011. Record the signed Touch and RTC acceptance and prepare local signing for testing generation 1.
- The official candidate is built from a single `main` commit. The CI release kit records the exact build commit, run, artifact IDs and SHA256 in `release-inputs.json`. Base, Touch and testing use Branding 0.1.0-8.
