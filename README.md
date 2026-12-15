<div align="center">

**OPI-033 · private Alpha.** [Installation and acceptance](docs/opi-033.md). Features are frozen. Base and Touch include private AP6256. SPI writes from microSD require signed owner acceptance materials. Publication and merge await acceptance.

[OPI-030 wallpaper collection and exports](branding/wallpapers/README.md)

**Current direction (2026-12-14):** [finish Alpha and focus subsequent releases on the patched kernel](release/maintenance-policy.md). Later historical milestones are not commitments.

OPI-025 prepares OpiArch-only boot for new public images. Existing installations retain their configured boot entries. Alpha retains signed upstream libxml2 with documented residual risk. Corresponding-source obligations, physical acceptance and owner approval remain required.
[OPI-024-FINAL package preparation](release/opi-024-final.md)


<img src="branding/logo.svg" alt="OpiArch" width="112" />

# OpiArch

**An independent Arch Linux ARM-based system for Orange Pi**

[Branding and diagnostic boot](branding/README.md) · [Control Center and management CLI](docs/management.md) · [Hardware support and known issues](docs/hardware-integration.md)

[![License](https://img.shields.io/badge/license-GPL--3.0--only-blue)](LICENSE)
[![Target](https://img.shields.io/badge/target-Orange%20Pi%203B%20v2.1-orange)](boards/orangepi-3b/README.md)
[![Architecture](https://img.shields.io/badge/architecture-AArch64-lightgrey)](docs/architecture.md)
[![Release](https://img.shields.io/badge/release-v0.1.0--alpha.1%20planned-orange)](ROADMAP.md)

[![Repository checks](https://github.com/JstexKU/OpiArch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/ci.yml)
[![Kernel ARM64](https://github.com/JstexKU/OpiArch/actions/workflows/kernel-arm64.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/kernel-arm64.yml)
[![Desktop layer](https://github.com/JstexKU/OpiArch/actions/workflows/desktop-layer.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/desktop-layer.yml)

**English** | [Русский](README.ru.md)

[Roadmap](ROADMAP.md) · [Architecture](docs/architecture.md) · [Builds](https://github.com/JstexKU/OpiArch/actions) · [Issues](https://github.com/JstexKU/OpiArch/issues)

</div>

---

[Testing generation 1](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-testing-000000001) is published and immutable. Public Base and Touch images are pending verified ARM64 security updates and corresponding third-party sources. [OPI-024 status](release/opi-024.md)

## What is OpiArch?

OpiArch is a community project built on Arch Linux ARM for small Orange Pi computers. The goal is to combine the flexibility of a rolling-release Linux system with board-specific boot support, convenient initial setup and a choice between a lightweight server/terminal system and a touch-friendly graphical system.

The first target is **Orange Pi 3B v2.1**, based on Rockchip RK3566 (64-bit ARM). The working reference system boots directly from NVMe using its existing SPI U-Boot and a patched Linux kernel. The independent clean-install system is still being developed; the reference installation alone does not establish support for arbitrary hardware or storage devices.

> [!IMPORTANT]
> OpiArch is in development. There is no public installable release yet. CI rootfs archives, packages and disk-image candidates are engineering artifacts, not physically validated releases. Do not overwrite your working disk or flash SPI using these candidates.

## Two editions, one foundation

| | **OpiArch Base** | **OpiArch Touch** |
| --- | --- | --- |
| Default environment | Minimal CLI | Phosh (target default after setup) |
| Use cases | Headless server, development, administration | Touchscreen, tablet-style desktop, general use |
| Kernel and boot tools | Shared OpiArch packages | Same as Base |
| Networking | Ethernet, Wi-Fi, SSH, Bluetooth tools | Same as Base |
| Graphics and input | Optional | Phosh/Phoc, Mesa, Squeekboard |
| Audio | Optional package group | PipeWire, WirePlumber, ALSA |
| Configuration | CLI/TUI | CLI/TUI and GTK4/Libadwaita GUI under development |

Other desktop environments are selectable in the experimental profile backend. Plasma, GNOME and Xfce passed native ARM64 package installation and offline display-manager activation checks (CI 48101260788); physical session acceptance remains open. Server selects CLI, Tablet selects Phosh, and Desktop selects Xfce. Plasma and GNOME remain explicit optional profile choices, not separate disk images. Touch includes GNOME Shell/session as required Phosh dependencies; GNOME session descriptors may already be available, but Phosh remains the default. Plasma is not preinstalled. Base remains CLI-only.

**Physical acceptance candidate:** FIX-02 Base and Touch passed native image checks (CI 48188568976); the FIX-03 dialog wizard passed frontend regression checks (CI 48189338179). The combined candidate reuses those images without rebuilding the kernel. Physical retest and migration remain pending. See [FIX-02](docs/fix02.md) and [FIX-03](docs/fix03.md).

## OpiArch Control Center

One system, three administration interfaces: an adaptive GTK4/Libadwaita desktop and touch application, the terminal-based `opiarch-config` (including SSH), and a scriptable CLI. Base remains usable without graphical dependencies.

**OPI-011B — modular management.** The shared registry provides the sections below in Control Center, Config TUI and `opiarchctl`.

| Section | Purpose |
| --- | --- |
| System | Board, OS, kernel, memory, storage and service status |
| Desktop & applications | CLI, Phosh, Xfce, GNOME, Plasma; presets and package groups |
| Updates | Package versions, repositories and update status |
| Performance & power | CPU, temperatures, memory, ZRAM and power capabilities |
| Storage | microSD, NVMe, eMMC, partitions and migration readiness |
| Snapshots & recovery | Btrfs snapshots, backups and recovery readiness |
| Network | Ethernet, Wi-Fi, Bluetooth, DNS and SSH |
| Bootloader | Installed versus running U-Boot, SPI protection and Recovery |
| Appearance | OpiArch wallpapers, Fastfetch and console fonts |
| Diagnostics | Service status and privacy-aware local reports |
| Regional settings | Language, timezone, keyboard and hostname |
| About OpiArch | Build identity, branding, license and documentation |

```mermaid
flowchart TD
    G["GUI — GTK4 / Libadwaita"] --> B["Shared management backend"]
    T["TUI — opiarch-config"] --> B
    C["CLI / JSON — opiarchctl"] --> B
    B --> R["Read-only operations"]
    B --> A["Explicit authorization — Polkit / sudo"]
    R --> M["System modules"]
    A --> M
```

The Control Center uses the established desktop profile and inventory backends. Managed operations include profile changes, regional settings, Bluetooth power and session appearance. The [management guide](docs/management.md) describes the authorization boundaries and availability of updates, rollback, performance tuning and physical storage operations.

See the [roadmap](ROADMAP.md) and [desktop layer documentation](desktop/README.md).

## Features and development status

| Component | State |
| --- | --- |
| Linux 7.3.8 with Rockchip PCIe fix | Native ARM64 build and Pacman installation checks passed |
| Stock kernel fallback and dedicated initramfs | Container-validated |
| Board-specific U-Boot 2026.01 | SPI and SD/eMMC candidate images built; package lifecycle tested |
| Bootloader backup and update preflight | Implemented; live flash/restore still disabled |
| Shared Base rootfs | Built successfully |
| Restricted first-boot SSH and administrator setup | Real SSH/sudo lifecycle tested in isolated ARM64 container |
| Phosh Touch rootfs | Graphics, keyboard and audio packages installed and verified |
| Desktop switching and Control Center | First-boot selector, inventory, Xfce preset and all five offline profile checks accepted |
| SD installer and NVMe/eMMC migration | Compact 5/8 GiB microSD images and loop expansion passed; occupied Base 2.03 GiB / Touch 3.54 GiB including boot; full offline migration to loop targets passed; reusable image migration/initramfs regeneration accepted; real writes pending |
| Signed OpiArch package repository | Signed staging, native Pacman update and all signature-negative checks passed (CI 48114966789); signed testing/stable snapshot promotion and local HTTPS passed (CI 48116040614); version-pinned GitHub Releases plan and image signing accepted (CI 48117066544); public repository not enabled |
| Physical clean-install, upgrade and recovery | Release gates outstanding |

### System and storage

- Arch Linux ARM with Pacman and systemd; a native AArch64 build pipeline.
- Patched board-specific kernel alongside the stock kernel, with separate boot artifacts and initramfs.
- Btrfs as the intended root filesystem, with subvolumes for root, home, logs, cache and snapshots.
- Candidate ZRAM configuration: 50% of RAM, lzo-rle compression.
- NetworkManager, OpenSSH, rsync, Wi-Fi and Bluetooth utilities in both editions.
- Opt-in display profiles: display-specific EDID and scaling settings must never be imposed globally.

### Initial setup and administration

- Unique SSH host keys and machine identity on the device.
- Restricted temporary root setup on explicitly provisioned devices; local console setup by default.
- Administrator creation, root SSH lockout, hostname, locale, timezone and keyboard setup.
- Optional package groups: audio, console utilities, development, browser, multimedia, office and touch.
- One shared configuration backend with CLI/TUI and an adaptive unprivileged graphical frontend.
- Explicit authorization for privileged changes; no unattended bootloader flashing.

The initial SSH account lifecycle and desktop package layers passed integration checks. The first-boot selector and offline CLI/Phosh profile switching passed container checks; booted systemd, settings application and real graphical login still require acceptance.

## Target hardware

| Item | First target / intended configuration |
| --- | --- |
| Board | Orange Pi 3B v2.1 |
| SoC | Rockchip RK3566 |
| Architecture | AArch64 |
| Bootloader | Board-specific U-Boot; SPI and SD/eMMC candidates |
| Storage | microSD, NVMe and eMMC (target-specific validation required) |
| Boot configuration | FAT boot partition, extlinux, kernel, DTB, initramfs |
| Root filesystem | Btrfs |
| Graphics | Mesa/Panfrost target; physical graphics acceptance pending |
| Touch display | Optional hardware-specific profiles |

Other Orange Pi 3B revisions and other board models are not supported claims for the first alpha.

## Intended installation flow

The release installer is being designed around a microSD-first workflow:

1. Verify and write the appropriate signed Base or Touch image to microSD.
2. Boot the system and complete initial administrator, locale and network setup.
3. Choose an environment and optional package groups.
4. Check the existing bootloader; update only if necessary, explicitly authorized and recovery-tested.
5. Keep using microSD or migrate the configured system to an accepted NVMe/eMMC target.
6. Verify the actual boot device and retain the microSD recovery system.

[Detailed installation guide (Linux and Windows)](docs/installation.md) covers the current private SD candidates, first boot and migration preparation. Physical target writes remain blocked; the flow above is the intended final installation. See the [installer design](installer/README.md) and [bootloader recovery requirements](bootloader/README.md).

## Development builds

| Artifact | Verified CI | Candidate |
| --- | --- | --- |
| Kernel + companion hook | [Installation checks](https://github.com/JstexKU/OpiArch/actions/runs/48078796647) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48078796647/artifacts/16176655793) |
| U-Boot package | [Pacman checks](https://github.com/JstexKU/OpiArch/actions/runs/48083793919) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48083793919/artifacts/16179375482) |
| Base rootfs | [Base CI](https://github.com/JstexKU/OpiArch/actions/runs/48091749810) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48091749810/artifacts/16182861797) |
| Touch rootfs | [SSH + Touch CI](https://github.com/JstexKU/OpiArch/actions/runs/48096061401) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48096061401/artifacts/16184156350) |
| Base + Control Center layer | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48097867054) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48097867054/artifacts/16183293981) |
| Touch + Control Center layer | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48097867054) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48097867054/artifacts/16185215716) |
| Base + first-boot profiles | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48099924051) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48099924051/artifacts/16184817401) |
| Touch + first-boot profiles | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48099924051) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48099924051/artifacts/16185372292) |
| Base + Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48101260889) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48101260889/artifacts/16184019627) |
| Touch + Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48101260889) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48101260889/artifacts/16184879619) |
| Base + Xfce preset | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48102586058) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48102586058/artifacts/16186782318) |
| Touch + Xfce preset | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48102586058) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48102586058/artifacts/16185649297) |
| Base microSD candidate | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48104693424) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48104693424/artifacts/16185569386) |
| Touch microSD candidate | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48104693424) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48104693424/artifacts/16187898029) |
| Touch + storage tools | [Storage CI](https://github.com/JstexKU/OpiArch/actions/runs/48106438176) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48106438176/artifacts/16187787943) |
| Base microSD (5 GiB) | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48108903343) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16190371012) |
| Touch microSD (8 GiB) | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48108903343) | [Artifact](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16188958077) |

GitHub Actions artifacts expire and may require signing in. The table records accepted development stages, not release downloads or guaranteed current nightly builds. [All workflow runs](https://github.com/JstexKU/OpiArch/actions) show newer integration results. Public releases will be available from [Releases](https://github.com/JstexKU/OpiArch/releases) once the release gates pass.

## Project structure

| Directory | Purpose |
| --- | --- |
| [kernel/](kernel/) | Kernel recipe, configuration, upstream PCIe patch |
| [bootloader/](bootloader/) | Board U-Boot candidate and boot/recovery utility |
| [packaging/](packaging/) | Pacman packages and companion hooks |
| [profiles/](profiles/) | Base and Touch package definitions |
| [config/](config/) | Initial setup and shared configuration core |
| [desktop/](desktop/) | Desktop profiles, login configuration and Control Center |
| [overlays/](overlays/) | System configuration templates |
| [installer/](installer/) | SD-first installation and migration design |
| [scripts/](scripts/) · [tests/](tests/) | Build automation and acceptance tests |
| [docs/](docs/) | Architecture, lifecycle, licensing and integration notes |

## Road to the first alpha

**Target: v0.1.0-alpha.1**

The first public alpha is intended to provide a usable Base/Touch installation for the target board, not only a collection of packages. Follow the [English roadmap](ROADMAP.md) or [Russian roadmap](ROADMAP.ru.md) for all OPI milestones, completed checks and remaining release gates.

## Contributing and support

Bug reports, hardware feedback and contributions are welcome. Use [Issues](https://github.com/JstexKU/OpiArch/issues) and describe the board revision, storage type, relevant versions and steps to reproduce. Remove passwords, private keys and personal details from logs. Read [development instructions](AGENTS.md) and [security guidance](SECURITY.md) before submitting changes.

Supporting the project through testing, feedback and contributions is welcome. No donation link has been configured.

## License and independence

OpiArch's own code and documentation are licensed under [GPL-3.0-only](LICENSE). Linux, U-Boot, Arch Linux ARM packages and other third-party components retain their respective licenses. See [licensing notes](docs/licensing.md).

OpiArch is an independent project, not an official Arch Linux ARM or Orange Pi distribution.

---

<div align="center">

**🍊 OpiArch — Arch Linux ARM for Orange Pi**

[Back to top](#-opiarch) · [Русский](README.ru.md)

</div>

Pre-alpha security/privacy/license audit: [OPI-009 status and evidence](security/README.md). Audit CI 48120209207 passed both images (215/611 packages). [Candidate review](docs/alpha-security-review.md): 7/15 distinct advisory groups, preliminary applicability and license review; exact ARM fixes, recent advisories, corresponding source and firmware/codec rights remain open. Public release remains blocked pending audit and physical acceptance.

OPI-009 follow-up: [source/license preparation kit](release/license-review/README.md) and [independent Codex review specification](docs/codex-alpha-review.md) prepared. Exact ARM fix verification and license clearance remain open; evidence-only CI does not rebuild images.

**OPI-010: private hardware qualification started.** [Practical spare-SD test plan](docs/physical-acceptance.md), Touch first. Existing accepted candidates only; automated audit evidence preserved, no repetitive broad scans. Initial Touch SD boot, SSH, GNOME/Phosh were demonstrated; ZRAM and Wi-Fi scanning/Bluetooth initialization worked after local repairs. OPI-010-FIX-01/RC-02: software acceptance and refreshed Base/Touch images passed [CI 48160266339](https://github.com/JstexKU/OpiArch/actions/runs/48160266339). OPI-010-UX-01: bilingual adaptive Control Center and separately authorized package installation implemented in source; UX image checks and physical acceptance pending. Public release remains blocked by actual security/source/redistribution and recovery gates.

### FIX-04 — unified configuration center

EN/RU frontend, Linux VT rendering fixes and existing utilities in `sudo opiarch-config`; in-place frontend update. CI and physical acceptance of the new frontend are pending. [Instructions](docs/fix04.md).

## Alpha feature freeze — 2026-12-09

Owner-reported physical acceptance on Orange Pi 3B v2.1: FIX-04.1 commit `18852b52648c851b23277070ce4f4837646eab3d`, local update artifact 16235363659, CI 48202024180. All nine TUI checks PASS: SSH without manual TERM, compact language/main menus, one-based numbering, alignment/contrast, physical Cyrillic, readable font, saved language, large diagnostic viewers. Owner screenshots corroborate menus, local report, disk listing, package presence and zero failed systemd units. No private photos, network identifiers or logs are committed. Earlier Touch tests confirmed Phosh, locale/timezone, settings apps/icon, optional packages, single Ethernet IPv4/default route, mirror ranking and all four firmware hashes; Wi-Fi and Bluetooth controllers appeared after reboot. New-image Wi-Fi association and Bluetooth pairing not established by this evidence. Diagnostic labels/EXIT remain partly English and SSH palette is terminal-dependent; nonblocking. Journal messages and stale pre-NTP RTC timestamps are not evidence of failed services; no claim that all kernel messages are resolved.

Freeze feature scope at FIX-04.1; only confirmed release blockers, safety and documentation changes permitted. Final candidate images are overlays of FIX-04 CI 48198812938 (Base 16235590613, Touch 16236051575), no target package transactions or kernel/bootloader rebuild. Clean first boot of final images, Base physical acceptance, physical NVMe transfer/recovery, focused independent Codex review and existing public release gates remain open. No public release authorized by this checkpoint.

## OPI-010-SPI qualification

Owner reported two matching full 16 MiB SPI reads and an independently transferred matching backup. Installed prefix differs from pinned candidate; ordinary boot version matches the modern SPI FIT and independent RAM access passed; physical restore remains untested. Original candidate 16177464299 is reused without rebuilding U-Boot. New spi-layout, spi-audit and restore-plan commands verify exact pinned image/map/config, compare current SPI twice and compute erase-rounded intended bytes and full readback hash; update/restore remain blocked. Tests exercise full restore with an injected NOR backend only. Configurator exposes read-only audit and explicit local verified backup. The guarded MTD backend is implemented but live writes remain disabled until independent review, layout/authentication and explicit physical authorization. Frozen Alpha images remain tied to 8f8885a; SPI tooling is a separate qualification overlay, not physically accepted. Keep backups private.

**Experimental RAM recovery (OPI-010-RECOVERY):** [read-only physical qualification procedure](docs/ram-recovery.md). Separate MaskROM candidate; independent RAM boot and normal return accepted on one physical board (11/11); SPI write/restore not accepted. Frozen Alpha images are unchanged.

**SPI write/restore engineering backend:** [safety gates](docs/spi-write.md). No signer enrolled, no physical write authorized.

SPI independent review pending: [layout evidence and unsigned authorization](docs/spi-layout-review.md).

Owner-reported SPI FIT/GPT layout recorded; fixed engineering update erase ceiling 0x1b2000, preserve all later bytes and last-sector tail. [Evidence](docs/spi-layout-review.md). The [offline comparison](docs/spi-binary-comparison.md) establishes the volatile environment of the matched modern Armbian build. Historical factory environment and physical write approval remain open.

Independent SPI audit [PR #3](https://github.com/JstexKU/OpiArch/pull/3), hardening [Draft PR #4](https://github.com/JstexKU/OpiArch/pull/4). Signer enrollment and physical writes remain NO-GO; exact candidate sidecars pinned, independent physical write gate disabled. Further physical evidence and independent acceptance pending.

**Draft PR #11 engineering qualification.** The [engineering build guide](docs/engineering-sd.md) covers Base and Touch with the matched kernel and Rockchip OTP module. The [A–G results](docs/spi-physical-qualification.md) record the completed engineering checks and offline SPI comparison. Physical SPI write and restore qualification remains open.

The engineering kit keeps Base console-only and provides the full Phosh Touch
profile. The [engineering guide](docs/engineering-sd.md#opi-011c-final-engineering-kit)
lists the XFCE, GNOME and Plasma profile components and the targeted acceptance.

[Management and Touch acceptance](docs/management.md#updates-and-optional-applications)
covers package updates, optional applications and the next Touch login checks.

[Create recovery points and stage offline restore](docs/management.md#btrfs-recovery-points-and-offline-recovery)
with OpiArch Management. User data remains on its separate subvolume.

[Performance and power management](docs/management.md#performance-power-and-thermal-controls)
covers reviewed profiles, lightweight monitoring and deferred ZRAM changes.

### OPI-015 Control Center

The [management acceptance guide](docs/management.md#opi-015-engineering-acceptance)
covers inherited Pacman signature policy, recovery-point actions, compact
confirmations and the next spare-SD physical checks.

### OPI-016 recovery and hardware

The [management guide](docs/management.md#opi-016-recovery-and-hardware-controls)
covers the reviewed Extlinux recovery lifecycle, RTC checks and display previews.
Private images use an independently prepared and reusable AP6256 package.

For the existing Touch microSD, use the [in-place update and owner signing guide](docs/touch-update.md).

OPI-017 provides storage inventory and private offline image preparation through
CLI, TUI and Control Center. [NVMe/eMMC preparation](docs/installation.md#opi-017-private-storage-preparation)

## Signed package channels

OPI-018 adds signed generation staging and a managed Pacman repository. The owner publishes the first generation and enrolls the signing key. [Signed package channels](docs/package-repository.md)

## External backups

OPI-019 adds encrypted Restic repositories and prepares new offline images from verified backups. Physical boot of a recovered device awaits acceptance. [Guide](docs/backup.md).

## Alpha 0.1.0-alpha.1

OPI-020 freezes the feature set. See the [release notes](RELEASE_NOTES.md) and [acceptance checklist](docs/alpha-acceptance.md) for current status. Older engineering images are historical results or reuse inputs.

### OPI-022 Alpha release candidate

Feature freeze remains in effect. The candidate corrects RTC enrollment and identity, small-display controls and EDID cleanup. See the [release notes](RELEASE_NOTES.md) for the short hardware recheck and known limits.

## OPI-030 candidate

See [Management](docs/management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

## Live migration candidate

Use the [live migration guide](docs/management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

## OPI-031

Review the [candidate update procedure](docs/touch-update.md#updating-the-opi-031-candidate) to update an existing microSD installation. SPI authorization and physical storage qualification remain separate.

## OPI-032 physical acceptance fixes

For the installed OPI-031 Touch candidate, see the [package-only update](docs/touch-update.md#updating-the-opi-031-candidate-with-opi-032).

OPI-032-FIX2 switches the [live installer](docs/management.md#live-microsd-to-nvme-candidate) to local administrator authorization. On-board migration and boot acceptance are pending.
