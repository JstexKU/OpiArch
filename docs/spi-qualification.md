## OPI-010-SPI qualification

Owner reported two matching full 16 MiB SPI reads and an independently transferred matching backup. Installed prefix differs from pinned candidate; ordinary boot version matches the modern SPI FIT and independent RAM access passed; physical restore remains untested. Original candidate 16177464299 is reused without rebuilding U-Boot. New spi-layout, spi-audit and restore-plan commands verify exact pinned image/map/config, compare current SPI twice and compute erase-rounded intended bytes and full readback hash; update/restore remain blocked. Tests exercise full restore with an injected NOR backend only. Configurator exposes read-only audit and explicit local verified backup. The guarded MTD backend is implemented but live writes remain disabled until independent review, layout/authentication and explicit physical authorization. Frozen Alpha images remain tied to 8f8885a; SPI tooling is a separate qualification overlay, not physically accepted. Keep backups private.

### Board checks after passing CI

Run `sudo opiarch-boot spi-layout`, `sudo opiarch-boot spi-audit --device mtd0`. For a managed backup choose a new directory: `sudo opiarch-boot backup --device mtd0 --output /var/lib/opiarch/spi-backup-qualification`. Copy it to independent storage, verify digest, then run `sudo opiarch-boot restore-plan --device mtd0 --backup /var/lib/opiarch/spi-backup-qualification`. Do not write flash. Prove UART/MaskROM or another independent recovery route and NVMe boot without SD with current SPI first. No automatic writes from Pacman or TUI.

Update: physical independent RAM access passed 11/11; guarded backend introduced at 8e3d2ad; writes remain disabled. See [layout review](spi-layout-review.md).

Owner-reported original FIT/GPT map and fixed minimal update policy: [layout review](spi-layout-review.md). Old environment unresolved; no write authorization.
