# Alpha license and source preparation

This is a work-in-progress compliance kit, not legal clearance. The input manifest binds the two accepted audit reports (CI 48120209207). Their inventories contain 611 distinct package identities; all source, notice and redistribution approval flags default to false. The collector produces the complete versioned license register and per-package CVE register, then looks up only the 18 priority signed ARM package archives, verifies the documented Arch Linux ARM build-system fingerprint and records .PKGINFO, .BUILDINFO and regular license notice files. It compares downloaded PKGBUILD content to pkgbuild_sha256sum in the signed archive. No package is installed or executed, no candidate image is downloaded or rebuilt. A missing exact archive/recipe is an explicit unresolved status, not a clean finding. Same version is not proof of byte-identical installed files; compare signed package payload and installed metadata separately. A matched PKGBUILD is only a starting point: acquire exact source archives, patches, build configuration and notices; verify hashes and patch ancestry; record obligations and provide durable corresponding-source access before distribution.

## Outstanding source decisions

- wget 1.25.0-6: verify CVE-2021-31879 and CVE-2026-58469/58470/58471/58472 against exact source. Upstream fix commits for the recent issues are 37a40fcb450153f69537c7cbc2a7a4fb0b6f7826, 43d3ba9336bc94937e6fae2365c6ffd30c34ffcf, c2640fe5171c59f87c58dc9fcb195b2d18b010ee, dd692d9cea5335b181d877ae917fe6e75587a812 respectively. ARM build date July 15 2026. Do not infer the patches are present.
- libxml2 2.15.4-1: ARM build date September 4 2026. New advisories explicitly include upstream 2.15.4 (e.g. CVE-2026-137072 and 137074). Verify actual source and downstream backports for all recent entries, including 137073/137075/137082; expand to other applicable CVEs. No exact ARM source closure.
- libtiff 4.7.2-2: ARM build date October 13 2026. Upstream 4.5.0 notes document fixes for 34526, 3570, 3627, 3597, 2056, 2057, 2058 (2022). Older 1354 and 1622 have fix evidence in 4.4.0/4.4.0rc1. Review remaining individual entries and the actual recipe/source. Other distributions' backports do not prove this package fixed.
- Perl: check installed CPAN/Encode versions. Complete the remaining groups in docs/alpha-security-review.md. Independently screen kernel, U-Boot, firmware and previously unmapped dependencies.

Sources:
- https://archlinuxarm.org/packages/aarch64/wget
- https://archlinuxarm.org/packages/aarch64/libxml2
- https://archlinuxarm.org/packages/aarch64/libtiff
- https://archlinuxarm.org/about/package-signing
- https://security-tracker.debian.org/tracker/source-package/wget
- https://security-tracker.debian.org/tracker/source-package/libxml2
- https://libtiff.gitlab.io/libtiff/releases/v4.5.0.html
- https://security-tracker.debian.org/tracker/CVE-2022-1622
- https://advisories.gitlab.com/conan/libtiff/CVE-2022-1354/

ARM package catalog confirms matching version and origin Arch Linux, but the Source Files pages and GitLab raw recipe/API endpoints were inaccessible to the review client. CI attempts exact hash matching; it is not evidence that these URLs will resolve. No vulnerability declared fixed solely from upstream version. If a fix is demonstrated absent, prepare a coherent signed security refresh, never a partial Arch upgrade.

## Distribution checklist (all open until evidence reviewed)

1. Original OpiArch GPL-3.0-only: exact source tree, LICENSE, build scripts, corresponding source availability; preserve upstream kernel GPL-2.0-only/per-file terms and patch attribution.
2. Kernel and U-Boot: exact build source artifacts/commits, config, patches, dependencies, Rockchip combined-image redistribution conditions. No standalone proprietary blobs where prohibited.
3. All 611 package identities: verify actual license texts and choices, obtain exact source/build inputs for each source obligation, retain required notices. Separate standard common license texts from custom notices.
4. Firmware: inventory actual included vendor files and WHENCE terms; do not treat linux-firmware meta-package CC0 as permission for vendor binaries.
5. Touch: FDK AAC copyright/source terms and separate patent question, Ghostscript/IJS/gsfonts AGPL and libraw choices; review integration and applicable jurisdiction. No patent clearance asserted.
6. Match source and notice bundles to exact release checksums; preserve durable access before signing or publishing. Do not redistribute collected third-party evidence beyond the rights granted by its licenses.

The workflow exports metadata and package notices for review, not a finished source distribution. It does not copy entire archives or publish releases. CI green means evidence generation, never public release authorization.

Outcome CI 48124207291: 611 package identities, 40 package/CVE rows, 18 signed archives verified, zero exact recipe matches. [Evidence](https://github.com/JstexKU/OpiArch/actions/runs/48124207291/artifacts/16196646573). Preserve the register; do not repeat broad recipe collection automatically. Owner chose lean Alpha qualification with private hardware tests in parallel; actual required source/notices and redistribution rights remain public-release conditions, not waived. Focus follow-up on demonstrated blockers.
