# OPI-010 — NVMe migration preparation

**No writes authorized.** The current NVMe contains a working reference installation. The existing migration command remains read-only. Do not format, flash SPI, or remove the reference data. Use a spare target or obtain explicit approval after a verified independent backup. Do not use the running SD as a backup destination.

## Read-only preflight (local board, after clean SD acceptance)
```sh
findmnt -no SOURCE,FSTYPE,FSROOT /
findmnt -no SOURCE,FSTYPE /boot
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,RO,MODEL
sudo opiarch-install plan
sudo opiarch-boot status
systemctl --failed --no-pager
```
Keep serials, UUIDs, host keys and other private details local. Confirm source is SD, target is unmounted and distinct, and the plan reports the actual target. A plan is not authorization to write.

## Implementation and physical gates
1. Inspect existing offline migration fixture and guarded storage implementation. Retain its loop-device tests, separate target identifiers and dual initramfs regeneration; no kernel rebuild. Require independent Codex review before enabling real target writes.
2. Prove an independent SD recovery boot with current SPI unchanged. Identify exact NVMe boot path; stop if boot order is uncertain. Backup the existing NVMe to an independent medium, verify restoration or use a spare target. Require explicit owner approval of the exact target and destructive plan.
3. Quiesce source/offline copy preserving Btrfs subvolumes, ACLs, xattrs, ownership, links, accounts, package state, firmware, network configuration. Exclude runtime mounts and target. Generate unique partition/filesystem IDs; update target fstab/extlinux and regenerate both initramfs against target. Verify copied files and boot config. Preserve SD unchanged by transfer.
4. Shut down; test NVMe boot using verified boot procedure without flashing SPI. Check actual root and boot devices, kernel, SSH/sudo, network, Phosh or CLI, filesystem health and zero failed services. Test cold restart, then independent SD recovery. Do not run both copies with identical identity concurrently.
5. Record PASS/FAIL and keep SD as recovery. If NVMe fails, stop and boot SD using verified path; no automatic SPI or disk repair. eMMC remains unverified unless separately tested.

## OPI-030 candidate

See [Management](management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

## Live migration candidate

Use the [live migration guide](management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

## OPI-031

Review the [candidate update procedure](touch-update.md#updating-the-opi-031-candidate) to update an existing microSD installation. SPI authorization and physical storage qualification remain separate.
