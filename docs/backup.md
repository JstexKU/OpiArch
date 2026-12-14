# External OpiArch backups

**English** · [Русский](backup.ru.md)

Btrfs snapshots retain a local system checkpoint. Recovery boots a verified pair of root and boot files. An encrypted Restic repository on another device or server lets you recover after the original storage is lost.

## First backup

Install Restic 0.20.0 or later from the signed Arch Linux ARM repository with a complete transaction, `sudo pacman -Syu restic`. For a new repository, create the private credential and restore directories and enter the password in an editor.

```bash
sudo install -d -m 755 /etc/opiarch
sudo install -d -m 700 /etc/opiarch/backup-credentials /var/lib/opiarch/backup-restore
sudo install -m 600 /dev/null /etc/opiarch/backup-credentials/password
sudoedit /etc/opiarch/backup-credentials/password
```

Keep a recoverable copy of the password separate from the backup. For an existing repository, retain its existing password. System and Home backups can contain Wi-Fi secrets, SSH host keys and other private data. Standard OpenPGP private key stores, backup credentials and caches are excluded. Keep nonstandard signing-key locations outside the selected sources.

Mount the external device at a fixed location. Confirm its UUID with `findmnt -no UUID,FSTYPE,SOURCE --mountpoint /mnt/backup` and create a dedicated root-owned directory on it. Enter the destination in Control Center or create root-owned `/etc/opiarch/backup.json` with mode `0600`.

```json
{
  "profile": "complete",
  "destination": "/mnt/backup/restic",
  "mount": "/mnt/backup",
  "mount_identity": "filesystem-UUID",
  "password_file": "/etc/opiarch/backup-credentials/password",
  "restore_directory": "/var/lib/opiarch/backup-restore",
  "retention": {"daily": 7, "weekly": 4, "monthly": 6},
  "before_changes": []
}
```

Review the destination and physical-device warning. When the expected mount is missing, OpiArch stops before opening or initializing the repository.

```bash
sudo opiarchctl backup plan
sudo opiarchctl backup init --confirm <plan_token>
sudo opiarchctl backup plan
sudo opiarchctl backup create --confirm <plan_token>
sudo opiarchctl backup list
sudo opiarchctl backup verify
```

System includes a read-only root, Pacman files, settings, hardware configuration, managed AP6256 and separately captured boot files. Home captures `@home`. Complete captures both and records the boot file hashes. Root and Home are captured in sequence. Boot capture checks the before/after hashes and holds the Pacman lock during the system checkpoint. Stop live database services or export a consistent dump before a backup. Custom copies the directories in `paths` with the supplied `exclude` patterns as a live file backup. Old Recovery roots and pending Recovery plans stay on the original device.

## Home server, schedule and retention

Use an existing restricted SFTP account and a dedicated directory. Set `destination` to an URL such as `sftp://backup@msi.example.net//srv/backup/opiarch` and omit the mount entries. Install an existing authorized SSH key as `/etc/opiarch/backup-credentials/ssh-key` with mode `0600`. Independently verify the host key before placing its public entry in `/etc/opiarch/backup-credentials/known_hosts`. A mounted network repository also works with explicit mount identity matching the `findmnt` source. Verify the repository after checking filesystem access and compatibility.

For a weekly backup at 03:00, review and confirm the same schedule:

```bash
sudo opiarchctl backup schedule --value weekly --seconds 10800
sudo opiarchctl backup schedule --value weekly --seconds 10800 --confirm <plan_token>
sudo opiarchctl backup history
```

Daily, weekly and monthly timers are opt-in. The timer catches missed runs and systemd retries failures with a delay and a rate limit. Review failures in history or the systemd journal. Set `before_changes` to any of `update`, `desktop`, `storage` or `boot` to require a successful external backup before the corresponding action runs.

Review retention via `retention-plan`, then confirm `forget`. Use `protect` to preserve an important backup. Use the separately confirmed `prune` operation to reclaim repository space. Automatic deletion is disabled by default.

## Restore a file or prepare a replacement image

In Control Center use External backup. In a terminal, find the exact archived path with `backup browse --snapshot <ID>`. Use the separate output directory to compare recovered and live files before making any replacement.

```bash
sudo opiarchctl backup restore-plan --snapshot <ID> --path /exact/archived/path
sudo opiarchctl backup restore --snapshot <ID> --path /exact/archived/path --confirm <plan_token>
```

On an Arch Linux x86_64 recovery host, unpack the verified compact kit. Install `restic`, `gptfdisk`, `btrfs-progs`, `dosfstools`, `rsync`, `mkinitcpio`, `util-linux`, `systemd` and Python from the host repositories. Recreate the destination and credentials on that host. Choose a Complete backup with the standard `@` root. Use a root-owned output directory with room for staging and the image.

```bash
sudo python3 -I installer/backup-recovery.py list
sudo python3 -I installer/backup-recovery.py verify
sudo python3 -I installer/backup-recovery.py image <ID> /srv/recovery/opiarch-new.img \
  --medium sd --size 16 --confirm-new-image
```

The host tools extract data, create fresh GPT and filesystem IDs, populate the Btrfs subvolumes and regenerate fstab and Extlinux. The installer checks the archived boot assets and matching modules. Replacement is intended for the same board. Before using a clone on a different board, separately regenerate its machine ID and SSH host keys and review network secrets. Custom fstab, boot menus and active recovered roots require manual handling. Physical boot of a replacement microSD still requires acceptance.
