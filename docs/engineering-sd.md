# OPI-010 engineering SD builds

Base (5 GiB) and Touch (8 GiB) use the checksum-pinned FIX-04 CI filesystems and current first-boot, configuration and SPI tools. The SD workflow creates new GPT, FAT32 and Btrfs filesystems with new UUIDs. The accepted U-Boot binaries and stock kernel are preserved. The custom Linux 7.3.8 Image, Orange Pi 3B v2.1 DTB, kernel modules and regenerated initramfs are installed together. Rockchip OTP is a module (`CONFIG_NVMEM_ROCKCHIP_OTP=m`) so it can be inspected separately on the board.

Run `kernel-arm64.yml` on the draft branch with `engineering=true`. After it succeeds, dispatch `sd-images.yml` for the same commit with `engineering_kernel_run` set to that run ID. Keep the validated kernel artifact for external modules. It contains the built config, compiler and build package inventory, prepared Kbuild source and generated headers, and the original `Module.symvers`. The build compiles a test module from the unpacked archive. Match this provenance and toolchain even if an earlier kernel reports the same `uname -r`. Each image artifact includes the exact kernel artifact identity, the package and boot file checksums and the image `SHA256SUMS`.

If a validation-only correction follows a successful package job, use `reuse_kernel_run` with that original run ID. CI requires identical tracked build inputs, verifies the original artifact, and records the build and validation commits separately.

The images are unsigned engineering candidates. `opiarch-spi-qualify` is the installed read-only collector. The pinned temporary bundle remains available for RAM Recovery checks. Both SPI write gates remain closed. Production signing keys, enrolled board IDs and approval receipts are absent. Keep board reports, SPI backups and other private evidence off the image and out of GitHub.

Physical evidence for `ff62a0b15b933680bc9034558c22459328021348` recorded B at 13/13 PASS in that Recovery session. D had a locally built module and awaits board validation. E durability and anti-rollback remain open. The new image needs a physical boot and a cold Recovery recheck. Verify the destination device and `SHA256SUMS` before manually writing a microSD.

## Next image: console and package initialization

The Base profile now requires `kitty-terminfo`, `ncurses` and `kbd`. First boot initializes the machine-specific Pacman keyring and populates the packaged Arch Linux ARM trust roots, even for an offline profile with no optional packages. It records completion only after both commands succeed. Do not distribute build-time private keyrings. An already configured installation can repair the missing keyring with `sudo pacman-key --init` and `sudo pacman-key --populate archlinuxarm`; retain signature verification. The local console prefers installed Cyrillic-capable 32 px fonts, and opiarch-config can persist a supported font without discarding the keymap.

Before the next engineering SD build, refresh the accepted, SHA-pinned Base/Touch inputs to include the new mandatory console packages. The old FIX-04 input is intentionally rejected rather than silently producing an incomplete image. Repackage the updated boot tools as `uboot-opiarch 2026.01-3`; this does not change the pinned U-Boot binaries. The existing `653d148` images have not been rebuilt.

## OPI-010-IMAGE-REFRESH

The dedicated `image-refresh.yml` workflow checks out the exact PR #11 head. It reuses validated kernel artifact 16481127999 from CI 48701645457 (original build `56cd3d7`, validation `653d148`), verifies the ZIP and internal checksums, the unchanged kernel tree and the build script except the U-Boot package release number. No kernel compilation. U-Boot 2026.01-3 is packaged from the pinned candidate artifact 16177464299 without compilation and passes Pacman lifecycle checks.

FIX-04 Base/Touch inputs remain SHA256-pinned and are mounted read-only. A separate input stage retrieves kitty-terminfo/ncurses/kbd archives and detached signatures from HTTPS mirrors, requires trusted Pacman signatures in a disposable container and records the exact manifest. The networkless image chroot installs only missing packages, again requiring trusted signatures using a temporary keyring initialized from the input rootfs trust roots. No partial upgrade of existing packages: exact before/after inventories are compared. Missing signatures, incompatible dependencies or trust failures stop assembly. Local OpiArch packages are checksum-verified unsigned CI candidates, not signed public releases.

Outputs: Base/Touch with new GPT/UUIDs, updated firstboot/keyring, terminal and TUI; checksums, console package sources and distinct kernel build/validation revisions. New images retained for 30 days. Both public SPI gates remain closed. FW-01–FW-06 are not repeated; physical acceptance of the new images and NVMe/eMMC remains separate.

## OPI-011C-FINAL engineering kit

Base is the console image with packaged OpiArch Management. Touch adds
Phosh and the packaged Control Center. XFCE is the Desktop profile.
Use the normal profile installer when enabling a graphical session from
Base. Each environment keeps its standard controls and appropriate
Polkit agent and XDG portals.

| Profile | Native configuration and core applications |
|---|---|
| XFCE | XFCE Settings, Power Manager, Appfinder, Terminal, notifications, XFCE PulseAudio plugin on PipeWire, Screensaver, Thunar and Thunar Volman/GVfs, NetworkManager Applet, Blueman, polkit-gnome and GTK portal |
| Phosh | Phosh Mobile Settings, GNOME Control Center, Squeekboard, GNOME Console, Files, Papers and mpv, NetworkManager editor, built-in Phosh agent, and Phosh and GTK portals |
| GNOME | GNOME Control Center and Settings Daemon, Shell agent, GNOME Bluetooth, Console and Files/GVfs, and GNOME and GTK portals |
| Plasma | System Settings, KScreen, PowerDevil, screen locker, Plasma NM and PA, BlueDevil, Dolphin and Konsole, KDE Polkit agent and KDE portal |

The kit reuses the verified boot files from [CI 48866236597](https://github.com/JstexKU/OpiArch/actions/runs/48866236597).
Management CI resolves the four profiles and their combined transaction
against actual aarch64 repositories. Both artifacts contain package
inventories, input provenance and SHA256 checksums. The
`opiarch-engineering-kit-<SHA>` artifact contains the two image checksums.
A dependency that requires replacing an already installed upstream package
stops image assembly before a partial update can occur.

### Owner-only AP6256 build

Use a clean checkout of the final commit on a disposable native AArch64 Linux
build host with sudo, loop devices, Pacman, makepkg/fakeroot, GnuPG,
rsvg-convert, curl, jq, unzip, zstd, gdisk, dosfstools, btrfs-progs,
rsync and GNU coreutils. Use the original input ZIPs from the linked CI.
Their SHA256 values are pinned in `installer/engineering-refresh-inputs.json`.

```bash
bash scripts/build-engineering-refresh-local.sh both \
  /path/to/opiarch-base-16566715058.zip \
  /private/opiarch-011c-final \
  /private/ap6256-package/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst \
  /path/to/opiarch-touch-16564969553.zip
```

Supply the fourth argument only when permitted to use the four files listed
in `firmware/confirmed.sha256`. The build verifies those hashes before
packaging and after installation. Keep the firmware-bearing output private.
Omit the fourth argument for a firmware-free build. Public distribution of
the full AP6256 set remains blocked pending confirmation of redistribution rights.

### Focused hardware acceptance

1. On a new SD card, review the firstboot summary, apply confirmation, and
   reboot prompt in a small VT or SSH terminal. Check `/etc/os-release` and
   Control Center About.
2. In Touch, scan and connect from the graphical network manager. Map the
   touchscreen, rotate the display, and verify the mapping survives a new login.
3. In XFCE, open display, keyboard, mouse, appearance, power, and sound
   settings. Check the locker, network tray, Bluetooth and removable media
   in Thunar. If the hardware group is installed, check the device reported
   by `opiarchctl performance media --json`.
4. Compare SD and NVMe on the same WPA2-AES-only AP with equivalent fresh
   test profiles. Use `opiarch-radio-evidence` on SD and
   `bash scripts/opiarch-radio-evidence.sh` on NVMe to compare the live FDT
   and SDIO runtime PM. Preserve the reference profile and omit network identifiers.

## OPI-014 integration kit

The [4d1afe0 Base and Touch inputs](https://github.com/JstexKU/OpiArch/actions/runs/48910631429)
are pinned by artifact ZIP SHA256. Base stays console-only at 5 GiB and Touch
includes Phosh and Control Center at 8 GiB. Accepted kernel, DTBs, initramfs
and U-Boot are reused. `management-integration.json` records package ownership,
API operations and the boot bundle checked by Snapshot Manager. The timer
is delivered disabled. Performance settings are left at their defaults.

For a permitted private AP6256 build, use a clean checkout on an isolated
native AArch64 host with loop-mount access and the same two input archives:

```bash
bash scripts/build-engineering-refresh-local.sh both \
  /path/to/opiarch-base-16588413026.zip \
  /private/opiarch-014-integration \
  /private/ap6256-package/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst \
  /path/to/opiarch-touch-16588679462.zip
```

The firmware hashes are checked and the package is installed before first boot.
The hosted engineering artifacts omit the closed firmware set.

1. On Touch, check single GDM authentication, normal locking, keyboard and
   small-screen layout, cold-boot time, rotation and touchscreen mapping.
2. Check hardware-group installation, progress and errors, Russian localization,
   Update Manager and RK3566 telemetry.
3. Create a manual snapshot and verify boot-file hashes. Stage and physically
   boot the alternate root only in a separately agreed recovery procedure.
   Check the home subvolume and return via the original boot entry.

Wi-Fi association, PanVK, HEVC/VP9 hardware decoding and suspend/resume remain open.

## OPI-016 private AP6256 build

Import the owner-supplied files once on an Arch build workstation and keep the
resulting package and its SHA256 inventory private.

```bash
bash firmware/build-ap6256-package.sh /private/owner-ap6256 /private/ap6256-package
```

On a disposable native aarch64 build host, a Touch build needs only the pinned
Touch source archive and that package.

```bash
bash scripts/build-engineering-refresh-local.sh touch /private/touch-source.zip \
  /private/new-touch /private/ap6256-package/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst
```

Use the `base` variant with its own source archive, or `both` with the Base
archive first and the Touch archive as the final argument. The builder checks
AP6256 before provisioning and rechecks the installed bytes. The local image
build key is scoped to that image build. For an existing installation, use
packages signed with its independently trusted owner key.

## OPI-032-FINAL private Base and Touch with AP6256

On the isolated native AArch64 builder, use the two ZIP archives identified in
`installer/engineering-refresh-inputs.json`. Authenticate `gh` for the pinned
GitHub build inputs. The fourth argument may be either the existing verified
private Pacman package or a directory containing the four verified files.

```bash
OPIARCH_LOCAL_FINAL=true bash scripts/build-engineering-refresh-local.sh both \
  /path/to/accepted-base.zip /private/opiarch-final \
  /private/ap6256-package/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst \
  /path/to/accepted-touch.zip
```

This applies the final kernel and package inventory policy and installs
the package into both images before first boot. The builder checks the
firmware hashes, Pacman conflicts and resulting package inventory. Keep
the output private. For a separate local experiment,
`python3 firmware/stage-rpi-candidates.py /private/rpi-candidates` stages
only the alternate Wi-Fi binary and Bluetooth HCD and their upstream
copyright files. The approved image builder still requires the working
four-file manifest. Preserve the board-specific NVRAM during hardware tests.
