# Roadmap — v0.1.0-alpha.1

| ID | Scope | Status |
| --- | --- | --- |
| OPI-000 | Working reference prototype | Done (one physical board) |
| OPI-001 | Inventory and reference materials backup | Done (selective backup, not full disk image) |
| OPI-002 | Repository foundation | Done (CI 48047803751) |
| OPI-003 | Kernel package, verified sources, patch provenance, initramfs | In progress: OPI-003a/b complete (static checks); OPI-003c native ARM64 workflow added, signature and package build results pending; OPI-003d installation and boot tests pending; OPI-003e upstream tracking and patch classification planned (design only) |
| OPI-004 | Bootloader, recovery, versioned kernel boot and SD/NVMe boot | Planned (design only) |
| OPI-005 | Base package manifest and rootfs | Planned |
| OPI-006 | Touch profile and optional display presets | Planned |
| OPI-007 | Installer and images with generated identifiers | Planned |
| OPI-008 | Build CI, signed package repository, checksums and release provenance | Planned (design only) |
| OPI-009 | Security, privacy and license audit | Planned |
| OPI-010 | Clean installation, upgrade, rollback, recovery and physical tests | Planned |
| OPI-011 | Public alpha release | Planned |

Release gates: source provenance, package ownership, working upgrade and rollback, clean install on spare media, verified artifacts and license compliance. Reference hardware is not a substitute for clean-install testing.

Kernel update and recovery design: [EN](docs/kernel-lifecycle.md) / [RU](docs/kernel-lifecycle.ru.md). No scheduled updater, package repository or automatic rollback is implemented yet.
