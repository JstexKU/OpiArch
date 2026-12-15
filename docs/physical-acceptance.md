# OPI-010 — практическая приёмка Orange Pi 3B v2.1 / physical acceptance

**English** | [Русский](physical-acceptance.ru.md)

[Full installation instructions for Linux and Windows](installation.md).

Status: ready for owner-controlled private testing; no physical results yet. Public release remains NO-GO. Use the already accepted compact engineering candidates, not a new build.

## 1. Prepare spare media

- [Touch, 8 GiB raw](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16188958077), ZIP SHA256 `8c3bfa3971fe74b7653ef48917843ffc0114f5bd08907f122b0fb6e78b17884a`; inner compressed image SHA256 `b3195fff7201963b9417f11adce381c6b713a0c1534d301a241b9e12d20f31df`.
- [Base, 5 GiB raw](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16190371012), ZIP SHA256 `9fe77827afab9b578a8660bec029c9db2eca69f3727f38a7a4b87c147af5a022`; inner compressed image SHA256 `07f00e43bf1f1755d738eba435a94d8aa58417414d2fcce6de0e0449530f419f`.
- Artifacts were available on 2026-12-08, scheduled to expire 2026-12-15. Preserve local copies. They are unsigned engineering inputs, not production-signed releases; compare both hashes against the repository/CI evidence. No test-key trust enrollment.
- Recommend Touch first, spare microSD 16 GB or larger, local HDMI/keyboard and Ethernet on an isolated trusted LAN. Use an unconfigured test system; no personal credentials, data, or sensitive accounts. No Internet exposure, no optional package installation or system upgrade in the first pass, owing to unresolved dependency advisories.
- Verify ZIP SHA256 before extraction; run `sha256sum -c SHA256SUMS` from extracted directory, `zstd -t opiarch-touch-aarch64.img.zst`, then decompress to a regular .img file. Substitute base for Touch when needed. Write only to an explicitly identified spare SD using the owner's selected imager; this erases that SD. Verify capacity and device identity before writing. No automated flash command in this plan. Keep current working boot media, and with power disconnected isolate the reference NVMe if owner approves and it is practical. Do not write to SPI/eMMC/NVMe. Existing SPI/eMMC boot priority may prevent SD boot: stop if wrong root or uncertain boot chain, capture local screen/UART evidence, do not erase firmware.

## 2. First boot and setup

1. Confirm SD boot on Orange Pi 3B v2.1, patched kernel 7.3.8-opiarch-pciefix. Local tty1 should launch the administrator wizard. Root SSH is locked by default; do not enable shared-password bootstrap for this initial test.
2. Create temporary test administrator via local console, log in, run `sudo opiarch-firstboot configure`. Choose default phosh for Touch, cli for Base, and no optional groups. Confirm APPLY. Test locale/timezone/keymap and reboot. Test SSH as administrator over isolated LAN and password-protected sudo; root login must remain refused. Never send passwords, host keys, or password hashes as evidence.
3. Check expansion, Btrfs mounts, boot volume, boot target, and required services. Use the following read-only commands after setup, on the **test system only**:

```sh
tr -d '\000' < /proc/device-tree/model; echo
uname -r
findmnt -no SOURCE,FSTYPE,FSROOT /
findmnt -no SOURCE,FSTYPE /boot
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS
df -h / /boot
sudo btrfs filesystem usage /
systemctl --failed --no-pager
systemctl is-active NetworkManager sshd
systemctl get-default
sudo test -f /var/lib/opiarch/sd-expanded && echo "SD expansion marker present"
sudo test -f /var/lib/opiarch/setup-complete && echo "Setup completed"
opiarch-desktop status
opiarch-desktop presets
```

If expansion fails, inspect `sudo journalctl -b -u opiarch-expand.service --no-pager` locally and share only relevant sanitized errors. Do not manually repartition. If root is not the expected test SD, stop. A successful Linux boot does not prove which firmware executed; inspect boot menu or UART separately.

4. Touch: GDM login, select Phosh session, test touch/keyboard, display, networking, audio if available, Control Center and its installed-profile authorization. Test CLI fallback with `sudo opiarch-desktop apply --profile cli --confirm` and reboot, then restore phosh with the same command using phosh. This changes only the test installation. Base: confirm CLI without graphics. Optional Xfce/Plasma/GNOME installation can follow a coherent signed upgrade on test media after resolving security concerns; only advertise profiles actually accepted.
5. On spare SD, test restart/cold boot and stock kernel fallback via actual available boot menu. If fallback lacks NVMe, record limitation rather than assuming it works. Keep SSH/console recovery.

## 3. Second block, only after SD PASS

Use `opiarch-boot status`, `opiarch-boot check --medium spi`, and `sudo opiarch-install plan` locally (read-only; sanitize serials/IDs before sharing). Check bootloader layout, independent recovery and target availability. Current live SPI updater/restorer and physical migration writes remain disabled. Their implementation/approval and actual NVMe/eMMC target tests are a subsequent functional block, not completed by a successful SD test. Never erase a reference drive or use it for recovery experiments. Upgrade/rollback tests use spare media and authenticated artifacts; actual kernel version upgrade remains untested.

## Record only what matters

| Check | Touch | Base |
| --- | --- | --- |
| Correct board, SD root, patched kernel | NOT RUN | NOT RUN |
| Expansion + first-boot admin/SSH/sudo | NOT RUN | NOT RUN |
| Desktop/default, Control Center or CLI | NOT RUN | NOT RUN |
| Cold boot, stock fallback, recovery | NOT RUN | NOT RUN |
| Network, display/touch/audio as applicable | NOT RUN | NOT RUN |

Record PASS/FAIL/SKIP with a short error or observation; no massive report required. Physical results must come from the owner/test device. The reference installation remains untouched. Next step after first SD boot is fixing actual functional blockers, not more speculative audits.

## Release minimum

OPI-009 evidence collection accepted; stop repeated broad scans. Keep the existing audit artifacts and GPL-3.0-only project license. Prioritize demonstrated severe relevant security faults (including unresolved wget/libxml2 fix applicability), matching source/notices and actual redistribution restrictions (firmware/FDK), and a focused independent Codex review before public distribution. These gates do not block isolated private hardware testing. They are not waived by Alpha labeling or a green CI. No public binary release until required source/notice and redistribution obligations are met and security/physical gates are resolved or explicitly assessed with defensible evidence. No changes to candidate bytes in this block.

## Alpha feature freeze — 2026-12-09

Owner-reported physical acceptance on Orange Pi 3B v2.1: FIX-04.1 commit `18852b52648c851b23277070ce4f4837646eab3d`, local update artifact 16235363659, CI 48202024180. All nine TUI checks PASS: SSH without manual TERM, compact language/main menus, one-based numbering, alignment/contrast, physical Cyrillic, readable font, saved language, large diagnostic viewers. Owner screenshots corroborate menus, local report, disk listing, package presence and zero failed systemd units. No private photos, network identifiers or logs are committed. Earlier Touch tests confirmed Phosh, locale/timezone, settings apps/icon, optional packages, single Ethernet IPv4/default route, mirror ranking and all four firmware hashes; Wi-Fi and Bluetooth controllers appeared after reboot. New-image Wi-Fi association and Bluetooth pairing not established by this evidence. Diagnostic labels/EXIT remain partly English and SSH palette is terminal-dependent; nonblocking. Journal messages and stale pre-NTP RTC timestamps are not evidence of failed services; no claim that all kernel messages are resolved.

Freeze feature scope at FIX-04.1; only confirmed release blockers, safety and documentation changes permitted. Final candidate images are overlays of FIX-04 CI 48198812938 (Base 16235590613, Touch 16236051575), no target package transactions or kernel/bootloader rebuild. Clean first boot of final images, Base physical acceptance, physical NVMe transfer/recovery, focused independent Codex review and existing public release gates remain open. No public release authorized by this checkpoint.

[NVMe migration preparation](nvme-acceptance.md).

### OPI-011C follow-up

See [recorded hardware evidence and the focused retest](hardware-integration.md). The new implementation has a separate hardware acceptance step.

## OPI-016 delta only

On a spare SD, use the private Touch build and check that all four AP6256 files
are reported verified before setup. Check RTC synchronization after an offline
cold start followed by NTP availability. Preview a display change and wait for
rollback. Stage and restart a recovery, confirm the recovered root, select the
original root and verify the completed operation is archived. Check the GDM
keyboard and Phosh unlock row at the actual logical resolution. Earlier OPI-015
boot, Ethernet, audio, OpenGL, V4L2 and manual recovery remain recorded evidence.

## OPI-030 candidate

See [Management](management.md#embedded-recovery-and-wireless-firmware) for on-device Recovery, private firmware import and NVMe preflight. Physical migration and public release acceptance remain pending.

1. Verify the candidate checksum. On a spare microSD, boot Touch and check first boot, SSH, the desktop and wallpaper gallery.
2. Start cold with networking disconnected and inspect the RTC. Reconnect and verify NTP synchronization.
3. Create a test snapshot. Prepare Recovery on the device, verify the original boot default, select Recovery, confirm the alternate root, then return to the original root and finish.
4. Run NVMe preflight against its stable by-id name. Check the independent Recovery path and restore a backup of the existing NVMe to a disposable destination before authorizing any physical changes.
5. On the supported board, privately test the signed AP6256 package, restart, and verify Wi-Fi association and Bluetooth separately.
6. After separate owner authorization and independent review, test the approved NVMe boot path, a cold restart and a return to the microSD. End with `systemctl --failed` and preserve the logs.

## Live migration candidate

Use the [live migration guide](management.md#live-microsd-to-nvme-candidate) to review the source capture, target and boot options. Physical write approval and on-board boot qualification are pending.

## OPI-031

Review the [candidate update procedure](touch-update.md#updating-the-opi-031-candidate) to update an existing microSD installation. SPI authorization and physical storage qualification remain separate.
