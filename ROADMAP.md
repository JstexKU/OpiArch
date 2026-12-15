# Roadmap — v0.1.0-alpha.1

**OPI-033 · private Alpha.** [Installation and acceptance](docs/opi-033.md). Features are frozen. Base and Touch include private AP6256. SPI writes from microSD require signed owner acceptance materials. Publication and merge await acceptance.

[OPI-030 wallpaper collection and exports](branding/wallpapers/README.md)

**Current direction (2026-12-14):** [finish Alpha and focus subsequent releases on the patched kernel](release/maintenance-policy.md). Later historical milestones are not commitments.

OPI-025 prepares OpiArch-only boot for new public images. Existing installations retain their configured boot entries. Alpha retains signed upstream libxml2 with documented residual risk. Corresponding-source obligations, physical acceptance and owner approval remain required.
[OPI-024-FINAL package preparation](release/opi-024-final.md)


**English** | [Русский](ROADMAP.ru.md) · [README](README.md)

## Release roadmap: Alpha to Stable 1.0

Adopted planning direction, 2026-12-11. Version numbers and milestones are planning targets, not published tags or release approvals. The scope of Stable 1.0 is Orange Pi 3B v2.1 (RK3566, AArch64). Arch Linux ARM remains rolling release; stability refers to OpiArch integration, installation, hardware support, updates and recovery. The existing OPI-000–OPI-011 roadmap and evidence below remain authoritative for individual implementation tasks.

### OPI-024 — public installation images

Feature freeze remains in effect. Management 0.1.0-16 addresses RTC timer lock contention and is prepared separately for testing generation 2. Both images still require fixed ARM64 packages and verified third-party release materials. Touch also requires a resolved FDK AAC distribution path. [Release status](release/opi-024.md)

### OPI-023 — testing generation 1

Testing generation 1 is published, immutable and physically accepted on Orange Pi 3B v2.1. It contains Branding 0.1.0-8. The image candidate and its CI receipt remain engineering evidence.

### Historical engineering checkpoint — Alpha RC1

Proposed designation: `0.1.0-alpha.1-rc.1`. Build commit [65c49a3](https://github.com/JstexKU/OpiArch/commit/65c49a3c7c53cbdc991706a1b385a70c05576aac), [Image Refresh CI 48851685242](https://github.com/JstexKU/OpiArch/actions/runs/48851685242): input preparation, Base and Touch all PASS. [Base 5 GiB](https://github.com/JstexKU/OpiArch/actions/runs/48851685242/artifacts/16558562844), [Touch 8 GiB](https://github.com/JstexKU/OpiArch/actions/runs/48851685242/artifacts/16558007845). Kernel `7.3.8-opiarch-pciefix` (package 7.3.8-2), U-Boot package 2026.01-3 with the unchanged qualified firmware bytes. CI validated signed console inputs, exact package delta, GPT/FAT32/Btrfs, embedded loader readback, expansion and checksums. ZIP digests from CI and GitHub metadata agree:

- Base: `a98dad98b8be086e81ea42c252688a419cee934e9e3b9d0af9295313940f0560`
- Touch: `63122c818a1ad6d7cad56f306b8e0b3f8a039f49a8b7cd05e878ed7e04537001`

Local download verification and physical acceptance remain pending. These are engineering artifacts, not authenticated public releases. The completed FW-01–FW-06 cycle below remains valid in its recorded scope; both public write gates remain closed. The reference board currently has the restored original SPI loader. This checkpoint supersedes earlier image-refresh plans, not historical evidence or release safety requirements.

### Milestones and exit criteria

| Target | Focus | Exit criteria |
| --- | --- | --- |
| 0.1.0-alpha.1 | First public Alpha (OPI-010/011) | Clean Base/Touch installation and first boot, administrator/SSH/keyring/console and desktop acceptance; physical NVMe migration and recovery; eMMC acceptance where hardware is available or explicitly documented as unsupported/unverified; signed packages, repository and images, actual HTTPS client verification, focused security/license/provenance review and EN/RU instructions. SPI production authorization is a separate decision; if not approved, keep writes disabled and disclose the limitation. |
| 0.2.0-alpha.2 | Hardware and desktop | Establish a tested hardware matrix: GPU acceleration, video decoding, HDMI/audio, Ethernet, Wi-Fi/Bluetooth, USB/PCIe, touchscreen/keyboard, power and thermal behavior. Validate CLI, Xfce (default desktop), Phosh (Touch), optional Plasma/GNOME. Document unsupported features; do not claim blanket hardware compatibility. |
| 0.3.0-alpha.3 | System integration | Consolidate shared CLI/TUI/GUI backend; Control Center inventory, storage, profiles and package groups, safe kernel/U-Boot lifecycle, Btrfs snapshots/recovery, diagnostics and signed testing/stable channels. Automatic rollback and advanced boot menus are optional unless required for safety. |
| 0.5.0-beta.1 | Feature complete | Freeze Stable feature scope; validate desktop, touch and headless/server use, normal Pacman upgrades without reinstallation, backup and recovery. |
| 0.9.0-beta.2 | Stabilization | Target 14–30 days of real use, several successful full upgrade cycles, kernel update/rollback, authorized loader update where enabled, supported storage, tested recovery scenarios, no unresolved critical defects; seek additional v2.1 testers. Physical power interruption is not yet qualified; do not equate simulation with physical evidence. |
| 1.0.0-rc.1 | Stable release candidate | Feature freeze, signed Base/Touch and packages, verified Beta upgrade and recovery path, supported-hardware matrix, EN/RU documentation, focused security/license review and no critical release blockers. Issue another RC only when needed. |
| 1.0.0 | Stable | Promote the accepted exact candidate artifacts without unnecessary rebuilds; publish release notes, checksums/signatures, supported scope and maintenance policy. Owner release approval required. |

The milestone sequence may be combined or adjusted according to evidence. A planning horizon of roughly 3–5 months from this checkpoint is illustrative, not a deadline or guarantee. Lack of test hardware or a failed release gate takes precedence over calendar dates.

### Stable maintenance and scope policy

- Keep the upstream rolling base and maintain OpiArch-specific kernel patches, U-Boot, installer, configuration tools and package repository. Track upstream changes and classify patches; validate upgrades through testing before stable promotion.
- Prefer cohesive functional blocks and targeted CI; reuse unchanged accepted binaries and avoid repeating FW-01–FW-06 without a relevant change or concrete failure. Runtime transaction checks and required release gates are never waived.
- No public SPI write authorization, release publication, or destructive operation by roadmap status alone. Keep private evidence and keys out of Git.
- Defer additional boards/SoCs, universal images, app store, A/B OTA, custom mobile shell and cloud device management until after 1.0 unless a proven Stable blocker requires a scope change. MSI-CI-HUB is an optional build optimization, not a release prerequisite.

## Original implementation roadmap and historical checkpoints

| ID | Scope | Status |
| --- | --- | --- |
| OPI-000 | Working reference prototype | Done (one physical board) |
| OPI-001 | Inventory and reference materials backup | Done (selective backup, not full disk image) |
| OPI-002 | Repository foundation | Done (CI 48047803751) |
| OPI-003 | Kernel package, verified sources, patch provenance, initramfs | In progress: OPI-003a/b complete (static checks); OPI-003c complete (CI 48067473636, validated artifact 16174579356); OPI-003d container acceptance complete (CI 48078796647, artifact 16176655793; physical boot/migration pending OPI-010); OPI-003e upstream tracking and patch classification planned (design only) |
| OPI-004 | Board-specific U-Boot package, explicit update utility, boot menu, recovery and SD/NVMe boot | In progress: software candidate/packaging acceptance complete (CI 48083793919 and 48083794032, package artifact 16179375482); live flash, boot menu and recovery pending physical gates; see [bootloader scope](bootloader/README.md) |
| OPI-005 | Shared Base foundation, mandatory networking/SSH, configuration core and CLI/TUI | In progress: Base and implemented first-boot SSH lifecycle accepted in container (Base CI 48091749810, artifact 16182861797; SSH job 147575215129 in CI 48094048647, evidence artifact 16182362893); physical systemd/getty/setting application acceptance remains open |
| OPI-006 | Phosh Touch, optional desktop profiles and adaptive Control Center GUI | In progress: Touch package layer accepted (CI 48096061401, artifact 16184156350); desktop profile backend, gated login and GTK4/Libadwaita frontend implemented; desktop layers accepted (CI 48097867054, Base artifact 16183293981, Touch artifact 16185215716); synchronous first-boot selection and CLI/Phosh offline systemd switching accepted (CI 48099924051, Base 16184817401, Touch 16185372292); all five profile package plans resolved on ARM64; Control Center inventory/presets accepted (CI 48101260889, Base 16184019627, Touch 16184879619); all optional desktop native installation and offline activation checks passed (CI 48101260788); Desktop=Xfce preset and all optional-profile repeat checks accepted (CI 48102586058 and 48102584815; Base 16186782318, Touch 16185649297); implemented profile/inventory software acceptance complete; remaining tuning/GUI authorization and physical login acceptance open |
| OPI-007 | SD-first Base/Touch images, first-boot profile/package selection and migration to NVMe/eMMC | In progress: accepted final profile-layer inputs pinned; microSD candidate images accepted (CI 48104693424, Base 16185569386, Touch 16187898029); guarded SD expansion and retry passed for both variants (CI 48106438176; Touch artifact 16187787943; Base upload skipped after unrelated migration fixture failure); measured usage Base 3.17 GiB / Touch 5.76 GiB including boot; offline migration fixture passed (CI 48108212023; source byte-identical); compact 5/8 GiB images and expansion accepted (CI 48108903343; Base 16190371012, Touch 16188958077; occupied 2.03/3.54 GiB including boot; available root 46.07%/49%); offline copy repeat passed (CI 48108903329); full Base migration to both loop targets passed (CI 48110262426); reusable offline image transaction and regeneration of both initramfs accepted (CI 48112143420); physical boot, actual target write backend and recovery remain open; see [installer](installer/README.md) |
| OPI-008 | Build CI, signed package repository, checksums and release provenance | In progress: [accepted artifact manifest](release/alpha-inputs.json), signed staging and native client upgrade/reinstallation verified (CI 48113506246); unknown key, unsigned/tampered databases and oversized package correctly rejected (CI 48114232589); all strict negative cases passed (CI 48114966789); immutable testing/stable snapshots, owner-signed approval and local TLS/Pacman accepted (CI 48116040614); version-pinned GitHub Releases plan and image signature/reconstruction acceptance passed (CI 48117066544); staging software acceptance complete; actual owner key, remote HTTPS validation/publication and kernel-version upgrade remain open; see [release staging](release/README.md) |
| OPI-009 | Security, privacy and license audit | Automated image/evidence acceptance passed (CI 48120209207, 48124207291); broad audit closed for private testing, focused release blockers remain: relevant security fixes, required source/notices and redistribution rights, independent review; [audit](security/README.md) |
| OPI-010 | Clean installation, upgrade, rollback, recovery and physical tests | In progress: [spare SD acceptance plan](docs/physical-acceptance.md), Touch first; [installation guide EN/RU](docs/installation.md) prepared; initial Touch SD boot, SSH/GNOME/Phosh demonstrated, ZRAM and Wi-Fi/BT initialization after local repairs; OPI-010-FIX-01/RC-02 accepted in CI 48160266339 (Base 16217210572, Touch 16214109048); OPI-010-UX-01 source and targeted CI, repeat physical acceptance pending; real target migration/SPI write backend, upgrade and recovery gates open; engineering A–G and targeted P6 7/7 PASS; FW-01–FW-06 PASS on reference board; public writes NO-GO |
| OPI-011 | Public alpha release | Planned |

Release gates: source provenance, package ownership, working upgrade and rollback, clean install on spare media, verified artifacts and license compliance. Reference hardware is not a substitute for clean-install testing.

Kernel update and recovery design: [EN](docs/kernel-lifecycle.md) / [RU](docs/kernel-lifecycle.ru.md). No scheduled updater, public package repository or automatic rollback is enabled yet.

## Alpha execution policy (owner direction, 2026-12-08)

Retain the original functional roadmap, including kernel maintenance, signed package distribution, and U-Boot build/update tooling. Prefer cohesive implementation blocks, one commit and targeted CI per block. Reuse the physically working v2.1 reference and accepted artifacts; no duplicate comparison of manual and CI kernel binaries, repeated architecture audits, or rebuilds for documentation/unrelated changes. Combine Base/Touch and final physical acceptance where practical. Run full regression only at integration/release gates or when a relevant change requires it. Do not waive source/signature checks, package install/boot acceptance, privacy/license checks, clean installation, or recovery before bootloader writes. Advanced automatic rollback and touch boot menu must not delay alpha unless needed for safe operation; do not advertise unverified features.

Control Center architecture and acceptance: [docs/control-center.md](docs/control-center.md).

Kernel installation evidence and migration procedure: [docs/kernel-installation.md](docs/kernel-installation.md).

### OPI-010 — FIX-02/FIX-03 checkpoint

FIX-02: native Base and Touch image checks passed (CI 48188568976; artifacts 16230816489 and 16229914579). FIX-03: EN/RU wizard regression passed (CI 48189338179). Combined images use a TUI-only overlay, no package installation or kernel rebuild. Physical retest and NVMe/eMMC remain open.

### FIX-04 — unified configuration center

EN/RU frontend, Linux VT rendering fixes and existing utilities in `sudo opiarch-config`; in-place frontend update. CI and physical acceptance of the new frontend are pending. [Instructions](docs/fix04.md).

## Alpha feature freeze — 2026-12-09

Owner-reported physical acceptance on Orange Pi 3B v2.1: FIX-04.1 commit `18852b52648c851b23277070ce4f4837646eab3d`, local update artifact 16235363659, CI 48202024180. All nine TUI checks PASS: SSH without manual TERM, compact language/main menus, one-based numbering, alignment/contrast, physical Cyrillic, readable font, saved language, large diagnostic viewers. Owner screenshots corroborate menus, local report, disk listing, package presence and zero failed systemd units. No private photos, network identifiers or logs are committed. Earlier Touch tests confirmed Phosh, locale/timezone, settings apps/icon, optional packages, single Ethernet IPv4/default route, mirror ranking and all four firmware hashes; Wi-Fi and Bluetooth controllers appeared after reboot. New-image Wi-Fi association and Bluetooth pairing not established by this evidence. Diagnostic labels/EXIT remain partly English and SSH palette is terminal-dependent; nonblocking. Journal messages and stale pre-NTP RTC timestamps are not evidence of failed services; no claim that all kernel messages are resolved.

Freeze feature scope at FIX-04.1; only confirmed release blockers, safety and documentation changes permitted. Final candidate images are overlays of FIX-04 CI 48198812938 (Base 16235590613, Touch 16236051575), no target package transactions or kernel/bootloader rebuild. Clean first boot of final images, Base physical acceptance, physical NVMe transfer/recovery, focused independent Codex review and existing public release gates remain open. No public release authorized by this checkpoint.

## OPI-010-SPI qualification

Owner reported two matching full 16 MiB SPI reads and an independently transferred matching backup. Installed prefix differs from pinned candidate; ordinary boot version matches the modern SPI FIT and independent RAM access passed; physical restore remains untested. Original candidate 16177464299 is reused without rebuilding U-Boot. New spi-layout, spi-audit and restore-plan commands verify exact pinned image/map/config, compare current SPI twice and compute erase-rounded intended bytes and full readback hash; update/restore remain blocked. Tests exercise full restore with an injected NOR backend only. Configurator exposes read-only audit and explicit local verified backup. The guarded MTD backend is implemented but live writes remain disabled until independent review, layout/authentication and explicit physical authorization. Frozen Alpha images remain tied to 8f8885a; SPI tooling was initially a separate qualification overlay; see the later A–G and P6 checkpoints for the scope of subsequent physical observations. Keep backups private.

### OPI-010-RECOVERY
Separate pinned MaskROM RAM-boot candidate and focused CI implemented; CI 48213690090 passed; physical independent RAM boot and normal return 11/11 PASS. See [RAM recovery](docs/ram-recovery.md). SPI writes remain blocked; no rebuild of frozen Alpha images.

### OPI-010-SPI-WRITE
Guarded MTD transaction backend, signed approval contract, full readback and TUI entry implemented; targeted CI 48219454945 passed. No signer enrolled, layout not authorized, physical write/restore not accepted. [Procedure](docs/spi-write.md).

SPI-WRITE baseline 8e3d2ad: all six CI passed. Offline layout evidence and unsigned approval preparation; independent Codex review and old environment approval remain pending, no signer enrolled. [Review task](docs/codex-spi-review.md).

2026-12-09: b9e635c CI 6/6 PASS (SPI 34/34); owner-reported original FIT/GPT layout recorded with fixed minimal update erase ceiling 0x1b2000. [Evidence](docs/spi-layout-review.md). Old environment not approved; independent Codex review pending. No signer enrolled, no write authorized.

Independent SPI audit [PR #3](https://github.com/JstexKU/OpiArch/pull/3), hardening [Draft PR #4](https://github.com/JstexKU/OpiArch/pull/4). Signer enrollment and physical writes remain NO-GO; exact candidate sidecars pinned, independent physical write gate disabled. Further physical evidence and independent acceptance pending.

**Draft PR #11 engineering qualification.** The [engineering build guide](docs/engineering-sd.md) covers Base and Touch with the matched kernel and Rockchip OTP module. The [A–G results](docs/spi-physical-qualification.md) record the completed engineering checks and offline SPI comparison. Physical SPI write and restore qualification remains open.

### OPI-010-FIRST-WRITE-QUALIFICATION (historical checkpoint) — 2026-12-11

- PASS: engineering A–G in recorded scope; P1–P5 software gates at `785eb3c` (3/3 CI); P6 targeted physical observations **7/7 PASS** with the verified temporary tools, not an installed final write-enabled package. Initial B refusal and later 13/13 PASS recorded in [physical qualification](docs/spi-physical-qualification.md).
- Next: [private engineering admission checklist](docs/spi-write.md#private-first-write-admission-checklist), explicit owner decisions on layout and separate first-write authorization, then one controlled update and a separately authorized restore. No enrollment yet. Both production and first-write gates remain false in the public/Draft branch.
- Pending: physical update, independent recovery after actual update, full-original restoration/readback and ordinary boot, review of signed live authorization, final package/image acceptance, other release gates. No need to rerun A–G/P6 without a changed dependency or concrete reason; live transaction preconditions still apply. No public release authorized.

Console/SSH first-boot fixes from `b09c7aa` passed CI; the next Base/Touch build needs refreshed pinned inputs containing the mandatory console packages. This documentation checkpoint does not rebuild images or kernel.

## FW-01–FW-06 — completed reference-board engineering cycle (2026-12-11)

**PASS for the controlled physical update/restore cycle on one Orange Pi 3B v2.1; NO-GO for public production writes.** Owner-reported console results, not an independent review of raw transaction logs. Public tools: `785eb3c`, [SPI CI 48804706868](https://github.com/JstexKU/OpiArch/actions/runs/48804706868); engineering Touch `653d148`; independent RAM Recovery `1c44953`. Earlier A–G and P6 results remain valid in their recorded scope.

| Stage | Owner-reported result |
| --- | --- |
| FW-01 | PASS — private inputs, board reference and independent original custody prepared. |
| FW-02 | PASS — exact layout, separate local Ed25519 signer, keyring review, board/case binding and external USB ext4 ledger; both gates initially closed. |
| FW-03 | PASS — private root-controlled tmpfs backend with engineering gate only; original matched live NOR; candidate verified; 310 changed 4 KiB sectors within [0, 0x1b2000), suffix preserved. Separate signed update grant and ready plan; explicit owner authorization; physical update and double full readback reported PASS. Update result copied privately to workstation. |
| FW-04 | PASS — cold ordinary boot reported OpiArch U-Boot `2026.01-g127a42c7257a`, kernel `7.3.8-opiarch-pciefix`, SD root/boot, SSH, zero failed systemd units. |
| FW-05 | PASS — independent MaskROM RAM Recovery marker confirmed again; separately signed restore plan, explicit owner authorization; owner confirmed physical restore PASS (wrapper requires 310 changed sectors, double full readback and original digest equality). |
| FW-06 | PASS — ordinary cold boot returned the original Armbian U-Boot `2026.01_armbian-2026.01-S127a-Pf040-H1795-Vba38-B56a7-R448a`, same OpiArch kernel and SD root/boot, SSH, zero failed units. Temporary RAM deployment no longer active after reboot. |

The tested pair's approved erase ceiling is 434 sectors; only 310 changed, not a bulk erase. The full 16 MiB intended original was restored per backend result; no NVMe write was authorized. Private original, board identifiers, approval IDs, key material, ledger UUID and raw logs stay off Git. Restore JSON transfer and independent inspection of private journal/receipt evidence have not been independently confirmed here. No deliberate physical power interruption was tested; QEMU fault tests are not hardware interruption evidence. Public package and both public gates remain disabled; no production enrollment, automatic promotion, public release or blanket qualification of other boards/layouts. Do not repeat the completed physical cycle unless a relevant dependency changes or concrete evidence warrants it. Live transaction checks remain mandatory.

Next: integrate the closed-gate public stack, refresh pinned rootfs inputs with console packages, reuse the validated kernel and exact U-Boot bytes, repackage changed tools, assemble Base/Touch and proceed to physical installation/migration acceptance. Public release and production-write decisions remain separate.

## OPI-011A — working branding

Version 0.1.0-2 was published in Base/Touch by [CI 48859447247](https://github.com/JstexKU/OpiArch/actions/runs/48859447247). Version 0.1.0-3 adds signed Fastfetch, local Bash/Fish banners, desktop defaults and login branding, and a separate graphical initramfs for Touch. Base starts in text mode. The [branding documentation](branding/README.md) describes the diagnostic and stock boot entries. Candidate image acceptance follows the image-refresh checks. Hardware validation and trademark review remain release gates.

## OPI-011B — modular management

Common management registry and JSON protocol for Control Center, Config TUI and CLI. Desktop changes retain existing Polkit controls. Storage, bootloader, update and snapshot capabilities expose current status. Read the [management guide](docs/management.md). Live display/input acceptance remains on the hardware checklist.

## OPI-011C — hardware and desktop integration

Touchscreen mapping, NetworkManager session controls, firstboot dialogs, system identity and scoped Touch menus are prepared for hardware retest. Public firmware distribution and the SD Wi-Fi association issue remain open. See [the hardware matrix and retest plan](docs/hardware-integration.md).

- OPI-011C-FINAL prepares complete Desktop profiles and a checksum-bound Base/Touch
  refresh using the accepted boot artifacts. Full AP6256 redistribution remains blocked.

- OPI-012 adds signed system updates, fixes optional application authorization
  and prepares the Touch login handoff for hardware acceptance.

- OPI-013 adds pre-update Btrfs recovery points and a verified alternate-root
  Extlinux recovery path. Board boot qualification remains pending.

- OPI-014 adds reviewed performance profiles, telemetry and conservative power controls.
  Hardware acceptance and the combined Base/Touch image build remain separate.

## OPI-015 — Control Center and engineering refresh

- Package and snapshot operations use the existing signed Pacman and Polkit paths.
- Base and Touch reuse the accepted kernel, initramfs and U-Boot. The image
  checker verifies the radio modules against the accepted kernel ABI.
- [Physical checks](docs/management.md#opi-015-engineering-acceptance) remain
  open for compact login, offline recovery, RTC, Keenetic association and PanVK.

## OPI-016 — recovery lifecycle and hardware integration

- Recovery keeps both roots and provides explicit boot selection and completion.
- Private builds consume a reusable, verified AP6256 package.
- RTC sync and display preview are ready for targeted checks on the board.
- Boot EDID overrides and compact GDM/Phosh keyboards require further work.

OPI-017 adds reviewed preparation into private regular images. Physical
NVMe/eMMC write, shared-partition preservation and boot acceptance remain gates.

## Signed package channels

OPI-018 adds signed generation staging and a managed Pacman repository. The owner publishes the first generation and enrolls the signing key. [Signed package channels](docs/package-repository.md)

## External backups

OPI-019 adds encrypted Restic repositories and prepares new offline images from verified backups. Physical boot of a recovered device awaits acceptance. [Guide](docs/backup.md).

## Alpha 0.1.0-alpha.1

OPI-020 freezes the feature set. See the [release notes](RELEASE_NOTES.md) and [acceptance checklist](docs/alpha-acceptance.md) for current status. Older engineering images are historical results or reuse inputs.

### OPI-022 final Alpha fixes

Only the accepted RTC, display, dialog and offline recovery defects are in scope. OPI-023 is the separate publication step. Recovery Kit remains experimental.

## OPI-030 candidate

See [Management](docs/management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

## Live migration candidate

Use the [live migration guide](docs/management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

## OPI-031

Review the [candidate update procedure](docs/touch-update.md#updating-the-opi-031-candidate) to update an existing microSD installation. SPI authorization and physical storage qualification remain separate.

## OPI-032

Deliver the migration planning, SPI review and wallpaper picker fixes to the installed candidate. Recheck these paths on the board before building the final images.

OPI-032-FIX2 targets local migration authorization and both source-capture failures. Public SPI writes and physical boot qualification remain separate.
