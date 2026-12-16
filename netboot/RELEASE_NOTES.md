# OpiArch 0.1.0 Alpha 2 · Ethernet network installation

Orange Pi 3B v2.1 (RK3566). Choose **Base** for a console and optional desktops (XFCE recommended), or **Touch** for Phosh with GDM. Write one image to a spare microSD of at least 16 GB. Connect Ethernet with DHCP and internet access before power-on. No existing Arch installation is required.

[Linux and Windows instructions](https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.2/INSTALL.md) · [Инструкция на русском](https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.2/INSTALL.ru.md) · [Примечания к выпуску](https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.2/RELEASE_NOTES.ru.md)

The first boot retrieves the signed Arch Linux ARM root filesystem and packages from upstream mirrors. Availability, versions and download size depend on those mirrors. The card contains OpiArch kernel 7.3.8-2, U-Boot 2026.01-3 and signed [Generation 3](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-testing-000000003). Only the installation card is provisioned. SPI changes and NVMe/eMMC installation are separate, explicitly confirmed operations.

**Testing scope.** Native ARM64 CI tests the card layout and deployment from the installer filesystem. Board startup, DHCP and the interactive wizard on these new cards still need physical testing. Previous hardware tests covered microSD and standalone NVMe boot with the same OpiArch U-Boot. Empty SPI, eMMC and normal SPI restore remain unverified. Private AP6256 firmware is excluded. Do not rely on Wi-Fi or Bluetooth. No claim is made about previously reported libxml2 issues.

**Sources.** The tagged tree contains installer scripts, packaging and OpiArch code. See installer-sources.tar.zst for Debian source packages and notices, and the [kernel and bootloader source release](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-sources-0.1.0-alpha.1) for the reused builds.

Release key: A30BF37012B0B7661B338760BE1435946A58BC9B
