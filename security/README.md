# OPI-009 — Alpha security, privacy and licensing review

Status: in progress, NO-GO for public release. Scope: source tree fa28d511482de1384f7de98c3338d75ffd24670a and exact compact image artifacts 16190371012/16188958077 (image signature acceptance CI 48117066544). New audit CI is evidence gathering, not approval. No image, package or physical device changed.

| Area | Evidence / remaining gate |
| --- | --- |
| Supply chain | Pinned artifact ZIP + inner SHA256, upstream signed kernel/rootfs; native package and signature checks passed. Actual production trust bootstrap, upstream U-Boot/rkbin source authentication, owner key and public HTTPS retrieval remain open. |
| SSH/first boot | Real restricted SSH test passed earlier. Shared root password is explicit opt-in only, still a race on untrusted LAN. Prefer unique provisioning or local console. Physical systemd/PAM/console and repeated interruption review pending. |
| Privileges | Narrow Polkit action, explicit root authorization, no arbitrary root command in profile planner. Audit installed ownership/modes; real Polkit session and privileged environment review remain open. |
| Storage | SPI and physical migration writes blocked. SD expansion is limited to expected layout; recovery and per-device storage UUID uniqueness remain open. Loop tests are not physical acceptance. |
| Privacy | Exact image inspection checks locked accounts, empty machine ID, absent host keys/provisioning/administrator state, Wi-Fi/Bluetooth/home state. No user secret contents emitted. Logs/capabilities inventoried. Full Git history and clean-boot traffic/privacy review remain pending. |
| File metadata | Docker-export provenance alone does not establish preservation of all xattrs/ACLs/capabilities. Collect actual installed setid/capability inventory; compare to exact signed package metadata and expected post-install hooks before release. |
| Dependencies | Extract exact Pacman metadata from both images; compare candidate issues against current Arch tracker with native vercmp. This is screening only: package revisions/backports and architecture can differ. Independently review both kernels, U-Boot, firmware and local packages. No mapping is not a clean result. |
| Licensing | Inventory installed package license fields and license directories; GPL and other corresponding-source obligations, third-party notices, firmware redistribution conditions, and exact upstream sources must be reviewed. No assumption that a package license label grants image redistribution. |
| Repository | Current tracked tree CI permissions and pinned actions checked. Full history/secret scan, dependency provenance, and independent Codex review still required. |

The audit job opens only a new local copy of each known image using a read-only loop device and nosuid,nodev,noexec mounts, no candidate userspace execution. It verifies source SHA256 before and after, emits inventory/advisory JSON and sanitized logs. A failed gate must be investigated; no silent waiver. Advisory feed is fetched over HTTPS and preserved with timestamp/digest; manual applicability review required even if CI green.

Source: https://security.archlinux.org/all.json (Arch Linux Security Tracker, not comprehensive ARM coverage). Follow https://man.archlinux.org/man/arch-audit.1.en for the upstream screening model. See [licensing](../docs/licensing.md) and [SECURITY.md](../SECURITY.md).

Next: review both inventories and CVE candidates, address confirmed issues with smallest relevant rebuild/overlay, verify corresponding source and notices, and request independent review before OPI-010. Do not mark audit complete before reviewing evidence.

CI 48118570600 stopped for both variants before fetching either image: Ubuntu Noble installed pacman-package-manager but `command -v vercmp` failed. Noble packages vercmp in makepkg. The corrected CI installs makepkg, logs the binary owner and verifies version/release and epoch comparison before running the audit. No candidate image was inspected in the failed run; no security or license verdict can be drawn. No candidate bytes changed. Follow-up audit pending.
