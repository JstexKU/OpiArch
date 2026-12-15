# OpiArch Control Center

Owner-approved direction, 2026-12-08. Design, not an implemented application.

## Architecture

One shared Python 3 core for inventory, configuration, package profiles, first-boot state, storage migration and bootloader/recovery operations. Expose a scriptable argparse CLI and an interactive dialog/whiptail TUI through opiarch-config. Both are part of Base and usable over SSH or a local console. No graphical dependencies in the core. GTK4/Libadwaita GUI is an optional frontend with adaptive layout for small touch displays and desktops; preinstall in Touch, offer with other graphical profiles. Use gettext for localization. Reuse typed operation plans and validation in all frontends; no duplicate privileged business logic.

Run GUI unprivileged. Use narrowly scoped Polkit-authorized operations and explicit sudo for CLI/TUI; validate all parameters again in the privileged backend, do not accept arbitrary shell commands or unrestricted root file writes. Show operation progress, error and recovery guidance, keep credentials out of logs. Serialize conflicting changes. Read-only inspection must not require unnecessary privilege. No automatic SPI flashing, disk formatting, service exposure or silent desktop removal. Keep SSH/local console usable during changes; show destructive plans and require explicit confirmation. Use the existing restricted first-boot SSH bootstrap, not a general root shell.

## Functional sections

- System information: board, memory, kernel, storage, temperatures where available.
- Accounts, hostname, locale, keyboard, timezone, shell, optional mDNS discovery and time sync. Automatic timezone suggestions require confirmation; no location collection by default.
- Network and SSH: mandatory networking/remote tools remain installed, secure first-boot configuration, connection status and optional services. Firewall changes must preserve management access.
- Environment and optional package groups: CLI, Phosh, Plasma, GNOME, Xfce, subject to availability and acceptance. Presets Server, Tablet, Desktop, Custom are editable defaults, not separate images.
- Performance: supported CPU governors only, no overclock by default; ZRAM default 50% RAM, selectable sizing; periodic TRIM only on supported devices; Btrfs compression and optional snapshots with documented scope. Do not promise universal hardware support.
- Display: EDID default, optional MPI7002/manual profile, rotation and scaling only where supported by selected compositor; provide safe revert for display changes.
- Bootloader, storage installation and recovery: delegate to opiarch-boot and opiarch-install, follow their authorization, recovery and target verification rules.
- System updates: coherent Pacman transaction; no unattended updates or telemetry by default.

## Implementation order and acceptance

OPI-005/006/007: shared core, CLI/TUI, first-boot/profile integration, then GUI. Use a single package core plus optional GUI package. Exact package names and dependencies will be determined during implementation. For the alpha, prioritize working operations over decorative polish; no separate comprehensive test suite for each frontend. One focused test of shared operations and privilege boundaries, one smoke pass for each frontend (SSH/console and supported graphical session), consolidated physical acceptance with OPI-010. Mark unfinished actions unavailable; never expose destructive placeholders as working controls. GUI is planned, not a prerequisite for terminal use.

Related: [Installer](../installer/README.md), [U-Boot](../bootloader/README.md), [Kernel lifecycle](kernel-lifecycle.md).

OPI-005 implementation started: shared package manifest and Python CLI/TUI preview (`opiarch-config status`, `profiles`, `plan`, `menu`). First-boot administrator configuration supports hostname, locale, timezone, console keymap and optional package groups through sudo opiarch-firstboot configure. Desktop activation, full recurring settings UI and Polkit GUI remain pending. See [Base](../profiles/base/README.md).

OPI-006: initial unprivileged GTK4/Libadwaita profile GUI and shared `opiarch-desktop` backend added in desktop/. CLI installs optional packages only after explicit confirmation; graphical frontend uses a fixed Polkit-authorized installed-profile operation. First-boot default activates after settings completion, on next reboot. Full first-boot selector, richer sections, translations, native core/GUI Pacman packages and physical smoke tests remain open. See [desktop layer](../desktop/README.md).

Desktop layer CI 48097867054 passed. Follow-up OPI-006 connects first-boot selection to the shared desktop backend under the existing lock, removes the asynchronous default selector from updated images, gates graphical managers on setup completion, and shows more inventory/missing-package information in GUI. Offline link checks and disposable repository resolution are added to targeted CI; pending results are not physical session acceptance.

CI 48099924051 accepted offline CLI/Phosh profile switching and ARM64 resolution of all five profiles. Next layer adds read-only shared inventory and editable Server/Tablet/Desktop presets; actual installation and offline activation of other profiles run in separate disposable containers. No performance settings are changed by inventory; remaining privileged operations, graphical session and Polkit smoke tests are open.

Owner-selected presets: Server=CLI, Tablet=Phosh, Desktop=Xfce. Custom selection includes Plasma and GNOME as optional profiles. Touch includes GNOME Shell/session as required Phosh dependencies, not an independently selected GNOME profile; the available login sessions must be recorded and physically tested. Plasma is not preinstalled. CLI/Phosh remain Base/Touch defaults. CI 48101260788 passed native package installation and offline manager activation for all optional desktops; CI 48101260889 passed read-only inventory checks. Updated preset CI pending; real graphical sessions and privileged GUI authorization remain physical gates.

## OPI-010-UX-01 — implemented source, acceptance pending

Environment and System are separate scrollable, width-clamped pages. EN/RU strings follow the process locale using a small built-in catalog (technical names unchanged); other languages fall back to English. The app has an original OpiArch settings icon and translated launcher/Polkit strings. Preview and inventory run asynchronously. A fresh plan is requested before confirmation, selections are frozen during the operation, and missing package identifiers are shown. Cancel is the default. The separate installed-profile and network-install helpers are restricted to profile/group arguments and each requires active-session administrator authentication. The latter explicitly permits a full signed Pacman upgrade using default answers, not a partial install; existing packages may be updated/replaced, including stock kernel, and users must save work. It is not a release-security waiver. No silent install, arbitrary arguments, bypassed signatures, or deliberate current-session stop. Errors have localized guidance and expandable raw details; no real authentication or live package changes are performed by UI smoke tests. Real Phosh/Polkit and network installation acceptance remain pending.

The UX pipeline consumes digest-pinned SD artifacts from CI 48160266339, applies only the userspace source overlay to disposable regular files, checks boot partition and loader gap byte identity, and leaves package inventories unchanged. No kernel compilation or package download in image update. The earlier physical-fixes workflow is superseded at this stage, not run again on every UX commit.

## OPI-030 candidate

See [Management](management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

## Live migration candidate

Use the [live migration guide](management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

## OPI-031

Review the [candidate update procedure](touch-update.md#updating-the-opi-031-candidate) to update an existing microSD installation. SPI authorization and physical storage qualification remain separate.
