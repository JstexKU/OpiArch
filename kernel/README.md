# linux-opiarch

OPI-003a: packaging scaffold, not an installable release. Native AArch64 Arch Linux ARM build only. The exact reference config and patch are not yet imported. Do not install on the working prototype; its manually installed paths overlap this package. Test on spare media first.

Required inputs in this directory: config-final, rockchip-pcie-fix.patch, sources.sha256. Record SHA256 of the exact reference inputs and Linux tarball, verify upstream release signature independently, review config for private paths/keys, and preserve the original mail patch and authorship. No SKIP checksums. The build intentionally fails until inputs are present. Do not generate hashes from arbitrary downloaded replacements.

After review, run makepkg -s on an isolated native AArch64 build host. Verify package contents, ownership, kernel release, module dependencies and initramfs hook behavior on Arch Linux ARM before boot testing. No automatic extlinux edits or SPI writes. Stock linux-aarch64 remains installed.

Arch Linux ARM packaging convention: version-named marker in /usr/lib/initcpio and a dedicated preset, see https://github.com/archlinuxarm/PKGBUILDs/blob/master/core/linux-aarch64/PKGBUILD. Validate against the actual installed mkinitcpio hooks before distribution.
