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
future OpiArch assembly. Older engineering images contain unmanaged copies of
some frontend files; use the existing controlled overlay update mechanism or
a future image assembled with the packages. This stage leaves the accepted
images and their boot components in place.

[Русский](management.ru.md)
