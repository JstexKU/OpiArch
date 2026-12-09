# FIX-04 — Unified Configuration Center

Run sudo opiarch-config after first boot. English/Russian menus are available on a local console and SSH. Existing status/profiles/required/plan/menu preview commands remain unchanged. The frontend integrates existing tools; no raw disk migration or SPI writes are enabled. Migration and boot are read-only plans/status, ZRAM and SSH are status only. Pacman full upgrades retain signature policy and boot mount checks. Any write action requires confirmation. Wi-Fi passwords stay with nmcli. Console font refresh is local VT only; uses available installed fonts, no font package transaction. ASCII borders and portable yellow/black palette avoid problematic ACS on Linux VT. Physical font size/rendering still needs acceptance.

For a CI local-update ZIP, verify its published ZIP SHA256, extract, run sha256sum -c SHA256SUMS, inspect scripts/install-fix04.py, then sudo python3 scripts/install-fix04.py --confirm. Only five frontend files are replaced; backup path printed. Roll back with sudo python3 scripts/install-fix04.py --rollback /var/lib/opiarch/fix04-backups/update-... --confirm. Do not reset first-boot state to test the wizard on a configured installation. Test new first boot on spare SD. No kernel rebuild or package transaction during installation.

## FIX-04.1

Content-sized menus, one-based selections, contrast, installed terminfo fallback, saved configurator language in root-owned `/var/lib/opiarch/config-language` (change via System → Interface language). Diagnostic viewers remain large. Larger Cyrillic-capable fonts are used only when installed; otherwise keep working 16px font. Physical verification pending. PR CI produces the small update only; full images are manual after acceptance.
