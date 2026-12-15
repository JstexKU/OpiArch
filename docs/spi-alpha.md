# FIX3 · Private SPI acceptance on Orange Pi 3B v2.1

Keeping working Armbian 2026.01 is fine. Public writes remain disabled. Only the bench owner performs steps 4–11. Stop on any mismatch.

## Publisher preparation

Once on the trusted signing workstation check the CI archive digest and build.json source_commit. In a fresh extracted bundle set FPR to the existing release fingerprint, ORIGINAL and IMAGE to absolute paths to the independently accepted 16 MiB original and existing u-boot-rockchip-spi.bin. Take EXPECTED from the previous full 16 MiB SHA256 record. Never derive it from a new unknown dump.

```bash
sha256sum -c SHA256SUMS &&
OPIARCH_SPI_EXPECTED="$EXPECTED" OPIARCH_SPI_ORIGINAL="$ORIGINAL" OPIARCH_SPI_IMAGE="$IMAGE" bash scripts/sign-touch-update.sh . "$FPR"
```

Transfer the complete private bundle without the dump or secret key. Ordinary package signing without these variables omits spi-release. Close Control Center on the trusted microSD with existing Pacman trust and /etc/opiarch/repository-owner.{asc,fingerprint}. From the verified directory run

```bash
sha256sum -c SHA256SUMS &&
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before ./opiarch-management-0.1.0-30-any.pkg.tar.zst ./opiarch-control-center-0.1.0-26-any.pkg.tar.zst
```

Require Verified private SPI acceptance policy. If material installation fails check package versions separately. Signatures are automatically verified against existing trust.

## 1. Local original on microSD

```bash
sudo opiarchctl bootloader backup --device mtd0
```

Require verified and board_bound and the independent full SHA256. Set B to the backup-… directory basename. Control Center offers inspection and backup through Polkit.

## 2. Independent backup

Select two distinct existing unmounted USB ext4 drives by UUID, excluding system partitions. Set COPY and LOG to their UUIDs. Require root-owned filesystem roots and no existing original directory.

```bash
lsblk -o NAME,TRAN,UUID,FSTYPE,MOUNTPOINTS
sudo install -d -m700 /mnt/opiarch-spi-backup /var/lib/opiarch-spi-ledger /var/lib/opiarch/backups
sudo mount -o rw,nodev,nosuid,noexec UUID="$COPY" /mnt/opiarch-spi-backup &&
sudo opiarchctl bootloader export-backup --device mtd0 --value "$B" &&
sudo umount /mnt/opiarch-spi-backup
```

Check verified and SHA256. Keep the independent original on a separate PC.

## 3. RAM Recovery before every write

Use stable power, verified 1c44953 kit and rkdeveloptool 1.32 on the host. Power off, remove SD and enter MaskROM via recovery USB with BOOT. In the kit directory run sudo rkdeveloptool ld. Require exactly one 2207:350a Maskrom. Release BOOT, insert trusted SD and repeat ld. If unchanged run once

```bash
sudo rkdeveloptool db opiarch-rk3566-ram-loader.bin
```

On the active local VT without SSH reset COPY and LOG. Require /dev/mmcblk1p2[/@], /dev/mmcblk1p1, no NVMe mounts and version 2026.01-opiarch-ram-recovery-1c4495317d5c+.

```bash
findmnt /
findmnt /boot
lsblk -o NAME,TRAN,UUID,MOUNTPOINTS
sudo opiarch-boot status
sudo mount -o ro,nodev,nosuid,noexec UUID="$COPY" /mnt/opiarch-spi-backup &&
sudo mount -o rw,nodev,nosuid,noexec UUID="$LOG" /var/lib/opiarch-spi-ledger &&
sudo install -d -m700 /var/lib/opiarch-spi-ledger/receipts &&
sudo sha256sum /mnt/opiarch-spi-backup/original/spi-backup.bin
```

## 4. Local consent

Match the external digest. Choose one path. In sudo opiarch-config select Check SPI update / recovery, review the plan and answer both prompts only after the checks below. If sudo assigns a PTY use sudo openvt -s -w -- /usr/bin/opiarch-config from the physical console. For CLI on a real VT set ACTION=update or ACTION=restore for step 9.

```bash
sudo opiarchctl bootloader local-plan --device mtd0 --action "$ACTION"
```

Require can_authorize=true, all checks, correct before, after, backup and range [0,0x1b2000). Public ready and writes_enabled stay false. Enter plan_token into PLAN and the returned confirmation into CONFIRM. Each is single-use for five minutes.

```bash
read -r PLAN
sudo opiarchctl bootloader local-authorize --device mtd0 --action "$ACTION" --confirm "$PLAN" --value verified-offboard-backup
```

## 5. Owner write from Bash

```bash
read -r CONFIRM
sudo opiarchctl bootloader local-execute --device mtd0 --action "$ACTION" --confirm "$CONFIRM" --value "CONFIRM-${ACTION^^}"
```

## 6. Verification

```bash
sudo sha256sum /dev/mtd0ro
```

Require readback=pass, the planned sector count and full SHA256 equal to after. On write failure or interruption keep power on and preserve /var/lib/opiarch/spi-interrupted.json and snapshot directory. Do not clear the latch or retry. A partial write requires independent RAM Recovery assessment.

## 7–11. Cold boot and return

7. After success run sudo systemctl poweroff. Once halted disconnect power and USB, cold boot microSD without the RAM loader. Check sudo opiarch-boot status and findmnt /.
8. Fully power down again, remove SD and start NVMe. Verify OpiArch U-Boot and NVMe root.
9. Repeat 3–6 with restore and the same original. Never replace the original.
10. Require sudo cmp /dev/mtd0ro /mnt/opiarch-spi-backup/original/spi-backup.bin (exit 0) and the original full SHA256. Cold boot Armbian.
11. Only after success repeat 3–6 with update and fresh consent. Public access stays closed.
