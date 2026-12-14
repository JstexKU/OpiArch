# OPI-010-SPI read-only qualification session

[Русский](spi-physical-qualification.ru.md)

The collector gathers diagnostics on Orange Pi 3B v2.1 during an existing RAM Recovery session. It produces a sanitized A–G report on stdout. It reads NOR through `/dev/mtd0ro`, queries the system and inspects existing paths. It creates no report file, backup, journal, directory, approval or key. A report cannot qualify SPI writes or key enrollment.

## Engineering results A–G (historical checkpoint)

The December 11, 2026 observations are scoped to one reference Orange Pi 3B v2.1. The board used engineering Touch `653d148` and RAM Recovery `1c44953`. A, B, C and F were repeated after installing the verified backend from `f6cd94cd4a99cbfc538364eae190cee48370fcf5`. The checks took place across separate sessions.

| Stage | Result | Verified scope |
| --- | --- | --- |
| A · Recovery and installed backend | PASS | RAM Recovery and the expected microSD boot were confirmed. The installed backend reported all SPI write gates closed on two checks. |
| B · Isolation | PASS | 13/13 checks covered 14 mount namespaces and 15 rooted views. The result is a point-in-time observation. |
| C · NOR | PASS | Two complete 16 MiB reads via `/dev/mtd0ro` matched each other and the saved Linux MTD original. |
| D · Board identity | PASS | The Rockchip OTP driver bound on Touch `653d148`. Two Linux reads of the ID cell matched the independent MaskROM RAM Recovery reference for the same board. |
| E · Durability and rollback | PASS | A synthetic receipt on a separate ext4 USB volume survived orderly shutdown, cold boot and rollback of a test Btrfs subvolume on the board. The backend rejected replay and refused operation without the USB volume. Abrupt shutdown and write-fault tests passed in QEMU. |
| F · Local console | PASS | The check ran in the foreground on the active local HDMI Linux VT. The result applies to that session. |
| G · Independent custody | PASS | Two complete private copies on different physical ext4 devices matched byte for byte. The original matched the earlier qualified Linux MTD capture and its metadata. |

### Offline SPI layout and Armbian environment

The saved Linux MTD dump and pinned OpiArch candidate were compared offline. The exact pair differs in 310 erase sectors of 4 KiB within the engineering upper bound `[0, 0x1b2000)`. The memory-backed update preserved the 2560-byte final-sector tail, both vendor FIT slots and both residual GPT structures. The memory-backed restore reproduced all 16 MiB of the original byte for byte.

The original SPI prefix matches Armbian package `26.11.0-trunk.81`. Disassembly confirmed one registered environment driver, `nowhere`, with no save or erase callbacks. This establishes volatile environment behavior for the matching modern build. The historical factory U-Boot environment remains unclassified in the preserved slots. See the [Armbian and OpiArch binary comparison](spi-binary-comparison.md) for the matched package and configuration evidence.

**Historical A–G checkpoint:** physical update/restore had not yet been accepted. See completed FW-01–FW-06 below; public production writes remain NO-GO.

[Repository checks](https://github.com/JstexKU/OpiArch/actions/runs/48781244637) · [SPI qualification CI](https://github.com/JstexKU/OpiArch/actions/runs/48781244645)

## P6 — physical acceptance of the changed mechanisms (2026-12-11)

**PASS 7/7 in the scope below on one reference Orange Pi 3B v2.1.** Owner-provided console observations, not a fresh independent lab test. Exact tools revision `785eb3c454404f1895c0f8c68277cb565ded30f9` (Draft PR #11). [Repository checks 48804706917](https://github.com/JstexKU/OpiArch/actions/runs/48804706917), [SPI qualification 48804706868](https://github.com/JstexKU/OpiArch/actions/runs/48804706868), and [setup wizard 48804706828](https://github.com/JstexKU/OpiArch/actions/runs/48804706828) passed. Local tools [artifact 16532581996](https://github.com/JstexKU/OpiArch/actions/runs/48804706868/artifacts/16532581996), ZIP SHA256 `5cf1ff633bcadb4eb9d79eb36220163b18937c241ffaf24eadcda18ee21a33e7`. The owner reported successful archive and 20-entry manifest checks, the exact commit marker, and re-verification of the staged backend, evidence helper and qualifier in root-private tmpfs. The installed evidence helper matched the staged bytes. No new kernel, U-Boot binary or SD image was built or installed.

| Observation | Result | Scope |
| --- | --- | --- |
| P6.1 | PASS | Both write policies closed; enrollment lists empty and relevant pins unset. |
| P6.2 | PASS | Previously absent private backup parent created on the qualified SD; runtime storage accepted it and rejected an outside path. No physical NOR snapshot or durability experiment was performed by P6. |
| P6.3 | PASS | Two monotonic samples on the same boot advanced; an anchor without reviewed trust was refused. No signed external time grant was exercised. |
| P6.4 | PASS | Both authorization modes rejected missing trust. No real key, approval or consumed receipt. |
| P6.5.remote | PASS | Active-local-VT guard refused SSH. |
| P6.5.local | PASS | Guard accepted active foreground HDMI VT and expected RAM Recovery. |
| P6.5.runtime | PASS | Staged Python backend invoked the new qualifier; all 12 B subchecks and aggregate B returned PASS (14 namespaces, 15 rooted views). |

The first runtime B attempt returned NOT PROVEN for namespaces/access/mounts/Btrfs/fd/repeat and aggregate B; six other subchecks passed, no STOP was reported, and the backend refused to proceed. After a repeat from the local VT, with instructions to close other SSH sessions, the owner reported full PASS. The cause of the initial incomplete observation was not independently isolated; do not describe it as a proven NVMe consumer or a proven specific process race. Both observations are useful. No relaxation of B was made.

P6 used a temporary, root-controlled backend with its qualifier path directed to the verified temporary script; it did not replace the installed package or test an authorized writable transaction. PASS establishes the tested read-only integration and refusals, not a live signature/time/ledger authorization, durable real transaction journal, exclusive device ownership, physical write, physical restore, or power-loss recovery. Prior A–G observations remain historical evidence in their recorded scope; do not repeat them merely to record P6. Per-transaction runtime guards remain mandatory. Next: separate private configuration review and owner decision under the [first-write procedure](spi-write.md#private-first-write-admission-checklist). All write gates remain closed.

## Prepare on the workstation

1. Verify the pinned Recovery ZIP digest, file inventory, loader checksum and CI artifact using the [RAM Recovery instructions](ram-recovery.md). Record the verified artifact ID, CI run and observed MaskROM/DownloadBoot sequence privately.
2. On the workstation, verify that the private original SPI image is exactly **16,777,216 bytes**, has restricted access, and matches its trusted SHA256. Compare the full second copy, check its permissions and confirm it is on a **physically separate medium**. Two files or partitions on the same drive do not establish independent custody.
3. Keep the original SHA256 available for hidden keyboard entry. Optionally have the private SHA256 of the **raw DT serial-number property**, including the terminating NUL if present, collected earlier. This is a comparison reference only and differs from a normalized serial or a hardware attestation.
4. Obtain `opiarch-spi-readonly-qualification.sh` from the exact reviewed commit or the verified `opiarch-spi-local-tools` CI artifact. Check the artifact's `SHA256SUMS` on the workstation. Make the script available on the board through an existing read-only source or RAM-backed location. No package installation or internet access is required on the board.


## Repeat session with a verified temporary backend

The installed `uboot-opiarch 2026.01-1` may report `writes_enabled=false` without `physical_write_qualified`. In that case A.installed remains **NOT PROVEN**. The temporary backend has its own A.temporary result. The collector accepts only a manifest pinned to the **public** SHA256 printed by the exact SPI qualification CI, a verified commit marker and backend bytes whose digest is in that manifest. It runs only `status`, from the verified bytes in memory, using system Python 3 and its standard library. The installed package stays in place. A backend that reports an open gate triggers **STOP**.

Keep the Recovery USB connection and board power stable. If the monitor shares the board's Recovery USB port for power, connect HDMI for video and power the display from a separate suitable supply. Do not trade the active Recovery cable for display power mid-session.

### gigarch · Fish

Extract the verified local-tools artifact on gigarch at the `tools` path below. Verify its public SHA256SUMS digest against the CI log, then run `sha256sum -c SHA256SUMS` from the artifact directory. Substitute its run ID. Run the following in a Fish shell. The staging directory belongs to the SSH user on tmpfs. The pipeline transfers the digest without displaying it or passing it as a process argument. Retain the printed staging path for the board step.

```fish
cd ~/ssd/opi3b-arch/
set tools $PWD/readonly-tools-VERIFIED_RUN
set original $PWD/spi-original.bin
set public_manifest REPLACE_WITH_PUBLIC_CI_SHA256SUMS_DIGEST
set commit REPLACE_WITH_EXACT_PUBLIC_TOOLS_COMMIT
printf '%s  %s\n' "$public_manifest" "$tools/SHA256SUMS" | sha256sum --strict --check --status -
# Continue only if the previous command succeeded.
begin; cd "$tools"; and sha256sum --strict --check --status SHA256SUMS; end
# Continue only if the previous command succeeded.
bash "$tools/scripts/stage-spi-qualification.sh" "$tools" "$public_manifest" "$commit" "$original" andrew@opiarch
python3 -I -S -B "$tools/bootloader/opiarch-spi-evidence.py" host-backup \
    "$original" "$HOME/nvme/opiarch-spi-emergency-backup/spi-original.bin"
```

### Orange Pi · Bash on a local HDMI VT

Repeat collection in the existing RAM Recovery session without rebooting. End the transfer SSH session. From the physical console, find a free VT and check active login sessions. The final line below is an example **only if VT8 is free**. Substitute the verified number. Do not use the already active TTY, a graphical session's VT or the force option. A root shell reached via `sudo -i` on a pseudo-terminal does not pass F. The example uses `openvt` to open a real Linux VT without changing GDM, Phosh or sudo policy.

```bash
sudo fgconsole --next-available
loginctl list-sessions
sudo openvt -c 8 -s -w -- /bin/bash --noprofile --norc -i
```

In that root VT, substitute the staging path and the two public CI values. All files created on the board stay in a new root-owned tmpfs directory. Earlier reports are preserved. The collector keeps its original interactive hidden input when `--reference-file` is omitted. Add `--snapshot-parent` and `--snapshot` only for paths that actually exist. Capture the sanitized report with the following block. The pipeline keeps the collector in the foreground VT and preserves its exit status independently of `tee`. A failed `tee` returns 125.

```bash
stage=/run/user/1000/opiarch-spi.REPLACE
public_manifest=REPLACE_WITH_PUBLIC_CI_SHA256SUMS_DIGEST
commit=REPLACE_WITH_EXACT_PUBLIC_TOOLS_COMMIT
[ "$(findmnt -rn -T /run -o FSTYPE,TARGET)" = 'tmpfs /run' ] || exit 1
umask 077
root=$(mktemp -d /run/opiarch-spi-isolation.XXXXXX) || exit 1
mkdir -m 700 -- "$root/bootloader" || exit 1
for file in SHA256SUMS git-commit.txt original.sha256 opiarch-boot.py opiarch-spi-evidence.py opiarch-spi-readonly-qualification.sh; do
    case $file in
        opiarch-*) target="$root/bootloader/$file" ;;
        *) target="$root/$file" ;;
    esac
    runuser -u andrew -- cat -- "$stage/$file" > "$target" || exit 1
done
printf '%s  %s\n' "$public_manifest" "$root/SHA256SUMS" | sha256sum --strict --check --status - || exit 1
(
    cd "$root" || exit 1
    set -o pipefail
    awk '$2 == "bootloader/opiarch-spi-readonly-qualification.sh" { print; n++ } END { if (n != 1) exit 1 }' SHA256SUMS |
        sha256sum --strict --check --status -
) || exit 1
set -o pipefail
if /bin/bash -p "$root/bootloader/opiarch-spi-readonly-qualification.sh" \
      --bundle "$root" --manifest-sha256 "$public_manifest" --commit "$commit" \
      --reference-file "$root/original.sha256" \
      --backup /var/lib/opiarch/backups/spi-qualification-20261209T043919Z | tee -- "$root/report.txt"; then
    rc=("${PIPESTATUS[@]}")
else
    rc=("${PIPESTATUS[@]}")
fi
printf 'collector=%s tee=%s\n' "${rc[0]}" "${rc[1]}"
printf 'report=%s/report.txt\n' "$root"
(( rc[1] == 0 )) || exit 125
(exit "${rc[0]}")
```

After collection, retrieve the sanitized report from gigarch using SSH. Substitute the directory printed on the `report=` line. This reads the already captured report. It does not run the collector over SSH.

```fish
ssh -t andrew@opiarch 'sudo cat -- /run/opiarch-spi-isolation.REPLACE/report.txt'
```

Share A.installed/A.temporary, B subchecks, D.otp, E.readiness/E.backup/E.durability, the final A–G table and a separate G.host result. B reports observed conditions only. Empty `fuser` output does not establish exclusive access.

## Interpret the report

| Stage | What the report assesses |
| --- | --- |
| A · Recovery | Exact runtime marker, board model and compatibility, SD root/boot and closed backend gates. The runtime marker is not cryptographic attestation. |
| B · Isolation | Block inventory, swap, visible mount namespaces, bind and device-mapper backing, Btrfs members, holders and NVMe/MTD consumers. Missing or inaccessible observations are **NOT PROVEN**. This is point-in-time evidence for the visible system, not an exclusive writer lock. |
| C · NOR | Exact whole-chip identity and geometry, verified read-only character device and two complete 16 MiB reads. Comparison to the original requires a valid privately entered SHA256. |
| D · Board | Private DT reference comparison, when supplied. A match still leaves hardware source and instance binding **NOT PROVEN**. |
| E · Storage | Independently reports the intended snapshot parent, an existing snapshot, existing backend journal phase records and approval-receipt directory. It checks path ownership/permissions, symlinks and actual single-device microSD backing. A missing snapshot or journal leaves durability **NOT PROVEN**. Placement readiness is independent. |
| F · Console | Foreground local Linux VT. SSH, serial and pseudo-terminal sessions are not suitable. |
| G · Backup | Workstation evidence required. A matching NOR digest does not independently prove a second off-board copy. |

**PASS** means the named observation succeeded, **NOT PROVEN** means evidence is incomplete, and **STOP** means a contradictory or disqualifying condition was observed. The final table preserves all three. Exit codes are 0, 1 and 2 respectively. In this workflow the overall result normally remains **NOT PROVEN** because D and G require external evidence. Missing tools or denied access are not treated as successful observations.

## Send the report and finish the session

- Share only the sanitized A/B subchecks, A–G table, overall result and open blockers printed by the collector. Keep the hashes, raw dump, approval data, board identifier and full terminal logs private.
- On the workstation, record the results of the archive/loader and independent backup checks. Keep the [original-layout comparison](spi-binary-comparison.md) scoped to the exact matched Armbian build.
- After a separately planned cold RAM Recovery boot, repeat the collector and compare the sanitized observations and private references. Confirm independent hardware identity and the exact recovery launch record. Journal and receipt durability after interruption require a separate qualification.
- Keep the physical write gate closed. The collector issues only diagnostic commands and does not change board state, enroll keys or authorize an update or restore.

## Observed evidence from the first session

The owner verified the pinned Recovery ZIP and loader, observed DownloadBoot and the exact runtime marker, SD root/boot and tmpfs at `/run`. NOR reported 16 MiB and 4096-byte erase sectors. Two full collector reads matched. The physical NOR digest matched the private original off-board. The original and qualification Linux MTD files compare byte for byte. NVMe was visible and unmounted in the observed view, swap was zram only, and the root Btrfs had one SD member. The original collector left B **NOT PROVEN** across 14 mount namespaces. Its aggregate message does not establish the failing subcheck. Independent custody across two physical media and D/E/G remain open.

Recomparison of the private files confirms that the two early MaskROM readbacks are identical and differ from the Linux original at 156,902 byte positions. The first and last differences are `0x8000` and `0x37bc2`, within the prior `0x8000–0x37fff` discrepancy window documented in [RAM Recovery](ram-recovery.md). This is consistent with the earlier loader read issue. Repeatability alone does not establish equivalence to Linux MTD. Use the verified Linux original for C. No physical SPI write was performed.

## Observed evidence from the second session

On Orange Pi 3B v2.1, A.installed remained **NOT PROVEN** because of the old backend's missing field. A.temporary, A, C and F passed: the temporary backend confirmed both gates were closed, two complete NOR reads matched the Linux MTD original and the session used local root VT8. The private reference from tmpfs worked. B.inventory, B.namespaces, B.swap, B.holders and B.repeat passed. The overall result remained **NOT PROVEN**, `collector=1`, `tee=0`. D, E and G remain open.

B.access returned 127 because the old collector tried to run `cat` through `nsenter` and that executable was absent under the `kdevtmpfs` process root. The observer could directly read its one-record `/proc/PID/mountinfo`. The updated collector reads procfs from the observer with a timeout, checks PID, start time, namespace and root mount before and after the reads, then evaluates every entry. Linux filters mountinfo to the target process root. A different or unverified root for another visible process in the same namespace remains **NOT PROVEN**. One record can pass only after completeness, root and backing checks.

On the board `fuser -- DEVICE` returned exit 1 with usage text. `fuser DEVICE` on seven verified nodes returned exit 1 with empty output. The collector omits the separator and verifies the absolute device path, character/block type and sysfs major/minor. Empty output is limited observational evidence. Errors, timeouts and unexpected output remain **NOT PROVEN**. A successful B cannot prove exclusive write control. No physical write was performed.

## Final B/D/E/G qualification

The historical development and collector limitations below do not supersede the December 11 observations in the table above. The collector alone cannot establish independent D, external G or E durability; the recorded results were obtained with separate procedures.

### B · Namespaces, roots and descriptors

Two owner sweeps observed 14 mount namespaces and 15 namespace/root combinations. The 129 empty kernel-thread views form one group. The separate devtmpfs view is read and checked as an ordinary mount table. The collector enumerates individual tasks in /proc/PID/task/TID, groups them by namespace, root mount ID and inode, checks start time and roots, reads representative mountinfo via procfs and compares two observations. An empty view is accepted only for a confirmed kernel thread with verified absence of root and cwd or a verified ramfs/tmpfs root, and an independent complete view in the same namespace. No exclusions by PF_KTHREAD alone, name or PID. Linux mounts_open_common captures the root from task->real_fs and show_mountinfo filters by that root. Empty output alone cannot establish coverage.

Descriptor scans inspect individual tasks and compare character/block type and major/minor even through aliases. Regular files on known NVMe-backed filesystems are also detected. A disappearing descriptor invalidates the sweep. Up to three bounded attempts seek two complete identical observations, and an earlier consumer preserves STOP. This does not establish exclusive write control. Ordinary partitions without a slaves directory are supported; their parent relationship is checked separately.

GVFS FUSE exposes GIO resources and the Document Portal can proxy files from other filesystems. fuse.gvfsd-fuse and fuse.portal remain **NOT PROVEN** for unknown backing. Detected NVMe mounts or NVMe-backed open files give **STOP**. A minimal mode for separate qualification is an agreed local text session before Phosh/GVFS/Portal starts or an orderly logout after saving the user's work. The collector stops no services. Recheck that both FUSE types are absent from all visible roots and that mount and descriptor coverage is complete. [GVFS](https://wiki.gnome.org/Projects/gvfs/doc) · [Document Portal](https://flatpak.github.io/xdg-desktop-portal/docs/documents-and-fuse.html)


Physical follow-up on Linux 7.3.8-opiarch-pciefix: kernel-thread root and cwd were identical read-only nullfs (magic 0x4e554c4c). Two task sweeps inspected 626 tasks and 15 root views; 131 kernel tasks shared the empty view, with independent nonempty coverage in the same namespace. The nullfs case requires a confirmed kernel task, matching pinned root/cwd device, inode and mount ID, exact filesystem magic, read-only status and stable task identity. Existing independent namespace coverage remains mandatory; nullfs is not a general mount allowlist entry. With Phosh/GDM and user GVFS/Portal services temporarily stopped by the owner (no persistent configuration changes), the in-memory engineering probe passed B.namespaces, B.access, B.mounts, B.btrfs and B.fd. This is not qualification of the newly committed artifact or exclusive write control. Restore the display manager with `sudo systemctl start display-manager.service` when maintenance is complete.

### D · Minimal engineering OTP module

The verified Linux 7.3.8 rockchip-otp driver supports rockchip,rk3568-otp, uses the four specified clocks/resets and exposes a read-only NVMEM provider. Kconfig requires ARCH_ROCKCHIP or COMPILE_TEST and HAS_IOMEM. The observed kernel has NVMEM, NVMEM_SYSFS and the separate eFuse driver, with the OTP driver disabled. This explains the missing binding and provider for the observed DT node without a status override.

The first engineering check used scripts/build-spi-otp-module.sh PREPARED_KERNEL_TREE to compile just the ARM64 module against the older kernel's exact prepared tree and Module.symvers. The new [engineering SD workflow](engineering-sd.md) builds and packages CONFIG_NVMEM_ROCKCHIP_OTP=m with its matching kernel and DTB. The collector does not load the module. Actual binding and OTP evidence still require a test on the board.

The probe permits only the expected DT node, bound driver and a unique associated provider. Two pread calls access only id@a, offset 0x0a, length 16 bytes. U-Boot rockchip_cpuid_set derives a serial with two CRC32 passes over odd and even bytes if serial# is absent. fdt_support.c exports the current serial# to DT. The 17 raw bytes alone cannot establish their origin. A match establishes a D.otp observation only, without production enrollment or hardware attestation. IDs and their hashes are never printed.

### E · Placement and a future durability check

Use the existing /var/lib/opiarch/backups. E.readiness checks the private path, single SD-backed Btrfs and free-space headroom. E.backup checks an existing 16 MiB image and its MTD metadata. Placement readiness does not require creating journal phases, snapshots or receipts. E.durability remains **NOT PROVEN**. A completed temporary file, fsync, atomic no-clobber link and directory fsync publish backup metadata and journal records. Failure before publication cannot promote partial JSON. A visible record after a failed directory fsync is not a durability guarantee. Btrfs receipts alone cannot resist subvolume rollback.

Future protocol, with separate approval: use an isolated test volume outside production directories to inject partial writes and ENOSPC, interrupt before and after file/directory fsync, power-cycle the test system, verify records after cold boot and attempt reuse after a snapshot rollback. Use synthetic data and mocked NOR only. The backend requires an enrolled ext4 USB receipt store outside Btrfs. Qualify the filesystem and storage device used by the board before enabling writes. This protocol has not run on the reference board.

### G · Independent custody

G.host on gigarch checks private file modes, size, stability, full equality and distinct observed physical backing through ext4 and sysfs. Direct ATA and PCI NVMe are supported. Unknown or virtual backing remains **NOT PROVEN**. Record G.host separately with its observation date and comparison against a trusted original reference. On Orange Pi G remains **NOT PROVEN** pending external evidence review. Two copies on one physical disk or identical hashes alone do not prove independent custody or durability.

## Transaction-time isolation

The installed `opiarch-spi-qualify --isolation-only` reports only the twelve B subchecks and aggregate B; it neither changes devices nor prompts for private references. The backend requires all thirteen PASS results and exit status zero. A missing, duplicate, contradictory or failing result blocks the operation. F additionally compares the current VT with sysfs `tty0/active`. The updated runtime checks require validation of the final package, without rewriting historical A–G evidence.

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
