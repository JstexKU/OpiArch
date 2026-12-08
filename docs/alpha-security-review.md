# OPI-009 — candidate review, 2026-12-08

**NO-GO for public release.** This is a review of the exact accepted compact image candidates, not a new build or general statement of CVE-free status. The audit run [48120209207](https://github.com/JstexKU/OpiArch/actions/runs/48120209207) passed both jobs. Downloaded evidence ZIPs independently matched the GitHub SHA256 digests:

- Base [16193129122](https://github.com/JstexKU/OpiArch/actions/runs/48120209207/artifacts/16193129122): 74248d84f37ff56a2b20e1235b743b451bd3c744002dbace2324cd3ffed9becb.
- Touch [16195421141](https://github.com/JstexKU/OpiArch/actions/runs/48120209207/artifacts/16195421141): 26ab4e6f6038379bdcf472ca71a9c1f4badcd841385930aa3bf7e937814a9c77.
- Both reports use the same Arch advisory feed SHA256 01f5a4388e85af9805695a577e7e0bae912d45ac07e6376e962cbf63d89f653d, fetched 2026-12-08 17:37 UTC.

## Actual inventory and review

| Evidence | Base | Touch |
| --- | ---: | ---: |
| Packages | 215 | 611 |
| Blocking automated findings | 0 | 0 |
| Missing license labels | 0 | 0 |
| License directories | 104 | 288 |
| Nonempty logs | 0 | 0 |
| World-writable regular /usr files | 0 | 0 |
| setuid/setgid files | 17 | 18 |
| Files carrying capabilities | 2 | 3 |
| Advisory package/group rows | 10 | 18 |
| Distinct advisory groups | 7 | 15 |
| Distinct CVE identifiers in those groups | 10 | 37 |
| Unmapped packages | 120 | 436 |

Touch contains both gnome.desktop and phosh.desktop session descriptors; installed GNOME shell/session are Phosh dependencies and the default profile is Phosh. Do not remove them. Both images have newgidmap/newuidmap capabilities; Touch additionally has gst-ptp-helper. The presence of these xattrs is encouraging, not proof that all signed package modes/ACLs/capabilities and post-install expectations were retained. No unexpected writable privileged file was reported. Compare exact package ownership, payload metadata and post-install operations before release. Source-image hashes stayed unchanged. No candidate userspace was executed by the audit.

## Advisory applicability

The feed marks several old groups Vulnerable without a fixed version. Do not equate this with current upstream vulnerability, and do not mark a whole package safe merely because its version is newer. The four systemd split-package rows are one issue. This preliminary review covers all 15 distinct groups, with the following dispositions: upstream fix evidence (strong indication, exact ARM package source/patch verification still required), likely resolved but component/source check required, and open. No automatic waiver or change to the original reports.

| Group / CVE | Installed version | Assessment and evidence |
| --- | --- | --- |
| AVG-2885 / CVE-2025-5278 | coreutils 9.12-3 | Upstream fix shipped in 9.8 (8c9602e3a145); version newer. [Debian tracker correction](https://lists.debian.org/debian-security-tracker/2026/10/msg00031.html). Verify ARM build provenance. |
| AVG-2898 / CVE-2025-6170, 49794, 49795, 49796 | libxml2 2.15.4-1 | Older xmllint/Schematron issues have upstream fixes; [6170](https://security-tracker.debian.org/tracker/CVE-2025-6170), [49794](https://security-tracker.debian.org/tracker/CVE-2025-49794), [49795](https://security-tracker.debian.org/tracker/CVE-2025-49795), [49796](https://security-tracker.debian.org/tracker/CVE-2025-49796). Version evidence favorable, verify exact tag and build; newer libxml2 CVEs are separately open (see below). |
| AVG-2765 / CVE-2022-2068 | openssl 4.1.1-1 | Upstream fixed in 3.0.4; [OpenSSL advisory timeline](https://openssl-library.org/news/timeline/index.html). Check exact source and obsolete c_rehash script status. |
| AVG-2882 / CVE-2025-4575 | openssl 4.1.1-1 | Upstream fixed in 3.5.1; [release announcement](https://openssl-library.org/post/2025-07-01-release-announcement/index.html). Exact build verification required. |
| AVG-2901 / CVE-2025-6020 | pam 1.7.3-1 | Upstream fixed in 1.7.1, [Linux-PAM NEWS](https://github.com/linux-pam/linux-pam/blob/master/NEWS). Favorable version evidence; confirm installed PAM configuration and provenance. |
| AVG-2893 / CVE-2025-4598 | systemd, systemd-libs, systemd-resolvconf, systemd-sysvcompat 262.2-1 | Fix commits in v258; [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2025-4598). One CVE, four rows. Verify exact source and coredump configuration. |
| AVG-1892 / CVE-2021-31879 | wget 1.25.0-6 | OPEN. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2021-31879) still records unresolved upstream treatment. Do not infer fixed solely from newer number; inspect exact ARM PKGBUILD and source patch. Avoid authenticated cross-origin redirects meanwhile. |
| AVG-1855 / CVE-2020-23922 (Touch) | giflib 6.1.3-2 | Older CLI crash through 5.1.4; Debian notes limited security impact and fixed newer distributions. [Tracker](https://security-tracker.debian.org/tracker/CVE-2020-23922). Likely resolved; exact source check pending. |
| AVG-2520 / CVE-2020-23109 (Touch) | libheif 1.23.7-1 | Debian records fixed older packages; [tracker](https://security-tracker.debian.org/tracker/CVE-2020-23109). Favorable version evidence only, exact upstream patch/tag pending. |
| AVG-2842 / 19 CVEs from 2022 (Touch) | libtiff 4.7.2-2 | OPEN group-level review. [Debian TIFF tracker](https://security-tracker.debian.org/tracker/source-package/tiff) and individual records include earlier fixed releases, e.g. [48281](https://security-tracker.debian.org/tracker/CVE-2022-48281) and [3970](https://security-tracker.debian.org/tracker/CVE-2022-3970). Need per-CVE upstream fix ancestry; do not close all 19 on that basis. |
| AVG-2721 / CVE-2022-1354, 1355 (Touch) | libtiff 4.7.2-2 | Older fixed distribution versions exist; [1354](https://access.redhat.com/security/cve/cve-2022-1354), [1355](https://security-tracker.debian.org/tracker/CVE-2022-1355). Likely resolved; exact source review pending. |
| AVG-2850 / CVE-2021-3575 (Touch) | openjpeg2 2.5.4-1 | Fixed upstream v2.5.1; [tracker](https://security-tracker.debian.org/tracker/CVE-2021-3575). Favorable version evidence; verify ARM source. |
| AVG-2630 / CVE-2020-16156 (Touch) | perl 5.44.0-1 | CPAN fixed in 2.29; [tracker](https://security-tracker.debian.org/tracker/CVE-2020-16156). Confirm actual bundled CPAN module version. |
| AVG-2264 / CVE-2021-36770 (Touch) | perl 5.44.0-1 | Encode fixed in 3.12; [tracker](https://security-tracker.debian.org/tracker/CVE-2021-36770). Confirm actual bundled Encode version. |
| AVG-2890 / CVE-2025-40909 (Touch) | perl 5.44.0-1 | Fix described in [Perl 5.40.3 release notes](https://perldoc.perl.org/5.40.3/perldelta). Favorable version evidence; verify exact source. |

### Additional checks outside the Arch feed

The feed is not comprehensive or ARM-specific. Prioritize current wget 1.25.0 issues CVE-2026-58470/58471/58472 ([Debian wget tracker](https://security-tracker.debian.org/tracker/source-package/wget)); upstream fixes exist for these newer entries, but actual Arch ARM package revision 1.25.0-6 may or may not contain them. Also investigate recent libxml2 2.15.4 entries CVE-2026-137072/137073/137074/137075/137082 ([Debian libxml2 tracker](https://security-tracker.debian.org/tracker/source-package/libxml2)). These are potential additional issues, not confirmed vulnerable binary findings. Obtain exact build recipes and upstream sources before changing packages. Review both kernel releases, U-Boot, firmware, remaining unmapped packages and runtime exposure independently. No rebuild justified yet by this preliminary assessment alone.

## Licensing disposition

- All package license fields exist; common license texts may be shared, so the count of license directories is not a missing-license count. The metadata includes broad source-obligation indicators (GPL/LGPL/AGPL/MPL/CDDL/EPL etc.) in 140 Base and 362 Touch packages under a deliberately broad string match, not a legal determination.
- OpiArch original code GPL-3.0-only; Linux and U-Boot retain upstream licenses. Keep matching source, patches, build recipes/config and notices for the exact distributed binary versions. GPL binary downloads require corresponding source access under the applicable license terms; merely linking to a moving upstream branch is inadequate. [GNU FAQ](https://www.gnu.org/licenses/gpl-faq.html).
- Both images contain linux-firmware 20261124-1 and its vendor splits (AMD/AMD GPU/Atheros/Broadcom/Cirrus/Intel/MediaTek/NVIDIA/other/Radeon/Realtek/TI/WHENCE); assess actual firmware files and WHENCE terms individually, including vendor-specific redistributions. U-Boot includes Rockchip DDR/BL31 binary conditions. No arbitrary firmware republishing.
- Touch contains libfdk-aac 3.0.0-1 (LicenseRef-Fraunhofer). The [FDK AAC license](https://spdx.github.io/license-list-data/FDK-AAC.html) permits redistribution subject to conditions, including license/source obligations, and does not grant patent licenses. Check exact installed text, source access, codec integration and distribution territory/patent implications; consider a dependency-respecting alternative if not cleared. Do not assume open-source copyright terms settle patent rights.
- Touch ghostscript 10.08.0-1 and ijs 0.35-7 (AGPL), gsfonts 20200910-6 (AGPL with font exception), libraw 0.22.3-1 (CDDL/LGPL) need corresponding source/notice review. Inspect actual license texts and choices, not just tags.
- Review custom/none/LicenseRef labels, including dnssec-anchors, iana-etc, licenses, krb5, popt, sudo, vim/runtime; Touch adds gd, gsm, hidapi, l-smash, libbsd, libglvnd, libvpx, libyuv and unzip. No conclusion that these are prohibited. The report lists presence of license directories, not their complete contents. Obtain per-package exact source/build manifests and archive required notices/source before releasing. No blanket legal approval.

## Remaining release gates

1. Exact ARM recipe/patch verification for the above findings, expand screening to recent upstream advisories and custom kernels/firmware. Decide security refresh only for demonstrated relevant issues; avoid partial Arch upgrades.
2. Corresponding-source and notice archive; firmware and FDK license review, verified redistribution decisions.
3. Compare privileged file metadata to exact signed package payloads and install hooks; audit first-boot exposure/PAM/Polkit, no telemetry/secret state on real hardware, history secret scan, per-device storage identity, recovery and independent Codex review.
4. Production signing and publishing only after reviewed candidate and physical acceptance.

The desktop-layer workflow now excludes documentation-only desktop paths; its own workflow-file edits are manual-dispatch only to avoid an expensive build for a trigger-filter change. Security inventory workflow likewise watches executable audit scripts/tests, not audit prose. Actual code changes still trigger checks. The already completed documentation-triggered desktop run 48120211856 is not a new release candidate. No package or image inputs changed in this review.
