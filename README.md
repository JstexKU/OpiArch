# OpiArch

Independent Arch Linux ARM-based system for Orange Pi boards. [Русский](README.ru.md)

**Status:** development prototype; no installable release yet. First target: Orange Pi 3B v2.1 (RK3566, AArch64). The reference device has booted directly from NVMe using its existing SPI U-Boot and a patched Linux 7.3.8 kernel. This is not a guarantee for other boards, drives or bootloaders.

## Profiles
- **Base:** command-line system, mandatory networking and SSH tools, Btrfs.
- **Touch:** Base plus Phosh/Phoc, touch keyboard, graphics, audio and mobile-friendly applications. Display-specific overrides are opt-in.

See [architecture](docs/architecture.md), [roadmap](ROADMAP.md), [licensing](docs/licensing.md) and [security](SECURITY.md). No installation instructions until a clean installation has been validated. Do not flash SPI or overwrite a working disk using this repository.

OpiArch is independent of Arch Linux ARM and Orange Pi. Own scripts and documentation are GPL-3.0-only; third-party components retain their licenses.
