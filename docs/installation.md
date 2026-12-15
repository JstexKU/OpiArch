# OpiArch installation — microSD to NVMe/eMMC

**OPI-033 · private Alpha.** [Installation and acceptance](opi-033.md). Features are frozen. Base and Touch include private AP6256. SPI writes from microSD require signed owner acceptance materials. Publication and merge await acceptance.

## Previous build history

OPI-025 prepares OpiArch-only boot for new public images. Existing installations retain their configured boot entries. Public Base and Touch await a verified ARM64 libxml2 replacement and completion of the corresponding-source set.

**English** | [Русский](installation.ru.md)

Target: Orange Pi 3B **v2.1**, RK3566, AArch64. This is the installation guide for private engineering qualification, not an announcement of a public release. The microSD images passed automated checks but physical boot is still pending. The final physical migration/flash stage is deliberately disabled in the current software; the guide describes the supported preparation and the intended remaining steps without bypassing the safeguards.

## 1. Choose the image and prepare equipment

| Edition | Contents | Raw image | Recommended microSD |
| --- | --- | --- | --- |
| Base | CLI, SSH, first-boot wizard | 5 GiB | 16 GB or more |
| Touch | Base + Phosh/Phoc, GDM, Control Center, audio/touch support packages | 8 GiB | 16 GB or more |

Touch is recommended for the first qualification. A nominal 8 GB card is too small for an 8 GiB raw image. Use a spare card and card reader, stable board power supply, HDMI display, keyboard, and preferably Ethernet on an isolated LAN. Keep the existing working media and backups. On the preparation PC use a filesystem supporting files larger than 4 GiB (not FAT32); allow at least 20 GiB free for downloads and extraction. Do not mount or boot two identical clones together: their filesystem IDs are duplicated.

For Alpha acceptance, choose Base or Touch from the **same successful Management run** on the Draft PR #11 branch. Compare the ZIP SHA256 with the Actions artifact metadata before unpacking. Compare the `.img.zst` hash with the separate engineering checksum kit, then verify the inner `SHA256SUMS`. Check the commit in `git-commit.txt` and `candidate-build.json`. Rename the ZIP to `opiarch-touch.zip` or `opiarch-base.zip` for the examples below. [Management runs](https://github.com/JstexKU/OpiArch/actions/workflows/management.yml)

## 2. Prepare the image on Linux

On Arch Linux install unzip and zstd if missing (use a normal full system upgrade, not a partial upgrade): `sudo pacman -Syu --needed unzip zstd`. On Debian/Ubuntu: `sudo apt update && sudo apt install unzip zstd`. These commands apply to the preparation PC, not the Orange Pi candidate. If already installed, skip.

Open a terminal in the download directory. The following commands work in Bash and fish; run the ZIP hash command first and compare with the Actions artifact digest **before continuing**. Use a fresh extraction directory. Stop if any command fails.

```sh
sha256sum opiarch-touch.zip
unzip opiarch-touch.zip -d opiarch-touch
cd opiarch-touch
sha256sum -c SHA256SUMS
zstd -t opiarch-touch-aarch64.img.zst
zstd -d opiarch-touch-aarch64.img.zst -o opiarch-touch-aarch64.img
ls -lh opiarch-touch-aarch64.img
```

For Base substitute base for touch throughout. The raw .img must be 8,589,934,592 bytes (Touch) or 5,368,709,120 bytes (Base). Check with `stat -c %s opiarch-touch-aarch64.img`.

### Recommended: graphical writing tool

Download [balenaEtcher](https://etcher.balena.io/) for your host architecture. Insert the spare microSD. Select **Flash from file** and the extracted .img (not the ZIP or rootfs), then **Select target** and positively identify the card by capacity/model. Remove unrelated removable drives if practical. Confirm Flash only after checking the destination. Wait for writing and validation to finish, then safely eject. No preliminary formatting is needed.

### Optional: Linux terminal writing

Only for an experienced operator with an explicitly approved spare card. The following is an example, not a device assignment. List disks before and after inserting the card:

```sh
lsblk -dp -o NAME,SIZE,MODEL,TRAN,RM,RO
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS
```

Identify the whole card (e.g. /dev/sdX or /dev/mmcblkN), not a partition. Verify it is not the PC system disk, a working Orange Pi disk, or any device with valuable data. Unmount each mounted partition of that card individually using the actual partition path. Do not blindly unmount other devices. Confirm the card is large enough and has no mounted descendants. If uncertain, use Etcher or stop.

After manually substituting the verified whole-device path for /dev/REPLACE_WITH_SPARE_SD, run:

```sh
sudo dd if=opiarch-touch-aarch64.img of=/dev/REPLACE_WITH_SPARE_SD bs=4M status=progress conv=fsync
sync
```

This overwrites the entire selected card. Do not run it with the placeholder or guess a device name. Stop on errors. Before removing the card, if the system auto-mounted its new partitions, unmount them again. To verify the written bytes, with no mounted partitions, run `sudo cmp -n 8589934592 opiarch-touch-aarch64.img /dev/REPLACE_WITH_SPARE_SD` (Base: 5368709120 and the Base filename). Exit status 0 means the image bytes match; a mismatch means do not boot the card. Do not verify after first boot, because the system legitimately changes.

## 3. Prepare the image on Windows 10/11

Install current [7-Zip](https://www.7-zip.org/) (with .zst extraction support) and [balenaEtcher](https://etcher.balena.io/). The commands below assume 64-bit 7-Zip in its default Program Files directory. Use an NTFS or exFAT working directory with sufficient free space. You do not need WSL or Linux filesystem drivers.

Open PowerShell in the download directory. Verify the ZIP hash against the Actions artifact digest first, then extract in a new directory. Run each step separately; do not continue on a mismatch.

```powershell
Get-FileHash .\opiarch-touch.zip -Algorithm SHA256
& "$env:ProgramFiles\7-Zip\7z.exe" x .\opiarch-touch.zip -oopiarch-touch
if ($LASTEXITCODE -ne 0) { throw "ZIP extraction failed" }
Set-Location .\opiarch-touch
Get-FileHash .\opiarch-touch-aarch64.img.zst -Algorithm SHA256
```

Check the compressed image hash against the engineering checksum kit. Verify the full inner checksum list, test the compressed file and extract it:

```powershell
Get-Content .\SHA256SUMS | ForEach-Object {
    if ($_ -notmatch '^([a-fA-F0-9]{64}) [ *]([A-Za-z0-9_.-]+)$') {
        throw "Unexpected checksum line: $_"
    }
    $expected = $Matches[1]
    $file = $Matches[2]
    $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    if ($actual -ne $expected) { throw "SHA256 mismatch: $file" }
    Write-Output "OK: $file"
}
& "$env:ProgramFiles\7-Zip\7z.exe" t .\opiarch-touch-aarch64.img.zst
if ($LASTEXITCODE -ne 0) { throw "Zstandard test failed" }
& "$env:ProgramFiles\7-Zip\7z.exe" x .\opiarch-touch-aarch64.img.zst
if ($LASTEXITCODE -ne 0) { throw "Image extraction failed" }
(Get-Item .\opiarch-touch-aarch64.img).Length
```

Expected raw length: Touch 8589934592 bytes; Base 5368709120 bytes. For Base replace touch with base in every filename and directory. Alternatively use 7-Zip's graphical extraction twice (ZIP then IMG.ZST), but still perform both SHA256 checks and the inner inventory verification.

Insert the spare microSD and open Etcher. Choose **Flash from file** → extracted .img → **Select target** → the verified SD card → **Flash**. Confirm the capacity/model, not a drive letter alone. Wait for validation. Windows may offer to format unknown Linux partitions: **cancel**, do not initialize or repair the card. Safely eject it. No Windows boot files, FAT formatting, copying files to a drive letter, or Raspberry Pi OS customization is needed.

## 4. First boot on the board

1. Shut down the board and disconnect power before attaching/removing media. Preserve the existing working NVMe; disconnect it for the first SD-only qualification if practical and explicitly approved. Do not erase SPI/eMMC or change bootloader settings blindly.
2. Insert the prepared microSD, connect HDMI, keyboard, and optionally isolated Ethernet; apply power. Observe the actual boot menu/console. Select OpiArch patched kernel if offered. Existing SPI/eMMC firmware may take precedence; if the card does not boot or root is the wrong disk, stop and inspect the boot chain (HDMI/UART). A successful Linux boot alone does not establish which U-Boot ran.
3. Local tty1 should start the administrator wizard. There is no universal enabled root password. Create a temporary administrator with a unique username and password of at least 12 characters. Do not enable the shared root bootstrap for this test. Log in as that administrator.
4. Run `sudo opiarch-firstboot configure`. For the first run use the preinstalled desktop (phosh for Touch, cli for Base) and empty additional groups so no network installation is requested. Enter hostname, UTF-8 locale (e.g. en_US.UTF-8), timezone (e.g. UTC or Europe/Helsinki), console keymap (us or an installed keymap), then APPLY. Reboot with `sudo reboot`. If interrupted, resume the wizard from console or the configured administrator; do not rearm root access.
5. Check the actual root and boot devices, expansion, kernel and services using the commands below. Expect AArch64, 7.3.8-opiarch-pciefix, root Btrfs /@ and FAT /boot on the same SD. The expansion service should grow the original SD root to available capacity, leaving boot intact. If it reports that the kernel partition size could not be updated, one reboot may allow retry; inspect the service log first. Do not manually repartition.

```sh
uname -m
uname -r
tr -d '\000' < /proc/device-tree/model; echo
findmnt -no SOURCE,FSTYPE,FSROOT /
findmnt -no SOURCE,FSTYPE /boot
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS
df -h / /boot
sudo btrfs filesystem usage /
systemctl --failed --no-pager
systemctl is-active NetworkManager sshd
systemctl get-default
opiarch-desktop status
```

Check `sudo test -f /var/lib/opiarch/sd-expanded && echo "SD expanded"` and `sudo test -f /var/lib/opiarch/setup-complete && echo "Setup completed"`. For errors: `sudo journalctl -b -u opiarch-expand.service --no-pager`.

## 5. Network, SSH and desktop

### Headless setup

On Linux or in WSL with the boot volume mounted, run `bash scripts/prepare-ssh-bootstrap.sh /path/to/OPIARCH_BOOT` before first boot. The helper prompts twice and writes only a SHA-512 crypt hash. Eject the card, boot on a trusted local network, and obtain the address from the router. Verify the SSH host key through a trusted channel. Connect with `ssh -t root@BOARD_IP` to create the administrator, then reconnect under that account. Use `sudo opiarch-firstboot configure` to continue interrupted setup. The shared bootstrap uses its existing separate opt-in.

The RTC service responds to a recent timesyncd synchronization marker. The verified timestamp can advance the clock at the next offline boot. An offline floor is approximate and does not establish current network synchronization.

Use `ip -br addr` or the router's DHCP table to identify the test board address. From Linux or Windows PowerShell use the OpenSSH client: `ssh YOUR_ADMIN@BOARD_IP`. Replace both placeholders; verify the host key independently using the local console before accepting it (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the board). If the key changes after reflashing, verify the new key; never disable host-key checking. Test password-protected sudo using `sudo -v`; root SSH should be refused. For first qualification keep Internet access disabled and do not install extra packages. Wi-Fi can be configured locally with NetworkManager's `nmtui` if available, or through Phosh, when needed; never publish credentials.

Touch: select Phosh at GDM login, test keyboard, touchscreen, display, audio and Control Center. GNOME session components are installed as Phosh dependencies; Phosh remains the default. Base stays in CLI. Profiles and presets:

```sh
opiarch-desktop presets
opiarch-desktop plan --profile phosh
opiarch-desktop status
```

Server = CLI, Tablet = Phosh, Desktop = Xfce. Plasma/GNOME/Xfce are experimental optional profiles; selecting one may require additional packages. For the first run avoid installations. Later, on an approved test system with resolved security gates and working signed upstream repositories, the explicit `--install` option permits a full signed upgrade with selected packages. Do not use partial upgrades or bypass signature checks.

On Touch, test console fallback using `sudo opiarch-desktop apply --profile cli --confirm`, then reboot. Restore Phosh using `sudo opiarch-desktop apply --profile phosh --confirm` and reboot again. These commands apply already-installed profiles and do not start a package download. If graphical login fails, try local tty or SSH and return to CLI. Record cold boot and the OpiArch diagnostic entry from the boot menu. Verify NVMe boot separately.

## 6. Choose where to keep the configured system

If SD meets your needs, stop here; no storage migration is necessary. For NVMe/eMMC, first pass SD qualification. Power off before attaching a spare target. Back up any target contents to separate media. Avoid the reference drive. Boot back from the verified SD and confirm its root and boot paths. Keep target partitions unmounted. Read-only inspection:

```sh
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,MODEL
opiarch-boot status
opiarch-boot check --medium spi
sudo opiarch-install plan
```

For one explicitly selected device, use the stable path from `by_id` with `opiarch-install plan --target /dev/disk/by-id/ID`. Repeat with `--recheck-token TOKEN` to verify that the disk sequence, identity and partition layout still match. This operation reads device metadata and leaves the disk untouched.

The plan lists eligible unmounted NVMe or eMMC targets with size and medium. A target name is not proof of boot compatibility. After identifying the exact device, you may inspect one candidate with `sudo opiarch-install plan --target /dev/ACTUAL_TARGET` (replace placeholder). For eMMC, also use `opiarch-boot check --medium sd-emmc`. Never assume /dev/mmcblk0 is SD or /dev/nvme0n1 is a spare disk.

| Target | Boot requirement |
| --- | --- |
| NVMe | Compatible external SPI firmware capable of loading the NVMe boot volume. No loader in NVMe reserved gap. |
| eMMC | Validated SD/eMMC combined loader in user-area reserved gap; never write eMMC boot partitions. |
| microSD | Keep as recovery medium; existing firmware boot order may require a validated override. |

Current `opiarch-install migrate` explicitly exits 2: physical writes are disabled. `opiarch-boot update` and `restore` are also unavailable. A verified backup alone is not proof of recovery. Do not substitute manual SPI erases or raw copying of SD to NVMe, because boot path and filesystem identity differ.

## 7. Advanced engineering: prepare a new migration image (optional, not a physical install)

The reusable offline tool passed native ARM64 file-image tests for NVMe/eMMC (CI [48112143420](https://github.com/JstexKU/OpiArch/actions/runs/48112143420)). This is a separate recovery-host procedure, not embedded in the current SD image and not a supported live migration. It needs a dedicated native AArch64 Linux recovery host with Bash, Python 3, rsync, util-linux/losetup/mount, udev, gdisk/sgdisk, dosfstools, btrfs-progs, coreutils and working loop mounts/chroot/unshare. Do not run on the live source SD, an x86 PC or ordinary Windows/WSL. It executes trusted OpiArch ARM64 userspace to rebuild initramfs; never use an untrusted image.

After clean shutdown, acquire a full **offline regular-file backup image of the configured test SD** on separate private storage, using an imaging tool's read/backup function, or a separately approved read-only disk capture. It must include the complete GPT, loader gap and both partitions, not just files or rootfs. Do not upload it: it contains administrator identity, keys and settings. Verify the copy and ensure the source file has no mounted loop attachments. The target must be a new regular file, not /dev/... or an existing file. The tool requires target image capacity at least source image capacity + 512 MiB, even when actual used space is small. A 32 GiB target file is only an example for a smaller source SD; inspect exact sizes and free space. Do not use 32 if the source is 32 GiB. Keep space for the original backup and new image.

Example (replace paths and size; stop if prerequisites fail):

```sh
git clone https://github.com/JstexKU/OpiArch.git
cd OpiArch
git checkout 61595b588143939e0e1f49a99e20e54432cdbf05
sudo bash installer/migrate-offline-image.sh nvme /path/to/configured-sd.img /path/to/new-nvme.img 32 --confirm-new-image
```

For an eMMC **file-image** model substitute emmc and a distinct new output path. The tool copies all five Btrfs subvolumes and boot data, preserves accounts/files/permissions/ACLs/xattrs, generates new target GPT/filesystem IDs, updates fstab/extlinux, disables SD-only expansion, and regenerates both initramfs. It validates the source hash unchanged and only creates a new file upon successful checks. Read [installer design](../installer/README.md) for limitations (trusted source, standard fstab/extlinux, accepted kernel versions, no extra subvolumes). The file is not a physically accepted target. Do not flash it to a real disk until the corresponding write/recovery procedure is implemented and approved.

## 8. Final migration and recovery — pending OPI-010

The intended final flow is: verify the independent recovery path and bootloader → identify spare destination and explicitly approve erasure → transfer configured system offline with new IDs → verify boot files/initramfs and readback → power off → boot the new target through validated firmware → verify both root and /boot actually reside on that target → test existing administrator, data, SSH, desktop, reboot and fallback → retain the original SD offline for recovery. Do not boot both configured copies as independent systems with duplicated machine/SSH identities. A physical update, migration or rollback is not accepted yet; no supported real-target write command is provided in this version. Use the SD installation until that gate passes.

## 9. Troubleshooting and test results

| Symptom | Action |
| --- | --- |
| Hash mismatch / extraction error | Stop, download again; check free space and filesystem size limit. |
| No card in writer | Reinsert reader; check device identity, not a different drive. |
| Windows asks to format | Cancel. Btrfs is not a native Windows filesystem. |
| No SD boot or wrong disk | Power off, retain working media, inspect firmware/boot order via console/UART. Do not erase SPI. |
| Expansion failed | Inspect opiarch-expand.service; do not manually resize partitions. |
| Root SSH denied | Expected; use console wizard and administrator account. |
| Phosh not starting | Use console/SSH, inspect failed units, select CLI profile. |
| No eligible NVMe/eMMC | Verify power-off attachment, detection, unmounted target, and boot chain. Do not force migration. |

Report short PASS/FAIL/SKIP for the [physical acceptance checklist](physical-acceptance.md). Sanitize logs (no passwords, keys, private files, serials or raw backups). The current guide does not change release gates.

External tool references: [Etcher](https://etcher.balena.io/), [7-Zip](https://www.7-zip.org/), [PowerShell Get-FileHash](https://learn.microsoft.com/powershell/module/microsoft.powershell.utility/get-filehash).

### OPI-010-FIX-01 (source revision, not the linked old images)
The next candidate accepts a minimum four-character admin password (12+ recommended), whole-hour UTC offsets such as UTC+3, seeds Phosh at first login, and includes GNOME Console and wireless-regdb. Board-specific firmware redistribution remains blocked; see [firmware review](../firmware/README.md). Old artifact instructions above still describe the original images.

For private engineering images, import the AP6256 set once and reuse the
resulting package as described in [the engineering build guide](engineering-sd.md#opi-016-private-ap6256-build).
Updates on an existing OpiArch require a key already trusted by that
installation. Use the signed Management and Control Center packages together.

## OPI-017 private storage preparation

An existing microSD remains usable. Storage inventory shows filesystem and
device identifiers, partition use, system/boot/recovery roles and detected
dependencies. Privileged preparation creates a **new private regular image**.
NVMe and eMMC profiles describe their expected boot chains. Physical writes,
existing-partition reuse and cross-device cloning await qualification.

On a recovery workstation, place a trusted uncompressed, offline OpiArch
image in the root-owned installer directory. If using a configured image,
stop the source system before acquiring it. Keep the original microSD.
Never stage an owner's private package signing key. An image from a
configured installation contains private system and user data.

```bash
sudo install -d -m 0700 /var/lib/opiarch/install
sudo install -m 0400 -- /path/to/verified.img /var/lib/opiarch/install/source.img
```

Set `SOURCE_SHA` to the authenticated SHA256 of the uncompressed image.
Select `clean` for a first-boot image or `configured` for a copy for the
same board. Supply capacity including at least 512 MiB of growth and allow
free backing filesystem space for the result. The OpiArch host needs
`gptfdisk`, `dosfstools`, `rsync`, Btrfs tools and `lsinitcpio`.

```bash
sudo opiarchctl --json storage install-plan --source source.img --output target.img \
  --medium nvme --scenario configured --size 10 --boot-mib 1024 --sha256 "$SOURCE_SHA"
# Review the JSON and substitute its plan_token.
sudo opiarchctl --json storage install-apply --source source.img --output target.img \
  --medium nvme --scenario configured --size 10 --boot-mib 1024 --sha256 "$SOURCE_SHA" \
  --confirm "$PLAN_TOKEN"
sudo opiarchctl --json storage install-report
```

Choose `emmc` for the verified user-area loader inside a regular target
image. NVMe requires a separately verified compatible U-Boot boot chain.
Both paths keep the matching kernel and initramfs, create fresh GPT and
filesystem IDs, and omit old recovery roots and pending operations.
A failure leaves the source usable. Review `last-install.json` and
`last-install.log` in the same private directory. Repeat into a fresh output
with a new plan. Cancellation over a local root CLI stops the private image
build. Once a future separately qualified boot test permits selecting the new
root, verify `findmnt` and keep the original SD as the return path.

## Alpha 0.1.0-alpha.1

OPI-020 freezes the feature set. See the [release notes](../RELEASE_NOTES.md) and [acceptance checklist](alpha-acceptance.md) for current status. Older engineering images are historical results or reuse inputs.

## OPI-030 candidate

See [Management](management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

## Live migration candidate

Use the [live migration guide](management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

### Headless setup with a public key

Before first boot, copy a single OpenSSH Ed25519 public key to the boot
volume as `opiarch-bootstrap.pub`. Use one provisioning mode. Boot with
Ethernet, verify the host key and connect with
`ssh -t -i ~/.ssh/id_ed25519 root@BOARD_IP`. Root key access is restricted
to administrator creation. Reconnect under the new account to finish Setup.

## OPI-032-FIX2 live migration

After first boot and setup, use the [live installer](management.md#live-microsd-to-nvme-candidate) with a local administrator account. Keep the original microSD and an independent backup of the selected target. On-board NVMe migration and boot need acceptance. eMMC is covered by loop tests only. The original microSD menu remains the default fallback. An autonomous NVMe boot needs separately verified compatible SPI U-Boot.

When AP6256 firmware is unavailable in a verified public repository, use Ethernet and the [local AP6256 package procedure](../firmware/local-package.md) if you have lawful compatible files. Initial image writing and independent MaskROM recovery may require another computer.
