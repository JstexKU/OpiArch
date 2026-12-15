# OpiArch management

`opiarchctl` exposes the same static module registry that drives the Control Center
and the post-firstboot Config TUI. Status output is local. The management package
depends on Python and console tools; the GUI package adds GTK4, Libadwaita and Polkit.
Installed frontends use the stock firstboot, desktop, inventory, installer and
bootloader backends for their respective operations.

## Command line

```bash
opiarchctl modules --json
opiarchctl capabilities
opiarchctl system status --json
opiarchctl desktop plan --profile xfce --group console --json
opiarchctl storage status
opiarchctl bootloader status
opiarchctl diagnostics report --format txt
opiarchctl diagnostics export --format json --output ./opiarch-report.json
```

With `--json`, standard output contains a single response envelope. It has
`schema_version`, `module`, `module_version`, `operation`, `ok`, `data`, `warnings`,
`capabilities` and `requires_reboot`. Errors contain a stable `error.code` and
EN/RU `error.message`. Exit codes 2–11 cover, in order, invalid argument,
unsupported operation, missing component, authorization failure, busy,
precondition failure, operation failure, timeout, cancellation and stale plan.
Automation can ignore unknown additive fields within schema version 1. Without
`--json`, most CLI views print indented data; diagnostic text is available
explicitly with `--format txt`.

## Authorization and module coverage

| Section | Current operations | Authorization |
|---|---|---|
| System, Updated packages, Performance, Storage, Snapshots, Bootloader, About | Status and capability reasons; migration is a read-only plan | User |
| Desktop | Status, profiles, presets, groups, plan, apply; a full signed upgrade is an explicit install option | Existing separate Polkit actions in GUI; administrator CLI/TUI |
| Network | Interface and service status; plan and apply Bluetooth power; legacy Network menu retains connection changes | User for status; administrator for changes |
| Appearance | Preview and select wallpaper in GNOME/Phosh user sessions; local banner preference with branding 0.1.0-4; existing VT font controls | User for session settings; existing local VT flow for system console |
| Regional | Status; plan and apply hostname, locale, timezone and keymap using firstboot validation | User for reads; existing administrator context for writes |
| Diagnostics | Preview and export restricted TXT/JSON | User; file export refuses existing files |
| Future updates, snapshots, rollback, performance presets and SPI/physical storage writes | Capability state and reason | Existing independent gates or later milestones |

Run `opiarchctl desktop plan --profile xfce` and review the current and proposed
profiles, packages, warnings and restart requirements. Apply the same arguments
and add `--confirm <plan_token>`. Add `--install` only if the reviewed plan calls
for package installation. GUI authorizes through the existing fixed Polkit
helpers. CLI launched as the administrator and the existing post-firstboot TUI
retain their existing privilege boundary. The privileged helper recomputes the
plan after taking the shared firstboot lock. The digest is a stale-state check
and the authorization checks still run independently. Passwords and the
contents of Wi-Fi profiles are excluded from diagnostics. Reports use a typed
allowlist, are written locally with mode 0600 and are available for preview.

In the Control Center the sidebar is searchable and collapses on smaller
windows. Performance polling runs only while that page is visible. The Config
TUI retains the authenticated maintenance commands and adds the same twelve
status sections. Existing CLI command names and their supported arguments
remain available.

## Module development and packages

Register modules and operation categories explicitly in
`desktop/management/registry.py`. Use fixed argument vectors for command
adapters and represent missing data with null or a capability reason. Validate
plans again inside the authorized operation and the appropriate lock. Test
JSON responses, missing components and preserved privilege boundaries.

`scripts/package-management.sh stage DIRECTORY` checks the same payload
assembly used by both PKGBUILDs. `build DIRECTORY` builds the two architecture-
independent packages in an Arch build environment. Package integration targets
future OpiArch assembly. ### Migrate the accepted Alpha overlay

Use the helper from a verified OpiArch checkout with signed local archives
from your trusted package pipeline. Run it during a maintenance window
with other Pacman and OpiArch management operations idle. The configured
system Pacman keyring must already trust the package signer.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install \
  ./opiarch-management-PACKAGE.pkg.tar.zst \
  ./opiarch-control-center-PACKAGE.pkg.tar.zst \
  ./opiarch-branding-PACKAGE.pkg.tar.zst
```

Supply the adjacent `.sig` files. Omit the branding argument if a compatible
branding package is already installed. System dependencies must be installed
before migrating. The helper uses a local Pacman transaction with required
trusted signatures and no synchronized repositories. It checks every payload
path against the Pacman database before parking an unowned file. The approved
overlay paths, exact fingerprints and file modes are pinned to Alpha image
commit `943810e`.

Modified overlay files stay active by default. To install the packaged version
while retaining a particular original in the private backup, review the
difference and pass `--archive-modified usr/…` for that exact path. Conflicts
with another package, unexpected paths and symlinks stop the migration.
Subsequent Pacman upgrades preserve local changes to the management JSON
defaults and dialog theme through package backup metadata.

Backups and a checksum manifest are saved under
`/var/lib/opiarch/management-migrations/alpha-…`. A failed transaction
automatically restores unowned files when their paths are free. After an
interruption, use `sudo /usr/bin/python -I scripts/migrate-management.py restore
alpha-…` once Pacman is idle. Recovery preserves any package-owned or
otherwise occupied paths for administrator review. User homes and firstboot
state are outside the migration.

[Русский](management.ru.md)

## Updates and optional applications

Use `opiarchctl updates check`, `updates status --json`, `updates history`
or `updates changelog --package mesa`. Review the plan before running
`sudo opiarchctl updates apply --confirm PLAN_TOKEN`. Control Center uses
the dedicated active-session administrator Polkit action.

Checks use the temporary pacman-contrib database and keep their last result
in per-user state. The privileged helper rechecks the plan and verifies
repository signature settings, available space, the database lock and the
configured boot mount before a full Pacman transaction. The changelog
shows the installed package's change history when provided, alongside a
repository upstream link. The transaction view displays recent ALPM history.
Installing applications for the current desktop retains its active profile
and login manager. Btrfs snapshot and rollback operations remain separate.

## Touch acceptance for the next image

Verify the OpiArch Phosh session is the only choice on clean Touch and
that choosing GNOME restores its upstream entry. Verify one password
prompt at GDM, and manual locking and idle locking after admission into
Phosh. The one-shot handoff covers a new active local `gdm-password`
Wayland session with matching UID, unlocked and non-idle logind state.
Fresh board logs are still needed to distinguish the original second
prompt from an independent idle, suspend, or lock event.

Exercise 800×480, 1024×600, 1280×720 and 1920×1080 at 1× and supported
2× in both orientations. Check the user chooser, on-screen keyboard,
power controls, lock screen and Polkit dialog. GDM and Phoc keep their own
display configuration. Combined rotation, scaling and the upstream
lockscreen at small logical resolutions still require hardware acceptance.

Check RTC presence, the saved systemd clock and NTP synchronization in
`opiarchctl system status --json` after a cold start with and without a
network. GDM starts without waiting for NTP. The observed August date
alone does not distinguish an RTC problem from the clock fallback epoch.

Use the [owner-only AP6256 build](engineering-sd.md#owner-only-ap6256-build)
for future authorized private images. The firmware package is preinstalled
before firstboot. Public redistribution remains blocked. The Keenetic
association failure with `status_code=16` and all-zero BSSID remains open.

## Btrfs recovery points and offline recovery

Run `sudo opiarchctl snapshots create --title "Before maintenance"` or use
the Snapshots page in Control Center and `opiarch-config`. Use
`opiarchctl snapshots plan --action restore --snapshot ID --json`, review the
point, then `sudo opiarchctl snapshots apply --action restore --snapshot ID
--confirm TOKEN`. The same plan/apply sequence supports `delete`, `protect`
(with `--value on` or `off`) and `cancel` before offline staging starts.

The default policy requires a recovery point before a managed full update,
optional package installation, or a desktop change after firstboot.
The point pairs a read-only system subvolume and Pacman inventory with a
SHA256-bound copy of the exact selected Extlinux kernel, initramfs and DTB.
Matching installed kernel modules are required. The user home, logs, package
cache and snapshot store remain in separate subvolumes. The UI reports boot
copy bytes and filesystem usage, without claiming an exclusive snapshot size.

Administrators can create `/etc/opiarch/snapshots.json` with
`before_update`, `before_packages`, `before_desktop`, `periodic`,
`keep_automatic` and `minimum_free_mib`. Enable
`opiarch-snapshot.timer` for daily snapshots. Automatic retention keeps
protected, manual and scheduled recovery points. The free-space floor
blocks further creation before the filesystem fills.

Boot independent Recovery with the Management package and mount only the
target Btrfs top level (`subvolid=5`) and its matching FAT32 by verified UUID.
Run `opiarch-snapshot-recovery plan --top /mnt/opi-top --boot /mnt/opi-boot
--snapshot ID`, then repeat with `stage` and `--confirm TOKEN`. Select the
new OpiArch recovery entry manually in Extlinux. It points at a writable
clone and its matching boot assets. The original boot default and root
remain available. Collisions and interrupted staging require inspection.
Physical boot of the generated entry still needs board acceptance.

Keep an independent backup on a different device.

## Performance, power and thermal controls

```bash
opiarchctl performance status --json
opiarchctl performance plan --preset balanced --json
sudo opiarchctl performance apply --preset balanced --confirm PLAN_TOKEN
opiarchctl performance diagnostics
opiarchctl performance session
opiarchctl performance benchmark --seconds 3
```

Control Center and `opiarch-config` expose the same profiles and reviewed
changes. Use the **Custom** profile for a supported CPUFreq policy, Panfrost
devfreq device, disk scheduler, hardware backlight, ZRAM, swappiness or
warning threshold. For example, give both plan and apply
`--preset custom --settings '{"swappiness":60,"warning_c":80}'`. A device
change uses `{"devices":{"cpu:policy0":{"governor":"schedutil"}}}` only when
that policy and governor appear in status. Use **Restore defaults** to restore
the values saved before the first change. A one-shot service reapplies validated
settings and tolerates missing devices. With power-profiles-daemon active,
standard profiles are delegated when advertised. Other competing system
services prevent competing CPU/GPU writes.

Balanced is the default profile label. Power Saver, Performance and Server
use available governors and preserve kernel thermal rules. ZRAM presets
are staged in an OpiArch-owned zram-generator drop-in and take effect at boot.
No active swap is recycled during the change. Session settings retain screen
locking and limit the power button to interactive or no action where supported.
For XFCE and Plasma use their native session power panels. No sleep state is
enabled by the performance manager. HDMI brightness depends on an exposed
hardware backlight. Fan speed is reported when hwmon exposes it. Fan curves
and GPU utilization remain unavailable without confirmed interfaces.

The GTK overview polls only while visible, uses lightweight kernel counters,
and keeps notification history in the user's state directory. Extended process,
media and Btrfs diagnostics run on request. The bounded benchmark can be
cancelled and stops at the warning temperature when a sensor is available.
The optional `benchmark` group installs measurement tools through the signed
Update Manager and OPI-013 recovery-point policy.

### Next engineering kit

First retain the known Base/Touch inputs and the verified kernel, DTBs, U-Boot
and initramfs. Run the existing engineering build against the final OPI-014
commit as a separate task, using the current management and frontend packages.
Use the private owner-provided AP6256 path only where licensed. Recheck
OPI-012 login, OPI-013 offline recovery and the published Wi-Fi association,
PanVK, HEVC/VP9 and sleep limitations on hardware. Check CPU policies, fan and
battery sensor identity, and supported power states on the actual board before
raising their acceptance status.

## OPI-015 engineering acceptance

Arch Linux ARM repositories commonly inherit `SigLevel` from `[options]`.
OpiArch now checks what Pacman resolves for each repository. Package signatures
and trusted keys are required. The standard `DatabaseOptional` is supported.
Configuration, signature policy, signing keys, signatures and mirror failures
have distinct messages. An unsafe policy error identifies the repository.

On a spare SD, use **Updates → Check for updates**. Check the last successful
and failed attempts independently. Open the reviewed package list before
starting a full update. In **Desktop and applications**, select the `hardware`
group and review the missing packages before confirming. The backend checks
repositories, dependencies, storage and locks before saving a required point.
A failed precheck should leave the recovery-point list unchanged. A started
transaction records its result in the associated point.

Create a test point in **Snapshots and recovery**. Protect and unprotect it,
schedule and cancel offline recovery, then delete it. Confirm the list refreshes
after each operation. Repeat with a protected point to check that deletion is
blocked. Perform offline recovery on a disposable SD containing a test file in
`/home` and verify the file and the matching boot entry survive.

On the MPI7002 at 1024×600, test the GDM keyboard including space and number
layout, one successful login, then normal Phosh locking and unlock. Check long
Russian confirmations with the keyboard open. In **Appearance**, check the
current mode and touchscreen mapping. Native display settings handle mode
changes. Check the clock before and after NTP, and with the network disconnected.
The regional page reports time status. RTC writes still require separate
qualification.

With authorized private AP6256 inputs, collect **opiarch-radio-evidence** on the
existing NVMe system and the spare SD only when the owner performs the next
physical test. Use a fresh WPA2-AES-only profile on both and compare live FDT
and SDIO runtime PM. Keep the Keenetic association timeout and PanVK open until
a successful physical check. Hosted candidates check the driver ABI and exclude
the private firmware.

## OPI-016 recovery and hardware controls

When an offline recovery is prepared, **Snapshots and recovery** shows the
active root, Extlinux default and available actions. On an existing staged
recovery, use **Refresh recovery boot details** once. Review the change before
selecting the recovered or original root for the next restart. These choices
change the persistent Extlinux default. Confirm the recovered session while
booted into it. After returning to the original root, **Finish recovery**
archives the operation and releases the pending slot. Both roots and the
recovery's boot assets are retained.

The RK808 clock is written in UTC after NTP has synchronized. The service
checks the clock against systemd's saved network-time floor and reads back the
RTC after a write. Regional settings offers the same checked operation via
administrator authorization. Without NTP, boot proceeds using the existing
systemd clock handling.

Since Management 0.1.0-16, an automatic RTC run skips the current cycle
when another operation holds the shared management lock. The journal
reports `verified: false` with `reason: BUSY`. The timer retries on its
normal schedule. A manual request still reports the lock error.

Display preview supports advertised modes, refresh rates, scaling, rotation and
the primary output in a compatible local session. An unconfirmed preview is
rolled back by a user timer. An EDID can be checked or exported, with boot-time
override setup still requiring a separately validated boot implementation.
See [hardware integration](hardware-integration.md#opi-016-radio-and-display).

## Signed package channels

OPI-018 adds signed generation staging and a managed Pacman repository. The owner publishes the first generation and enrolls the signing key. [Signed package channels](package-repository.md)

## Embedded recovery and wireless firmware

In **Snapshots and recovery**, create a point, schedule it, then choose
**Prepare recovery on this device**. If the point was scheduled before the
upgrade, refresh the boot details first. Preparation verifies the snapshot and
its boot files, creates a separate writable Btrfs root, and preserves the
original Extlinux default. Select **Boot recovery on next restart** explicitly.
From the alternate root, confirm the recovery, select **Boot original system
on next restart**, then finish recovery after booting back into the original
system. Independent offline Recovery remains available if the system fails to
start. The terminal menu exposes the same actions. In the CLI, review
`opiarchctl snapshots plan --action prepare-recovery --snapshot ID`, then use
`snapshots apply` with the same options and `--confirm TOKEN --polkit`.

In **Wi-Fi & Bluetooth**, read Wi-Fi and Bluetooth state separately. The report
omits addresses, network names and credentials. On the supported board, select
the private AP6256 `.pkg.tar.zst` with its matching `.sig` beside it. Import
requires a signer already trusted in the Pacman keyring and the installed
`wireless-regdb` dependency. The archive is verified against the package
identity and firmware hashes. Pacman owns the installed files and manages
removal, and Management follows the configured pre-package recovery-point
policy. Restart to load the firmware. A signed local archive can be used
offline. No compatible public AP6256 firmware package has been established.
Use the terminal menu or `opiarchctl wireless plan --action install --path FILE`
and `wireless apply` with the same options plus `--confirm TOKEN --polkit`.
For removal use `--action remove` without a path.

`opiarch-install plan --target /dev/disk/by-id/ID` remains read-only. Recheck
with the same alias and `--recheck-token TOKEN` within 5 minutes. The token binds
the boot session and target inventory. `opiarch-install image-plan`,
`image-apply` and `image-report` use the existing Management installer with an
offline source image and a new private regular image through temporary loop
devices. Physical migration remains disabled.

### Live microSD to NVMe candidate

In **Storage**, select **Migrate installed system to NVMe or eMMC** in Control Center or `opiarch-config`. Review the target model, capacity and stable by-id path. Confirm erasure of that target and authorize as local administrator. No external owner approval is used for storage. The CLI equivalent is:

```bash
sudo opiarchctl storage live-plan
sudo opiarchctl storage live-plan --device /dev/disk/by-id/ID
sudo opiarchctl storage live-apply --device /dev/disk/by-id/ID --confirm TOKEN
sudo opiarchctl storage live-report
```

Use the token printed for the exact target. It is single use, bound to the boot and target inventory, and expires after 10 minutes if unused. Once accepted, it is consumed. Preparation can exceed 10 minutes. Before partitioning, the backend independently checks the source and target again while holding the exclusive disk descriptor. If the target or partition layout changes, generate a new plan. Progress includes source checksum comparison and target verification. A failure report identifies the phase and whether target writes may have begun.

The executor blocks managed changes and Pacman, snapshots root and home with
Btrfs, and compares inode timestamps, metadata and checksums in immutable home snapshots
that bracket the root snapshot. Boot files are hashed before and after the capture. Cache and logs are
captured separately. This establishes filesystem crash consistency, with no
application-specific quiescing. Close writing applications and retry if home
changes during capture. Space for a full source image is unnecessary. The
executor needs room for temporary boot files and Btrfs copy-on-write metadata.
Only an approved target is partitioned. A failed operation may leave the
target partially written. After power loss, boot the original SD and inspect
the journal and any retained `/.snapshots/.opiarch-live-*` snapshots before
retrying. Never remove a Pacman lock if its writer is still running.

A verified migration prepares an NVMe Extlinux menu for compatible external
U-Boot. For SD U-Boot, it adds an alternate entry to the original SD without
changing the default. This entry uses fixed copies of the NVMe boot assets.
After a kernel or initramfs update, treat the SD alternate entry as stale
until it has been staged again. To return to the original system, select the
original SD entry. Shut down the NVMe system before starting the SD copy or
running either copy elsewhere, as system and SSH identities are preserved.
Autonomous boot depends on independently verified compatible SPI U-Boot.

## OPI-031 candidate

Appearance decodes WebP previews explicitly. OpiArch Violet offers
independently reversible Foot and Starship templates based on the owner's
palette. The firmware catalog displays configured repository metadata.
For AP6256, use the verified signed local package or review the same package
in a configured HTTPS repository. For example, use
`opiarchctl wireless plan --action install --source REPO`, then use
`wireless apply` with the same arguments plus `--confirm TOKEN --polkit`.
The applied package must match the pinned payload hashes and pass both the
detached signature check and Pacman's trusted-signature policy. The Broadcom
meta-candidate does not establish Orange Pi calibration compatibility.

Control Center can review an SPI candidate and create a private, double-read
backup. Writes remain governed by signed authorization. eMMC migration
uses the user area and verifies the loader readback. On-board eMMC boot is pending.

## SPI engineering authorization

Public SPI writes remain closed. Installing or migrating to NVMe does not require changing SPI. On a qualified maintenance fixture, the steps below still apply. A future autonomous SPI workflow needs signed compatibility-policy verification and separate qualification of local authorization, rollback and recovery.

SPI retains qualified RAM Recovery, the active foreground text console,
hardware OTP validation, exact erase range, offline backup, isolation and
the ext4 USB replay ledger. Prepare the original backup first with
`sudo opiarch-boot backup --device mtd0 --output /var/lib/opiarch/spi-original`
and verify a separate off-board copy. Run
`sudo opiarchctl bootloader register --device mtd0 --value LEDGER_UUID`.
Have the owner review and sign the JSON, and install it as
`/etc/opiarch/physical-approval/spi.json[.sig]`.
Use `bootloader authorization --device mtd0 --action update --value verified-offboard-backup` (or `restore`)
to generate the separate operation approval in the current Recovery boot.
By signing, the owner attests the reviewed layout, verified off-board backup
and observed clock. Use the existing qualified primary EdDSA signer;
place `approval.json` and `approval.json.sig` under
`/etc/opiarch/physical-approval/spi-transaction/`.
Use `opiarch-config` on the active local console to review and execute,
or use `bootloader transaction-plan` and `bootloader execute` with the
same device/action and the exact confirmation. Control Center can review
the signed operation and display the handoff. The qualified executor requires
the text console for writes. The existing external ledger and
`/var/lib/opiarch/backups` requirements remain in effect.

Renewal also accepts the exact previously qualified candidate. A partial or unknown write requires the existing independent recovery path.

### Public candidate autonomy review

Local setup, profiles, account and network settings, graphical and terminal tools,
snapshots, embedded Recovery, EDID, diagnostics and appearance use on-device
software and state. Optional profiles and updates need reachable signed
repositories. [Repository onboarding](package-repository.md) uses a verified public
key and fingerprint, including signed database verification. The FIX2 package
artifact is for owner qualification. The public channel still needs to deliver
an approved generation with these fixes. [AP6256 local import](../firmware/local-package.md)
and public SPI write restrictions are separate hardware conditions.
