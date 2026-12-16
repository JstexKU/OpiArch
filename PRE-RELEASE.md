# OpiArch v0.1.0-alpha.1 · Orange Pi 3B v2.1
[English](https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.1/RELEASE_NOTES.md) · [Русский](https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.1/RELEASE_NOTES.ru.md)

**Package installation on an existing bootable Arch Linux ARM aarch64 system.** This public edition provides Management, Branding and Control Center. Pacman performs a full update and retrieves dependencies from your configured official Arch Linux ARM mirrors. Review the script and transaction. It trusts the release key locally and uses a temporary repository configuration. No automatic SPI flashing, disk installation or conversion to a full OpiArch image. Existing OpiArch systems should use Update Manager.

**Установка на уже загружающуюся Arch Linux ARM aarch64.** Скрипт добавляет доверие к ключу выпуска, подключает поколение 3 на время установки и предлагает полное обновление системы с Management, Branding и Control Center. Проверьте скрипт и список изменений Pacman. Для установленной OpiArch используйте Update Manager.

```sh
url=https://github.com/JstexKU/OpiArch/releases/download/v0.1.0-alpha.1
mkdir opiarch-alpha && cd opiarch-alpha
curl -fLO "$url/install-alpha.sh"
curl -fLO "$url/owner-public.asc"
cat install-alpha.sh
sudo bash install-alpha.sh
```

Release key / Ключ выпуска `A30BF37012B0B7661B338760BE1435946A58BC9B`. Owner signatures cover packages, indexes, SPI files and instructions. SHA256SUMS covers this public subset and is unsigned. The installer is a separate unsigned helper. Verify it before use.

[Pacman packages](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-testing-000000003) · [Project sources](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-sources-0.1.0-alpha.1-supplement) · [Kernel and U-Boot sources](https://github.com/JstexKU/OpiArch/releases/tag/opiarch-sources-0.1.0-alpha.1)

### Known issues / Ограничения
Base and Touch images mentioned in the documentation are excluded pending third-party source matching. The package installer itself has not been tested on hardware. The reference board booted from microSD and standalone NVMe with OpiArch U-Boot. Empty SPI, eMMC and normal SPI restore remain untested. SPI files are for experts only. Use Ethernet.

Образы Base и Touch из документации исключены до подтверждения соответствия сторонних исходников. Скрипт установки пакетов на плате не проверялся. Подтверждены загрузка microSD и автономный NVMe с U-Boot OpiArch. Пустая SPI, eMMC и штатное восстановление SPI физически не проверены. Отдельный SPI предназначен для специалистов. Используйте Ethernet.
