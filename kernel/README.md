# linux-opiarch

OPI-003b: exact reference inputs imported. Experimental package recipe, not an installable release. Native AArch64 Arch Linux ARM build only. Do not install on the working prototype; manually installed paths overlap this package. Test on spare media first.

## Provenance
- config-original and config-final are unmodified reference files. The latter sets LOCALVERSION to -opiarch-pciefix. Other changes largely reflect compiler/toolchain detection.
- The original mail patch is preserved byte for byte: Niklas Cassel, 2026-11-23, Message-ID 20261123121217.1107902-2-cassel@kernel.org, PCI: dw-rockchip: Clear stale link down interrupt before unmasking it. Upstream archive: https://lore.kernel.org/linux-rockchip/20261123121217.1107902-2-cassel@kernel.org/
- reference.sha256 records the owner-provided reference hashes. sources.sha256 records all makepkg sources and matches PKGBUILD. Local config/patch checksums were verified. The Linux tarball itself and upstream PGP signatures have NOT yet been independently verified. Do not substitute arbitrary downloads or regenerate checksums to bypass verification.

## Native build preparation
On an isolated AArch64 Arch Linux ARM build host, as an unprivileged user, enter kernel/. Obtain the exact Linux archive and detached .tar.sign from kernel.org. Verify the release signature against an independently trusted release signing key (see https://www.kernel.org/signature.html). For example, with the trusted key already imported:

    xz -cd linux-7.3.8.tar.xz | gpg --verify linux-7.3.8.tar.sign -
    python3 check_inputs.py --require-tarball
    makepkg --verifysource
    makepkg -s

Do not use --skipinteg or --skippgpcheck. Build inputs are pinned by SHA256; the above signature check is a separate manual release gate. Review the build log, package metadata, ownership, kernel release, module dependencies and initramfs behavior before any installation. No automatic extlinux edits or SPI writes. Stock linux-aarch64 remains installed.

Arch Linux ARM packaging convention: version-named marker in /usr/lib/initcpio and a dedicated preset; see https://github.com/archlinuxarm/PKGBUILDs/blob/master/core/linux-aarch64/PKGBUILD. Validate installed hooks and depmod behavior in a test root before distribution. The recipe uses the host toolchain, so exact binary reproducibility is not yet established.
