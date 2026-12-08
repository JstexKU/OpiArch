# Native ARM64 candidate build

OPI-003c adds a GitHub-hosted Ubuntu ARM64 workflow on main (kernel-related paths or manual dispatch). The normal static CI is unchanged. The build downloads the exact Linux archive and detached signature, checks the reference manifests, verifies the uncompressed tar against pinned stable maintainer fingerprints from https://www.kernel.org/signature.html, then imports the signed generic Arch Linux ARM rootfs using the release key from https://archlinuxarm.org/about/downloads.

The rootfs URL and repositories roll forward; the rootfs digest, signature status, image ID, compiler, package versions, actual built config and commit are recorded. This is not a claim of binary reproducibility. The isolated native build runs as non-root with network disabled after dependency installation. No home runners or physical board are used.

Artifacts are experimental CI candidates only. Check SHA256SUMS, build logs and package-validation.txt before OPI-003d. Installation, initramfs hooks, upgrade/rollback, compatibility with the stock kernel and actual boot remain separate gates. The package is not released or installed by this workflow.
