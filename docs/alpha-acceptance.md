# Alpha acceptance on Orange Pi 3B v2.1

**English** · [Русский](alpha-acceptance.ru.md)

1. Verify the current compact kit and sign its two packages with the existing owner key. Confirm the system boots `@` and its FAT32 `/boot` from microSD. Apply the [direct OPI-015 upgrade](touch-update.md). Where permitted, adopt the same four AP6256 files with the signed local package and check their hashes.
2. Check one GDM login, keyboard controls in GDM and Phosh at 960×540 and 1024×600, display orientation and touchscreen mapping. Exercise the EDID change and cancellation if used. Observe RTC/NTP behavior across a cold boot and an offline start.
3. Inspect the original boot entry and both roots, complete the old staged Recovery using the agreed workflow, confirm user files and return to the original entry. Preserve the reference NVMe and local snapshots.
4. Make a Complete backup on independent USB storage or SFTP. Verify it and extract a control file. Prepare a new `.img` on gigarch. Schedule any boot of a restored microSD as a separate approved test.
5. After the owner publishes an approved signed generation, review and enable its channel. Check a full update, its log and the local snapshot. If mandatory external backup is enabled, verify that an unavailable repository blocks the transaction.
6. On spare microSD, use Ethernet to finish first boot of the exact candidate. Check expansion, login, Control Center and the fallback boot entry. Public images omit owner-supplied AP6256. Physical NVMe/eMMC and SPI are outside this run.

If a step fails, record its stage, package versions, Control Center message and redacted `opiarchctl diagnostics report --format txt` output. Remove credentials, network identifiers, user names and private files before sharing. Capture the selected Extlinux entry and console error for failures to boot. See [Recovery](backup.md) and [installation](installation.md).
