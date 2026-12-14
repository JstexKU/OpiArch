# OpiArch 0.1.0-alpha.1

**English** · [Русский](RELEASE_NOTES.ru.md)

**Feature freeze. Engineering candidates only.** OPI-019 closes feature development for this Alpha. Follow-up work is limited to confirmed regressions, security, integration, packaging and documentation. Public release approval remains closed.

OpiArch targets Orange Pi 3B v2.1 (RK3566). Base boots to a console, Touch uses OpiArch Phosh, and XFCE is the preferred desktop profile. GNOME and Plasma are optional. The candidate retains the OpiArch kernel, the Arch Linux ARM fallback kernel, U-Boot and existing recovery tools. Public SPI write gates remain closed.

The frozen features include first-boot setup, the bilingual Control Center, full signed Pacman updates, Performance Manager, network and hardware settings, Btrfs snapshots and Recovery, offline NVMe/eMMC image preparation, signed testing/stable channel tooling, encrypted external backup and the independent Recovery Kit. The installed Touch can be upgraded with an owner-signed compact package bundle.

| Priority | Release disposition |
| --- | --- |
| P0 | Affected Restic releases had an unsafe restore path. The candidate requires Restic 0.20.0 or later before using the repository. Any failed package signature, changed boot ABI, loss of a source/Recovery root, or applicable unresolved critical issue blocks acceptance. Verify the exact candidate before authorizing release. |
| P1 | Current Touch still needs physical acceptance for GDM/Phosh keyboards at low logical resolutions, EDID/display, RTC and completion of staged Recovery. Verify backup and restore on independent storage. Public repository enrollment and updating await an actual owner-approved endpoint. |
| P2 | PanVK and the Keenetic Wi-Fi association regression remain experimental or unresolved. Additional boot chains, physical NVMe/eMMC boot, and booting a restored microSD require separate tests. |

Public candidates exclude the private AP6256 package while its redistribution rights are unresolved. Ethernet is the installation path. Wi-Fi and Bluetooth on AP6256 require the owner-provided package where its local use is permitted. Installing that package alone cannot establish that the Wi-Fi association regression is fixed.

See the [installation guide](docs/installation.md), [known hardware limits](docs/hardware-integration.md), [compact update](docs/touch-update.md), [recovery and backups](docs/backup.md), and [acceptance checklist](docs/alpha-acceptance.md).

## OPI-022 acceptance

Confirm that the RTC timer starts after a signed upgrade and that manual UTC synchronization succeeds after NTP. Cold-power retention still needs physical evidence. On MPI7002 verify 1024×600, a supported scale, keyboard access in GDM, unlock in Phosh and the display action on the monitor row. Clear EDID after applying it, then repeat clear after reboot if the old archive was still active. Any referenced boot files stay in place.

Recovery Kit now accepts equivalent stock mount rows with reordered rows and options, spacing and comments. Unsupported mount sources, extra mounts and changed mount semantics still require review. The archived fstab difference is unconfirmed. Keep restored SD boot experimental and outside the Alpha gate. AP6256 is available through the existing [private package procedure](docs/touch-update.md).
