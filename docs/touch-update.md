# OpiArch Touch in-place update

This update applies to the existing Touch microSD with Management 0.1.0-8,
Control Center 0.1.0-6 and Branding 0.1.0-7. Boot the original `@` root.
The archive contains the two public packages, the verified migration tooling
and checksums. The owner's AP6256 package is supplied separately and reused.

On gigarch, extract the CI artifact, run `sha256sum -c SHA256SUMS`, and match
`source_commit` in `build.json` to the verified CI head. Run
`gpg --list-secret-keys --fingerprint` and use the full fingerprint of the
already trusted OpiArch signing key. If necessary, create an owner key with
`gpg --quick-generate-key 'OpiArch owner <owner@example.org>' ed25519 sign 0`,
using the owner's identity and a passphrase. Reuse that key for future updates
and stable/testing. Only the public part is exported.

To prepare AP6256 once on an Arch workstation:

```bash
bash firmware/build-ap6256-package.sh "$HOME/private/firmware-backup" "$HOME/private/opiarch-ap6256"
AP="$HOME/private/opiarch-ap6256/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst"
bash scripts/sign-touch-update.sh . "$FPR" "$AP"
```

Transfer the bundle directory and the private AP6256 package and its detached
signature over SSH to the test SD. Keep the AP6256 artifacts in a private
directory. Verify that `findmnt -no SOURCE,FSTYPE,FSROOT /` identifies the
microSD and `/@`. Verify the bundle hashes on the SD. For a new signing key,
compare `gpg --show-keys --fingerprint owner-public.asc` with the full
fingerprint shown independently on gigarch before running
`sudo pacman-key --add owner-public.asc` and
`sudo pacman-key --lsign-key "$FPR"`.

Verify each detached package signature with
`sudo pacman-key --verify PACKAGE.pkg.tar.zst.sig`. Install Management and
Control Center together with
`sudo /usr/bin/python -I scripts/migrate-management.py install PACKAGE1 PACKAGE2`.
Run `sudo /usr/bin/python -I scripts/migrate-management.py firmware-private AP6256_PACKAGE`
to back up and adopt exact unowned firmware files. Packages require trusted
signatures. The existing recovery root and its journal are retained.
Use `opiarchctl snapshots refresh-recovery --polkit` to display an existing
legacy staged operation. The [Russian procedure](touch-update.ru.md) includes
the complete transfer commands and filenames.

If migration reports an interrupted `alpha-…` backup, review the printed
backup under `/var/lib/opiarch/management-migrations/` and use
`sudo /usr/bin/python -I scripts/migrate-management.py restore alpha-…`.
Files owned by installed packages are protected. For a completed update, use
the existing offline recovery or the previously saved, trusted signed packages.

A startup EDID uses its own Extlinux entry and initramfs. To undo it, choose
the original entry in Extlinux or use **Remove startup EDID** in Control Center.
If the display and boot menu are inaccessible, mount the SD boot partition
on a PC and restore the original `DEFAULT` in `extlinux/extlinux.conf` using
`extlinux/extlinux.before-edid` as a reference. Keep entries added after the backup.

At logical 960×540 and 1024×600, verify the GDM keyboard bottom row and the Phosh
unlock confirmation button. The compact layout uses the installed shell
resources and falls back on an incompatible shell version. Verify a boot with
the owner's checked EDID and a return to the original entry. Clear the override
before updating kernel or mkinitcpio packages, then recreate it if needed.

For Keenetic, use a test WPA2-AES-only SSID and one fresh profile and association
attempt on each of the spare SD and known-good NVMe. Capture
`opiarch-radio-evidence` before and after each attempt and compare the live FDT,
SDIO runtime PM and connection profile. Test WPA2/WPA3 mixed mode separately
after the controlled comparison.

## Updating the OPI-031 candidate

The `opi-031-owner-update-*` artifact updates the existing microSD installation.
Verify its digest and `SHA256SUMS`, then use
`bash scripts/sign-touch-update.sh . "$FPR"` with the existing trusted owner
key. On the board, verify `SHA256SUMS` again, then run the updater with its recovery-point option
`sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before ./opiarch-management-0.1.0-23-any.pkg.tar.zst ./opiarch-control-center-0.1.0-19-any.pkg.tar.zst ./opiarch-branding-0.1.0-11-any.pkg.tar.zst`.
Restart Control Center. Branding upgrades to 0.1.0-11. Installed private AP6256 stays in place.

The same signed three-package bundle also upgrades the installed e464c3d candidate directly.

## Updating the OPI-031 candidate with OPI-032

The OPI-032 Actions artifact contains Management 0.1.0-24 and Control Center 0.1.0-20. The candidate must already have Branding 0.1.0-11. Verify the bundle and sign both packages using the enrolled owner key before copying it to the board.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . OWNER_FINGERPRINT
```

On the board, from the extracted update directory, install both signed packages in one transaction with a protective snapshot.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-24-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-20-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
```

Reopen Control Center. Verify that migration planning shows eligible storage after administrator authentication, selection changes the WebP preview and SPI review identifies the actual unmet prerequisite. System information displays the original image commit and the installed Management build commit separately.

## Updating OPI-032 to OPI-032-FIX2

The OPI-032-FIX2 Actions artifact contains Management 0.1.0-25 and Control Center 0.1.0-21. The candidate must already have Branding 0.1.0-11. Verify the bundle and sign both packages using the enrolled owner key before copying it to the board.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . OWNER_FINGERPRINT
```

On the board, from the extracted update directory, install both signed packages in one transaction with a protective snapshot.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-25-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-21-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
```
