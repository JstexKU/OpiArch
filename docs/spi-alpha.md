# OpiArch Alpha SPI management

[Русский](spi-alpha.ru.md)

Armbian U-Boot 2026.01 cold-booted NVMe without a microSD on the tested Orange
Pi 3B v2.1. Keep a working compatible bootloader. Updating SPI is optional.
There is no automatic flash operation.

## FIX2 acceptance

With Management 0.1.0-29 and Control Center 0.1.0-25, select the update and
recovery checks in Bootloader and firmware in Control Center or opiarch-config.
The equivalent commands are

```bash
sudo opiarchctl bootloader local-plan --device mtd0 --action update
sudo opiarchctl bootloader local-plan --device mtd0 --action restore
```

1. Expect a report without board registration. Compare NOR identification
   (SHA256 of the first 1,775,104 bytes) with the running version from the
   device tree, which can be absent. Unknown images remain unapproved.
   Expect SPI_ALPHA_READ_ONLY, ready=false and no token. SSH cannot provide
   local VT. A normal boot is outside RAM Recovery.
2. If a new backup is needed, choose Back up SPI or run
   `sudo opiarchctl bootloader backup --device mtd0`. Check verified=true
   and 16,777,216 bytes. Keep the backup private. Copy both files into original
   on a separate USB filesystem, retaining root ownership, directory mode 0700
   and file modes 0600. Compare SHA256. Mount the USB volume read-only at
   /mnt/opiarch-spi-backup and repeat the restore plan on the system retaining
   the local receipt. board_bound=false means OTP binding was unavailable.
3. Stop here. No migration or cold boot retest is required. If SPI fails, use
   [independent RAM Recovery](ram-recovery.md) and retain the verified original.
   Alpha blocks restore writes. The engineering executor retains backup,
   bounded erase and readback. A backup alone cannot establish write readiness.

## Trust boundaries

Public preflight needs neither spi.json nor spi-admin.json. Engineering
qualification retains its original restrictions through engineering-plan,
engineering-authorize, engineering-execute and the existing transaction-plan.

Under /usr/share/opiarch/uboot, u-boot-rockchip-spi.bin and spi-policy.json
each require a detached .sig from the same trusted release key pinned in
/etc/opiarch/repository-owner.fingerprint. Missing signatures leave structural
checks available and release_verified=false. The shared policy pins model,
revision, SoC, NOR, version, candidate digest and length, erase bounds,
Recovery version and allowed full original digests. Keep private dumps and
their digests private. FIX2 ships no approved public original-state list.

sudo or Polkit authenticates local access. The five-minute, single-use write
confirmation is exercised only with fixtures. It binds the boot, board, target,
policy, operation, backup, current and desired states. Alpha blocks local-authorize
and local-execute even with valid signatures. Enabling public writes requires
separate physical qualification including local VT, OTP, RAM Recovery, isolation,
independent recovery, external backup, ledger and revalidation immediately
before writing.
