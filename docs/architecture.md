# Architecture

Target: Orange Pi 3B v2.1 / RK3566 / AArch64. Reference boot chain: existing SPI U-Boot → FAT boot partition / extlinux → Linux + board DTB + initramfs → Btrfs root. SD recovery and fresh bootloader installation remain unvalidated release tasks.

Base owns networking, core packages and storage policy. Touch extends Base with Phosh/Phoc, Mesa/Panfrost, audio and input. Optional display profiles own EDID overrides, rotation and resolution-specific CSS; never apply MPI7002 settings globally. Generate UUIDs at installation, create users on first boot, and do not ship autologin, SSH keys, proxy credentials or SUID proxy helpers by default.

Reference Btrfs subvolumes: @, @home, @log, @cache, @snapshots. Reference zram: half RAM, lzo-rle. These are candidate defaults pending clean installation tests. Keep stock kernel fallback until recovery is validated. Package custom kernel with root-owned files and its own initramfs integration.

Repository directories describe intended components, not implemented builds.

Proposed kernel update, package trust and boot recovery lifecycle: [EN](kernel-lifecycle.md) / [RU](kernel-lifecycle.ru.md). The design does not change the current boot chain or package ABI.

Installation follows the [SD-first workflow](../installer/README.md): configure Base/Touch on microSD, check/update U-Boot explicitly if needed, then remain on SD or migrate the configured system to a supported NVMe/eMMC target. Preserve a recovery SD and generate distinct storage identifiers.

Base is the shared minimal foundation, with CLI, Phosh, KDE Plasma, GNOME and Xfce as selectable environment profiles subject to availability and acceptance. Keep Base and Touch as the initial image variants; other desktops install on demand through the shared first-boot selector. Optional package groups are separate from mandatory system and profile dependencies. See [installer](../installer/README.md).

Both images preinstall the mandatory networking and remote administration baseline (NetworkManager, Wi-Fi support, OpenSSH, rsync, diagnostics/download tools and Bluetooth utilities); the first-boot profile selector cannot remove it. Enable DHCP and SSH on first boot for headless setup using a restricted temporary root bootstrap or preprovisioned per-device credentials. Require credential change and administrator creation; disable remote root login and remove bootstrap access after successful setup. Document the shared initial password risk and restrict its use to trusted local networks. See [installer](../installer/README.md).

The [OpiArch Control Center](control-center.md) uses shared Python system operations, a CLI/TUI included in Base, and an adaptive unprivileged GTK4/Libadwaita GUI included in Touch and available to other desktops. Explicit privileged operations share validation and confirmation rules; the GUI never runs as root.
