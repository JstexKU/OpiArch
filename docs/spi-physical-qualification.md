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

Before starting the session, verify the Recovery artifact on the workstation using the exact ZIP digest, validated file inventory and loader checksum in [RAM Recovery](ram-recovery.md). After the session, retain privately the loader verification, MaskROM/DownloadBoot operator record and the matching runtime marker. A matching DT marker alone is **NOT PROVEN** for provenance. Read-only evidence may confirm the observed boot route; cryptographic attestation of the running chain remains a separate requirement.

## B. Inspect NVMe and MTD consumers in the Recovery session

```sh
lsblk -e7 -o NAME,PATH,TYPE,SIZE,RO,TRAN,FSTYPE,MOUNTPOINTS,PKNAME,MAJ:MIN
cat /proc/swaps
readlink /proc/self/ns/mnt /proc/1/ns/mnt
sudo lsns -t mnt -o NS,PID
```

For each distinct namespace, enter it read-only using a numeric representative PID from the inventory. Compare mount major/minor numbers and their device ancestors against the complete NVMe inventory, including mapper devices and bind mounts:

```sh
sudo nsenter --target PID --mount -- findmnt -rn -o MAJ:MIN,SOURCE,TARGET,FSTYPE
```

For each exact NVMe device or partition identified above, substitute its kernel name for `KERNEL_NAME` and its path for `DEVICE_PATH`:

```sh
find /sys/class/block/KERNEL_NAME/holders -mindepth 1 -maxdepth 1 -print
sudo fuser -v -- DEVICE_PATH /dev/mtd0 /dev/mtd0ro
```

PASS for the observed session requires no NVMe-backed mount or swap, no holders and no unexpected consumers, and a complete inventory without inspection errors. Distinguish an empty result from an unavailable tool, inaccessible namespace, disappearing PID or device; such gaps are **NOT PROVEN**. The backend checks only the mount view of its calling process. This inspection is point-in-time evidence. Exclusive writer isolation remains **NOT PROVEN**.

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
h1=$(sudo sha256sum /dev/mtd0ro) || exit 1
h2=$(sudo sha256sum /dev/mtd0ro) || exit 1
test -n "$h1" && test -n "$h2" || exit 1
test "$h1" = "$h2"
echo 'Two full read-only MTD reads match; digest intentionally not printed.'
```

Expected reference topology: exactly one whole NOR `mtd0`, name `spi4.0`, size 16777216, erase size 4096, offset attribute absent, as required by the current backend, sysfs path `/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0`. Use `/dev/mtd0ro` for reads. Do not open `/dev/mtd0` for writing.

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

## E. Inspect snapshot, journal and approval-receipt storage

Set `snapshot_parent` to the intended existing snapshot parent on the qualified SD. The journal lives inside the snapshot directory. Inspect the existing parent and receipt directory without creating anything:

```sh
snapshot_parent=/path/to/existing/snapshot-parent
receipt=/var/lib/opiarch/spi-used-approvals
findmnt -rn -T / -o SOURCE,FSTYPE,MAJ:MIN,TARGET
for directory in "$snapshot_parent" "$receipt"; do
    if [ ! -d "$directory" ] || [ -L "$directory" ]; then
        printf 'NOT PROVEN: %s\n' "$directory"
        continue
    fi
    namei -l -- "$directory"
    stat -c '%u:%g %a %F %n' -- "$directory"
    findmnt -rn -T "$directory" -o SOURCE,FSTYPE,MAJ:MIN,TARGET
done
```

Storage location PASS requires each existing directory to resolve through root-owned, non-writable-to-others, non-symlink ancestors to the intended persistent SD filesystem. The receipt directory must be root-owned and private (0700). Confirm the underlying physical device using the complete inventory from B. A missing directory, ambiguous mapping, tmpfs, multi-device filesystem with uncertain backing, overlay or NVMe is **NOT PROVEN**. Mount and ownership checks establish location only. Journal and receipt survival after interruption or loss of power remains **NOT PROVEN**.

## F. Check remaining original SPI layout questions offline

The exact modern Armbian package config matched to the original prefix has `CONFIG_ENV_IS_NOWHERE=y` and no persistent SPI/MMC environment. See the [binary comparison](spi-binary-comparison.md). Keep this finding scoped to that build. Legacy FIT environment settings and other unclassified bytes remain open. The local heuristic scan below reports candidates without publishing environment values. An empty result cannot establish that historical environment or metadata is absent.

```sh
python3 bootloader/spi-approval.py scan /path/to/private/spi-original.bin
```

PASS for the matched modern config requires the package-to-prefix match and exact packaged configuration. Mark legacy dependencies **NOT PROVEN** where evidence is incomplete. Keep the candidate payload `[0,0x1B1600)` and the erase cap `[0,0x1B2000)`. Preserve unknown data and both legacy slots outside the cap.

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

| Check | PASS condition for the observed session |
| --- | --- |
| A · Recovery | Exact files and launch record checked. Version and root/boot sources match. |
| B · NVMe and MTD | Complete inventory with no unexpected consumers. |
| C · NOR | One whole NOR with the expected geometry and both read hashes matching the private original. |
| D · Board | Hardware identity source established and linked to this unit. |
| E · Storage | Snapshot, journal and approval receipts resolve to qualified SD storage. |
| F · Layout | Evidence applies to the exact installed build. Unknown historical dependencies are recorded separately. |
| G · Console and backup | Local foreground virtual terminal and verified copy on a separate physical medium. |

Record only sanitized results: board model/revision, Recovery marker, root/boot source, MTD geometry/path, whether all mount namespaces were inspected, NVMe swap/holders/consumers, whether two MTD read hashes match the private original, whether the DT identity is repeatable, receipt-directory mount/permissions, exact old U-Boot evidence availability, and local TTY result. Redact serial numbers, raw dumps, private hashes, approval data and network credentials.

Any missing or ambiguous item is **NOT PROVEN**, not PASS. Passing A–G can qualify prerequisites for a later independent decision; it cannot qualify physical SPI write/restore. Physical erase/program/readback/restore, sudden power-loss behavior and rollback remain untested and are explicitly outside this procedure. Keep `SPI_PHYSICAL_WRITE_QUALIFIED = False`, signer/board allowlists empty, PR #4 Draft, and do not write SPI or NVMe.
