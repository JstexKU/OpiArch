# OPI-010-RECOVERY — temporary RAM boot (engineering candidate)

[Русский](ram-recovery.ru.md)

Scope: Orange Pi 3B v2.1, RK3566 only. This is not a flash image or an authenticated release. Physical acceptance and redistribution review remain open. No SPI or NVMe writes are authorized by this procedure.

## Evidence and design

MaskROM USB 2207:350a was observed on the reference board. Radxa 1.12.109 enabled repeatable 16 MiB RockUSB reads, but bytes differed from Linux MTD within 0x8000–0x37fff; the MTD hash remained unchanged afterwards. Button-only SD boot still reported Armbian U-Boot from SPI. Neither method proves independent restoration.

The pinned U-Boot 2026.01 contains ROCKCHIP_MASKROM_IMAGE: USB471 initializes DDR, USB472 runs SPL and the FIT payload (U-Boot, BL31, board DT). The separate recipe uses the same pinned DDR and BL31 as the ordinary OpiArch candidate, with a unique recovery version suffix, volatile environment and default bootflow restricted to mmc1 (the board DTS aliases SD to mmc1). The ordinary Alpha images/packages are not updated. The build may generate ordinary SD intermediates, but only the recovery payloads are exported. No implicit flashing is implemented. The bundled boot_merger container is exclusively for DownloadBoot; its header format also has flash entries, so never use UpgradeLoader.

Sources:
- https://github.com/u-boot/u-boot/blob/127a42c7257a6ffbbd1575ed1cbaa8f5408a44b3/arch/arm/dts/rockchip-u-boot.dtsi
- https://lists.u-boot-project.org/pipermail/u-boot/2025-August/595684.html (Jonas Karlman's RK3566 example)

## Host procedure (Linux, existing rkdeveloptool 1.32)

Download the successful OPI-010-RECOVERY Actions artifact and verify the run head commit and artifact digest against GitHub metadata. Extract into a fresh private directory. Run:

```sh
sha256sum -c SHA256SUMS
python3 check-ram-recovery.py .
cat opiarch-commit.txt version-marker.txt
```

Local hashes check integrity, not a signed release. Use the already tested MaskROM entry sequence and the board's documented USB recovery connection; disconnect other Rockchip devices. Use the existing trusted OpiArch SD; if necessary enter MaskROM without SD and insert the SD before uploading the RAM payload (do not remove a mounted card). If entry with SD fails or the cable is not safe for the USB role transition, stop. Keep the existing backup off-board. Ensure the board has stable independent power.

```sh
sudo rkdeveloptool ld
```

Require exactly one matching device, VID 0x2207, PID 0x350a, Maskrom. Only after these checks:

```sh
sudo rkdeveloptool db opiarch-rk3566-ram-loader.bin
```

This uploads executable code to RAM. It may disconnect from USB when U-Boot takes over. Do not retry blindly on disconnect; check the board/SSH/serial output first. No ul, wl, ef, gpt, prm or other flash commands. Do not save an environment. If automatic SD boot fails, stop and capture the UART log (3.3 V TTL, 1500000 8N1; no VCC connection; confirm pinout). Do not select NVMe as a fallback.

## Physical acceptance (on the board after boot)

```sh
tr -d '\000' </proc/device-tree/chosen/u-boot,version; echo
findmnt /
findmnt /boot
sudo opiarch-boot status
sudo sha256sum /dev/mtd0ro
lsblk -o NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS
```

Require the exact recovery suffix in version-marker.txt (not the existing Armbian or SD version), the SD root and boot, 16 MiB NOR, same pre-test MTD hash as the verified local backup, and NVMe not mounted. Never share raw SPI data or private hashes/configs in a public issue. Cold power off; remove recovery USB cable; boot normally again and confirm original version and unchanged SPI. If recovery marker is absent, any of these checks fails, or the board does not boot, do not approve independent recovery. Successful RAM boot demonstrates an independent access route, not verified write/restore; actual recovery qualification and explicit owner approval are still necessary before any SPI write.

## Build and CI

Run the separate recovery/build-ram-recovery.sh in the same x86_64 Linux toolchain as the existing U-Boot workflow. The dedicated Actions job publishes the two USB payloads, packed RAM loader, config, layout, checksums, pinned firmware input hashes, source archive and license evidence. It rejects corrupted or substituted files. Public release/distribution approval is separate from engineering artifacts; no raw backup is included. CI cannot prove hardware execution.

The validator recognizes Rockchip BOOT and NEWIDB LDR containers, validates the Rockchip CRC and table bounds, and compares the actual USB471/472 payloads (allowing only bounded zero alignment padding). NEWIDB includes a separate UsbHead; the flash entries are not used by DownloadBoot. Reference: https://github.com/rockchip-linux/rkdeveloptool/blob/master/RKBoot.h and RKBoot.cpp.
