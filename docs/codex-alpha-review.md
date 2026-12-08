# Independent Codex review — OPI-009 gate

Repository: JstexKU/OpiArch, main. Review the commit containing this file and record its full SHA. Read AGENTS.md first. Independent review only; create a separate branch or report, do not merge, sign, publish, flash or modify physical devices. Do not run redundant kernel, U-Boot, rootfs or image builds. Reuse accepted artifacts and targeted tests. Do not assume previous assistant assessments are correct.

## Evidence to inspect

- Compact image acceptance CI 48108903343 (Base artifact 16190371012, Touch 16188958077); signatures CI 48117066544.
- Exact image security audit CI 48120209207, reports 16193129122 and 16195421141; verify SHA256 against release/license-review/inputs.json.
- Native signed repository CI 48114966789, channel/TLS CI 48116040614, full offline migration/initramfs CI 48112143420.
- docs/alpha-security-review.md, docs/licensing.md, release/license-review/, release/alpha-inputs.json, security/README.md. Review source/license evidence CI associated with the commit that introduces the collector; never treat an unresolved recipe as clearance.

## Review tasks

1. Reconcile all 15 distinct advisory groups/37 CVEs from Touch and additional current applicable issues, especially wget/libxml2; confirm exact signed ARM package, PKGBUILD hash, immutable recipe/patch/source digest and fix ancestry. Check bundled Perl module versions, all TIFF entries, both kernels, U-Boot, firmware, openssh/PAM and dependencies. Classify each as fixed, not affected, affected or unresolved with specific primary evidence. Flag false negatives and stale CVE feed assumptions. Do not fetch or execute exploit code.
2. Verify license register covers exact package identities. Evaluate actual source/notice obligations, vendor firmware WHENCE, Rockchip DDR/BL31, FDK AAC and AGPL/custom licenses; document missing source or authorization. No blanket legal approval.
3. Review firstboot credential state, root SSH restrictions, interruption/locking, sudo/Polkit, environment/argument validation, metadata and path handling, privileged files and real device write gates. Check privacy and history secret indicators without printing credentials. Verify no destructive host operations can be triggered unintentionally, and recovery remains fail-closed.
4. Review SD growth/UUID collision, copy and migration integrity, initramfs, release archive split/signature validation and strict Pacman trust, source provenance and GitHub Actions filters/permissions. Check that release mode cannot bypass physical/security gates merely via test signatures; distinguish owner attestations from automated proof.
5. Verify README/ROADMAP EN/RU reflect actual evidence and open implementation items. Identify only necessary repairs and targeted regression tests. Verify docs-only changes do not trigger heavy CI.
6. Produce findings ordered by severity with path:line, evidence, reproducibility, fix recommendation and release-blocking status. Include per-CVE disposition, license/source checklist, tests actually run and exact reviewed SHA. Distinguish software acceptance, physical OPI-010, and public release GO/NO-GO. Do not mark anything passed without evidence.

Return a written report in a separate branch or PR for owner review. No automatic merge or production deployment. Actual independent review is pending until Codex returns its results.
