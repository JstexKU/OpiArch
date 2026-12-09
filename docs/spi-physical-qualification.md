# OPI-010-SPI — read-only physical qualification procedure

**Scope:** qualify remaining physical prerequisites on the reference Orange Pi 3B v2.1 without writing SPI or NVMe. This procedure does not authorize SPI writes, restore, signer enrollment, NVMe changes, or an Alpha/kernel/U-Boot rebuild.

The RAM Recovery access path was owner-reported 11/11 PASS on one board. That proves the tested RAM boot and read-only access path only; it does not qualify SPI mutation, power-loss recovery, or physical restore.

## Hard safety rules

- Use the locally attached HDMI display and keyboard for console checks. Power the display independently if its USB power path is shared with the MaskROM cable.
- Do not run `opiarch-boot update`, `opiarch-boot restore`, `flash_erase`, `flashcp`, `mtd_debug write`, `fw_setenv`, `saveenv`, Rockchip `wl`, `ef`, `gpt`, `prm` or any command that writes to `/dev/mtd*` or NVMe.
- Do not run an installer or repartition/repair GPT. Use only `/dev/mtd0ro` for full-chip reads.
- Do not enrol or generate a production signing key, create an owner approval, or change the write gate.
- If any expected identity, storage, or recovery check fails or is ambiguous, stop and preserve the evidence. Do not try another device node or guessed offset.

## A. Confirm the board and the exact RAM Recovery session

Run on the Orange Pi itself, at its local virtual terminal:

```sh
set -eu
printf 'MODEL: '; tr -d '\000' < /proc/device-tree/model; echo
printf 'COMPATIBLE:\n'; tr '\000' '\n' < /proc/device-tree/compatible
actual=$(tr -d '\000' < /proc/device-tree/chosen/u-boot,version)
printf 'U-BOOT: %s\n' "$actual"
test "$actual" = '2026.01-opiarch-ram-recovery-1c4495317d5c+'
root_src=$(findmnt -rn -o SOURCE --mountpoint /)
boot_src=$(findmnt -rn -o SOURCE --mountpoint /boot)
printf 'ROOT: %s\nBOOT: %s\n' "$root_src" "$boot_src"
test "$root_src" = '/dev/mmcblk1p2[/@]'
test "$boot_src" = '/dev/mmcblk1p1'
sudo opiarch-boot status
```

Expected: Orange Pi 3B v2.1 / RK3566; the exact Recovery version above; root on the microSD Btrfs subvolume and `/boot` on its FAT partition. The exact device names are those observed on the reference board. If names or mounts differ, do not relax the checks: record the difference and stop.

The DT version string is a useful runtime marker, not cryptographic attestation of the loaded image. Preserve the exact Recovery ZIP digest and CI run separately.

## B. Prove that NVMe is not mounted, swapped, or held

```sh
lsblk -e7 -o NAME,PATH,TYPE,SIZE,RO,TRAN,FSTYPE,MOUNTPOINTS,PKNAME,MAJ:MIN
printf '\nACTIVE SWAP:\n'
cat /proc/swaps
printf '\nMOUNT NAMESPACES:\n'
sudo lsns -t mnt -o NS,PID,COMMAND
```

For every distinct mount namespace/PID shown by `lsns`, inspect its mounts (replace PID with the listed representative PID):

```sh
sudo nsenter -t PID -m -- findmnt -rn -o SOURCE,TARGET,FSTYPE
```

Check block-device holders and processes:

```sh
for d in /sys/class/block/nvme0n1*/holders; do
    [ -d "$d" ] || continue
    printf '%s\n' "$d"
    find "$d" -mindepth 1 -maxdepth 1 -printf '%f\n'
done
if command -v fuser >/dev/null 2>&1; then
    sudo fuser -v /dev/mtd0 /dev/mtd0ro /dev/nvme0n1 /dev/nvme0n1p1 /dev/nvme0n1p2 || true
else
    echo 'fuser unavailable: process-consumer check incomplete'
fi
```

Expected: no NVMe mount in any namespace, no NVMe swap entry, no holders, and no unexpected process using MTD/NVMe. Adapt device names only after reading `lsblk`; never infer them. If a namespace cannot be inspected, a tool is missing, or a consumer is present, mark this gate **NOT PROVEN**.

Current backend runtime check only inspects the initial namespace's `lsblk` mountpoints. This manual check is additional evidence, not proof against a privileged process racing the check or an external writer.

## C. Verify MTD identity and read-only stability

```sh
cat /proc/mtd
for f in name type size erasesize offset dev; do
    p="/sys/class/mtd/mtd0/$f"
    if [ -r "$p" ]; then printf '%s: ' "$f"; cat "$p"; fi
done
readlink -f /sys/class/mtd/mtd0
ls -l /dev/mtd0 /dev/mtd0ro
stat -c '%F %t:%T %a %n' /dev/mtd0 /dev/mtd0ro
h1=$(sudo sha256sum /dev/mtd0ro | awk '{print $1}')
h2=$(sudo sha256sum /dev/mtd0ro | awk '{print $1}')
test "$h1" = "$h2"
echo 'Two full read-only MTD reads match; digest intentionally not printed.'
```

Expected reference topology: exactly one whole NOR `mtd0`, name `spi4.0`, size 16777216, erase size 4096, offset absent/zero as previously observed, sysfs path `/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0`. Use `/dev/mtd0ro` for reads. Do not open `/dev/mtd0` for writing.

Compare the two-read digest locally with the independently retained original 16 MiB backup. Keep the digest private; do not paste it into public issues or PRs. If the hashes differ, stop. A matching hash proves equality to that backup, not that the backup itself is a correct or independently recoverable backup.

## D. Check board-identity evidence without publishing its value

```sh
if [ -r /proc/device-tree/serial-number ]; then
    sha256sum /proc/device-tree/serial-number
else
    echo 'DT serial-number missing'
fi
```

Record the hash privately and compare it after a cold boot. Do not publish the serial or its hash. This only tests repeatability of a DT-provided value; it does not establish that the value is unique, immutable, sourced from a trusted eFuse, or bound to the physical board. Verify the source against the exact board/SoC documentation and, if possible, an independent hardware identity. Until that is established and independently reviewed, keep `QUALIFIED_SPI_BOARD_IDS = ()`.

## E. Inspect the approval-receipt persistence domain (read-only)

```sh
findmnt -T /var/lib
if [ -d /var/lib/opiarch/spi-used-approvals ]; then
    stat -c '%U:%G %a %F %n' /var/lib/opiarch/spi-used-approvals
    findmnt -T /var/lib/opiarch/spi-used-approvals
else
    echo 'SPI receipt directory is absent'
fi
```

The receipt directory must exist, be root-owned and mode 0700, and reside on persistent microSD storage—not tmpfs, NVMe, or an overlay whose persistence is unknown. Do not create the directory during this read-only pass. Absence, wrong ownership/mode, or an uncertain mount is **NOT PROVEN**.

Even if the mount is persistent, this inspection does not prove fsync/power-loss durability. A separate SD-only sentinel test may be planned later with explicit consent: create a non-approval test file in that directory, fsync the file and directory, perform a clean power cycle, verify it remains, then remove it and fsync the directory. This test must first confirm the directory is on SD. It must not use a 32-hex approval ID and must never create a real approval receipt. It is not part of this read-only procedure and does not qualify sudden power-loss behavior.

## F. Resolve the old Armbian U-Boot environment/layout blocker offline

Use the private original SPI backup on the workstation, not a live write tool:

```sh
python3 bootloader/spi-approval.py scan /path/to/private/spi-original.bin
```

The scanner is heuristic. No CRC-valid candidate at the offsets/sizes it checks does **not** prove that no environment exists.

Obtain the exact installed Armbian U-Boot package/build revision, its patched source/configuration, and any installed `/etc/fw_env.config` from the old system or its exact package. Inspect the files offline/read-only. Record at least:

- `CONFIG_ENV_IS_IN_*`, `CONFIG_ENV_OFFSET`, `CONFIG_ENV_SIZE`, `CONFIG_ENV_SECT_SIZE`;
- redundant environment settings and `CONFIG_ENV_OFFSET_REDUND`;
- `/etc/fw_env.config` device, offsets, size and redundancy;
- any vendor metadata or boot-selection data in the proposed update interval `[0x000000,0x1B2000)`.

Do not run `fw_setenv`, `saveenv`, or any environment-writing command. Do not guess offsets or infer the old build from the current Armbian recipe or the new OpiArch config. If the exact old config/package and environment backend cannot be established, the old-layout gate remains **NO-GO**. Any old environment/metadata intersecting the update interval must be explicitly preserved or migrated in a separately reviewed design.

The pinned engineering candidate has payload `[0,0x1B1600)` and a maximum update erase extent `[0,0x1B2000)`; this arithmetic is not approval to erase that interval.

## G. Local-console and backup readiness

At the physical keyboard/display session:

```sh
tty
ps -o pgid= -p $$
ps -o tpgid= -p $$
```

The backend accepts a foreground local Linux virtual terminal (`/dev/tty1`, etc.), not SSH or a serial console. Confirm the process group equals the terminal foreground group. Do not test this by starting a write command.

On the workstation, verify that the private original backup is exactly 16777216 bytes, root/user access is restricted as appropriate, its SHA256 matches the retained record, and a second copy exists on a physically separate medium. Do not upload the raw dump or its private digest to GitHub. No new backup needs to be written to the board for this procedure.

## Acceptance record and stop conditions

Record only sanitized results: board model/revision, Recovery marker, root/boot source, MTD geometry/path, whether all mount namespaces were inspected, NVMe swap/holders/consumers, whether two MTD read hashes match the private original, whether the DT identity is repeatable, receipt-directory mount/permissions, exact old U-Boot evidence availability, and local TTY result. Redact serial numbers, raw dumps, private hashes, approval data and network credentials.

Any missing or ambiguous item is **NOT PROVEN**, not PASS. Passing A–G can qualify prerequisites for a later independent decision; it cannot qualify physical SPI write/restore. Physical erase/program/readback/restore, sudden power-loss behavior and rollback remain untested and are explicitly outside this procedure. Keep `SPI_PHYSICAL_WRITE_QUALIFIED = False`, signer/board allowlists empty, PR #4 Draft, and do not write SPI or NVMe.
