# OPI-010-SPI read-only qualification session

[Русский](spi-physical-qualification.ru.md)

The collector gathers diagnostics on Orange Pi 3B v2.1 during an existing RAM Recovery session. It produces a sanitized A–G report on stdout. It reads NOR through `/dev/mtd0ro`, queries the system and inspects existing paths. It creates no report file, backup, journal, directory, approval or key. A report cannot qualify SPI writes or key enrollment.

## Prepare on the workstation

1. Verify the pinned Recovery ZIP digest, file inventory, loader checksum and CI artifact using the [RAM Recovery instructions](ram-recovery.md). Record the verified artifact ID, CI run and observed MaskROM/DownloadBoot sequence privately.
2. On the workstation, verify that the private original SPI image is exactly **16,777,216 bytes**, has restricted access, and matches its trusted SHA256. Compare the full second copy, check its permissions and confirm it is on a **physically separate medium**. Two files or partitions on the same drive do not establish independent custody.
3. Keep the original SHA256 available for hidden keyboard entry. Optionally have the private SHA256 of the **raw DT serial-number property**, including the terminating NUL if present, collected earlier. This is a comparison reference only and differs from a normalized serial or a hardware attestation.
4. Obtain `opiarch-spi-readonly-qualification.sh` from the exact reviewed commit or the verified `opiarch-spi-local-tools` CI artifact. Check the artifact's `SHA256SUMS` on the workstation. Make the script available on the board through an existing read-only source or RAM-backed location. No package installation or internet access is required on the board.

## Run one command on the Orange Pi

From an existing **root session on the local HDMI Linux VT** in RAM Recovery, run the following command. The first path is where the verified script is available. Replace the two example data paths with the actual intended existing snapshot parent and actual snapshot path. An option can be omitted when its path is unknown. Missing objects are never created.

```sh
/bin/bash -p /run/opiarch-spi-readonly-qualification.sh \
  --snapshot-parent /var/lib/opiarch/spi-snapshots \
  --snapshot /var/lib/opiarch/spi-snapshots/reference
```

The two prompts accept hashes with echo disabled. Press Enter to skip either. Keep digests out of command arguments and shell history. Keep stdout on the terminal. The report omits raw command output, source paths supplied as arguments, serials, digests and approval/journal contents.

## Interpret the report

| Stage | What the report assesses |
| --- | --- |
| A · Recovery | Exact runtime marker, board model and compatibility, SD root/boot and closed backend gates. The runtime marker is not cryptographic attestation. |
| B · Isolation | Block inventory, swap, visible mount namespaces, bind and device-mapper backing, Btrfs members, holders and NVMe/MTD consumers. Missing or inaccessible observations are **NOT PROVEN**. This is point-in-time evidence for the visible system, not an exclusive writer lock. |
| C · NOR | Exact whole-chip identity and geometry, verified read-only character device and two complete 16 MiB reads. Comparison to the original requires a valid privately entered SHA256. |
| D · Board | Private DT reference comparison, when supplied. A match still leaves hardware source and instance binding **NOT PROVEN**. |
| E · Storage | Independently reports the intended snapshot parent, an existing snapshot, existing backend journal phase records and approval-receipt directory. It checks path ownership/permissions, symlinks and actual single-device microSD backing. Missing snapshot or journal remains **NOT PROVEN**. Power-loss durability is outside the observation. |
| F · Console | Foreground local Linux VT. SSH, serial and pseudo-terminal sessions are not suitable. |
| G · Backup | Workstation evidence required. A matching NOR digest does not independently prove a second off-board copy. |

**PASS** means the named observation succeeded, **NOT PROVEN** means evidence is incomplete, and **STOP** means a contradictory or disqualifying condition was observed. The final table preserves all three. Exit codes are 0, 1 and 2 respectively. In this workflow the overall result normally remains **NOT PROVEN** because D and G require external evidence. Missing tools or denied access are not treated as successful observations.

## Send the report and finish the session

- Share only the sanitized A–G table, overall result and open blockers printed by the collector. Keep the hashes, raw dump, approval data, board identifier and full terminal logs private.
- On the workstation, record the results of the archive/loader and independent backup checks. Keep the [original-layout comparison](spi-binary-comparison.md) scoped to the exact matched Armbian build.
- After a separately planned cold RAM Recovery boot, repeat the collector and compare the sanitized observations and private references. Confirm independent hardware identity and the exact recovery launch record. Journal and receipt durability after interruption require a separate qualification.
- Keep the physical write gate closed. The collector issues only diagnostic commands and does not change board state, enroll keys or authorize an update or restore.
