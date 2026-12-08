# Kernel lifecycle, signed updates and boot recovery

Design decision proposal — 2026-12-08. Scope: Orange Pi 3B v2.1, OpiArch Base and Touch. This document specifies acceptance criteria, not implemented functionality. Current kernel CI remains independent.

## 1. Kernel update policy (OPI-003e)

- Follow the supported Arch Linux ARM linux-aarch64 package version and its recipe/configuration, tracking kernel.org stable releases and security notices as additional inputs. An upstream announcement alone does not promote a release or force a major-series migration.
- A scheduled, read-only discovery workflow (initially daily) compares upstream version, packaging revision, source digest, and patch status with the accepted manifest. Deduplicate by candidate identity; create a reviewable report/PR only for a change. Do not execute arbitrary upstream PKGBUILDs or allow detection jobs to publish packages.
- Verify source archive SHA256 and upstream detached signature with allowed full fingerprints. Record upstream recipe revision, compiler, config diff, source and patch hashes, and exact build commit. Use a candidate branch/PR and approved hosted ARM64 build; no untrusted PR secrets or personal runners.
- Track the original Niklas Cassel PCIe patch by Message-ID 20261123121217.1107902-2-cassel@kernel.org, author, digest, upstream commit if found, and stable backport status. Preserve original attribution.
- Evaluate forward and reverse dry runs on pristine source (strict fuzz=0, no partial application). A reverse match or matching subject is evidence, not proof; verify the actual changed functions and stable history, including equivalent fixes with a different commit ID. Outcomes: APPLY (reviewed, not already present); UPSTREAM (verified equivalent fix, omit local patch); BLOCKED (ambiguous, conflict, dependency or regression). Never silently skip or force a patch.
- Review olddefconfig changes; require the board DTB, NVMe/PCIe, Btrfs, initramfs and necessary drivers. Build once per candidate, preserve unvalidated artifacts and test separately. New major/minor series and patch adaptations require explicit review.
- Keep package name linux-opiarch distinct from linux-aarch64; no conflicts/replaces. Increment pkgver for upstream releases and pkgrel for recipe/config/patch changes. Future distinct kernelrelease must include a revision/ABI identifier where needed to prevent two different binaries sharing a module directory. Do not change the current 7.3.8 reference ABI during this design step.

## 2. Distribution and trust (OPI-008)

- Start with a small additional aarch64 Pacman repository, not a mirror of Arch Linux ARM. Keep official repositories untouched. Stable and testing channels are separate; testing is opt-in. During initial alpha, manual installation of a verified candidate remains acceptable.
- Candidate artifacts are not public updates. Promote the exact accepted package digest after package, installation and physical tests, never rebuild at promotion. Keep previous accepted releases and their package signatures. Publish package files before the new database; validate a fresh client against staged repository, then switch the channel index. Keep earlier referenced files available to clients with old database copies.
- Packages and repo database must be signed. Generate the database using repo-add and sign it using a dedicated release signing identity. Bootstrap trust by independently verified full fingerprint/keyring; no TrustAll, SigLevel=Never, or unverified key downloads. The owner controls the release key offline initially. Separate public read-only CI from signing/publication. No secret in source, artifacts or logs.
- Example only (no endpoint exists yet): [opiarch] with SigLevel = Required TrustedOnly and Server = https://<approved-host>/opiarch/$arch. Verify exact syntax using the target Pacman version. Do not add a testing repository to normal images.
- Storage decision pending: GitHub Releases may retain immutable versioned package assets; a stable HTTPS index and package paths must be tested with Pacman. GitHub Pages may be viable for a small pilot but its site/bandwidth limits make it unsuitable as an assumed long-term binary mirror. Compare hosting options, signatures, retention, cost and availability before enabling clients.
- A normal pacman -Syu may upgrade the stock kernel independently. It updates linux-opiarch only when a newer accepted package is present. No local compile, patch application, or automatic fallback switch on routine package discovery. Monitor ABI compatibility with rolling userspace; do not recommend partial upgrades. If a security fix is blocked, report the reason and remediation, not an indefinite silent hold.

## 3. Boot and rollback (OPI-003d / OPI-004)

- Current reference: SPI Armbian U-Boot -> FAT /boot -> extlinux -> kernel, board DTB, initramfs -> Btrfs root. Do not write SPI or change the reference device as part of design.
- First verify package installation and mkinitcpio hooks in isolated ARM64 test root, co-install stock kernel, and devise a manifest-checked migration from manually installed paths. No global overwrite. Verify mounted /boot and free space before changes.
- Keep stock kernel and separate SD recovery. Stock kernel may still lack the PCIe fix and is NOT sufficient proof of NVMe recovery.
- Target boot layout: current confirmed OpiArch, candidate OpiArch, previous known-good OpiArch, optional stock entry. Only keep as many sets as safely fit; minimum is confirmed plus candidate and independent SD recovery. Each bootable set needs matching Image, DTB, initramfs and modules (including metadata) and a compatible root. Versioned paths and distinct release IDs prevent mixing. FAT lacks POSIX ownership/transactional guarantees; verify complete files and hashes, sync and read back before switching selection. Btrfs snapshots do not cover FAT /boot; coherent root recovery and package database consistency must be tested.
- Design separate retained package/slot ownership for fallback, rather than copying modules into paths Pacman may remove. Evaluate distinct versioned kernel packages with a tracking meta-package versus A/B slot packages with controlled inactive-slot update. Pick one after a packaging proof of concept; neither is implemented. Do not promise safe unattended upgrades with the current fixed paths.
- Generate extlinux entries from the installed manifest and the device's actual root identifier, never from personal UUIDs. Default stays confirmed until a candidate is staged. First manual selection via UART/USB if supported; menu title/timeout may be added after read-only capability check. HDMI and USB input require U-Boot drivers and console routing; touch input is optional research, not an alpha requirement.
- Automatic rollback is a separate gate: verify board U-Boot bootcount support, persistent backend, bootlimit, altbootcmd or supported extlinux fallback, reset semantics, watchdog/reset behavior and a Linux health-confirmation service. A hang cannot roll back without a reset. Boot success requires root mounted, matching release/modules, NVMe accessible and essential services healthy; GUI only for Touch if relevant. Keep recovery path usable when NVMe is unavailable. No fw_setenv or SPI writes until environment layout and recovery are validated on spare media and owner explicitly approves.
- Test interrupted install, insufficient /boot space, missing module/initramfs, bad kernel, watchdog/reset, cold boots, power loss during staging, repeated rollback and restoration from SD. Log results and exact package/bootloader hashes. Manual recovery is acceptable for initial alpha if documented and proven; automatic rollback cannot be advertised until demonstrated.

## 4. Milestones

| Block | Deliverable | Gate |
| --- | --- | --- |
| OPI-003c | Native ARM64 candidate and archive validation | CI and preserved artifact |
| OPI-003d | Isolated install, hooks, ownership, migration plan | Stock coexistence and initramfs evidence |
| OPI-003e | Upstream discovery, patch classification and update candidate | Reviewed manifest/PR, no automatic publication |
| OPI-004 | Recovery and versioned boot design | Proven SD recovery; board-specific U-Boot capability tests |
| OPI-008 | Minimal signed package repository and publication pipeline | Staged client update, signature and rollback checks |
| OPI-010 | Physical upgrade, fallback and recovery qualification | Spare media and approved test matrix |

References:
- https://docs.kernel.org/process/backporting.html
- https://docs.kernel.org/process/stable-kernel-rules.html
- https://man.archlinux.org/man/pacman.conf.5
- https://man.archlinux.org/man/repo-add.8
- https://docs.u-boot.org/en/stable/develop/bootstd/extlinux.html
- https://docs.u-boot.org/en/latest/usage/pxe.html
- https://docs.u-boot.org/en/v2025.07/api/bootcount.html
- https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits
- https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases
