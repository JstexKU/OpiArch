# OPI-010 engineering SD builds

Base (5 GiB) and Touch (8 GiB) use the checksum-pinned FIX-04 CI filesystems and current first-boot, configuration and SPI tools. The SD workflow creates new GPT, FAT32 and Btrfs filesystems with new UUIDs. The accepted U-Boot binaries and stock kernel are preserved. The custom Linux 7.3.8 Image, Orange Pi 3B v2.1 DTB, kernel modules and regenerated initramfs are installed together. Rockchip OTP is a module (`CONFIG_NVMEM_ROCKCHIP_OTP=m`) so it can be inspected separately on the board.

Run `kernel-arm64.yml` on the draft branch with `engineering=true`. After it succeeds, dispatch `sd-images.yml` for the same commit with `engineering_kernel_run` set to that run ID. Keep the validated kernel artifact for external modules. It contains the built config, compiler and build package inventory, prepared Kbuild source and generated headers, and the original `Module.symvers`. The build compiles a test module from the unpacked archive. Match this provenance and toolchain even if an earlier kernel reports the same `uname -r`. Each image artifact includes the exact kernel artifact identity, the package and boot file checksums and the image `SHA256SUMS`.

If a validation-only correction follows a successful package job, use `reuse_kernel_run` with that original run ID. CI requires identical tracked build inputs, verifies the original artifact, and records the build and validation commits separately.

The images are unsigned engineering candidates. `opiarch-spi-qualify` is the installed read-only collector. The pinned temporary bundle remains available for RAM Recovery checks. Both SPI write gates remain closed. Production signing keys, enrolled board IDs and approval receipts are absent. Keep board reports, SPI backups and other private evidence off the image and out of GitHub.

Physical evidence for `ff62a0b15b933680bc9034558c22459328021348` recorded B at 13/13 PASS in that Recovery session. D had a locally built module and awaits board validation. E durability and anti-rollback remain open. The new image needs a physical boot and a cold Recovery recheck. Verify the destination device and `SHA256SUMS` before manually writing a microSD.
