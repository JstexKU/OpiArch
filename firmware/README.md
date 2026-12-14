# AP6256 firmware evidence — OPI-010-FW

**NO-GO for redistribution of the tested four-file set.** This is evidence,
not legal approval. No firmware payload or package is published. Accepted
Base/Touch from CI 48163040902 remain unchanged.

On Orange Pi 3B v2.1 local copies from the owner's working system enabled
2.4/5 GHz scanning and Bluetooth initialization. Association and pairing
are still pending. [Pinned evidence](ap6256-provenance.json) contains SHA256,
byte sizes, Git blob IDs and repository revisions for all four candidates.
The Armbian sizes are consistent with the earlier rounded local listing;
the actual board SHA256 has not been supplied. Matching bytes can establish
identity with a public copy, not the original acquisition chain.

Sources:
- [Armbian firmware at inspected revision](https://github.com/armbian/firmware/tree/5c2a0a4b2f438a2dcb60720face971d263286d8b/brcm).
  README identifies proprietary firmware and restrictions; no specific
  grant for the four Armbian blobs was established.
- [Orange Pi firmware](https://github.com/orangepi-xunlong/firmware/tree/dc163b0ed2e0272d9ee31977a0e0a04884f0ae61).
  The NVRAM and HCD Git blobs match the Armbian entries; the generic Wi-Fi
  binary differs, although the APSTA/P2P binary shares its Git blob.
  This does not demonstrate a license or exact device acquisition.
- [RPi Wi-Fi copyright](https://github.com/RPi-Distro/firmware-nonfree/blob/b1833f18a816cf8fd73ca86e27f9eecea11bf991/debian/copyright).
  The added 43456 entries are attributed to Synaptics under restricted
  binary redistribution terms for relevant Synaptics chips. Only CLM is
  byte-identical to the inspected Armbian candidate. Applicability to the
  actual module and compliance are not established. Do not copy Pi-specific
  NVRAM as a substitute.
- [RPi Bluetooth copyright](https://github.com/RPi-Distro/bluez-firmware/blob/924fde7d1f0613d796e4512ac44ac33e4b91c4e3/debian/copyright).
  Cypress binary redistribution terms are documented, including the
  distributor's licensing correspondence. Its HCD differs from Armbian;
  those terms do not automatically cover the tested HCD.
- [Debian Raspberry-specific patch](https://sources.debian.org/patches/raspi-firmware/1.20260915-1/brcm_firmware/)
  includes older Broadcom terms allowing unmodified binary distribution
  for applicable Broadcom products with accompanying terms/notices.
  Do not apply those terms to unrelated versions merely by filename.
- [Buildroot AP6256 recipe](https://github.com/buildroot/buildroot/blob/master/package/armbian-firmware/armbian-firmware.mk)
  classifies the Armbian firmware as proprietary.

Read-only comparison on the current test board:
`python3 firmware/check-provenance.py /usr/lib/firmware/brcm`.
Or use `sha256sum /usr/lib/firmware/brcm/brcmfmac43456-sdio.* /usr/lib/firmware/brcm/BCM4345C5.hcd`.
Only share the four hashes; never upload the private reference image or
NVRAM contents. Local copying is limited to material the owner is entitled
to use. See `install-local.sh`; it is not called by image CI.

Release/package gate: require exact local identity or hardware acceptance
of a reviewed substitute; for each payload require a version-specific
grant covering this distribution and product, required notices and terms,
and regulatory/NVRAM compatibility. If unresolved, keep public image
firmware-free and require an independently reviewed lawful acquisition
path before declaring the feature/release accepted. Do not create a
public opiarch-firmware package or add it to signed repositories until
these gates are met. Do not alter CLM/NVRAM to bypass regional limits.
The signed wireless-regdb package is already present in both images.

## Русский

Найден полный комплект Armbian и зафиксированы его SHA256 и ревизии.
Фактические хеши установленного на плате набора ещё не получены.
CLM совпадает с файлом Raspberry Pi, остальные три файла отличаются от
лицензированных кандидатов Raspberry Pi. Условия Synaptics/Cypress
ограничены соответствующими микросхемами; не переносим их автоматически
на другие бинарники. Публичный пакет не создаём до подтверждения прав
на весь комплект. Принятые образы CI 48163040902 не изменены.

Для сравнения на плате используйте команду sha256sum выше; передавайте
только четыре хеша, а не содержимое NVRAM. Сканирование Wi-Fi и загрузка
Bluetooth подтверждены локально, подключение и сопряжение ещё предстоят.

## Follow-up 2026-12-09

[Version-specific history and licensing findings](ap6256-license-followup.md) and [draft vendor inquiry](ap6256-vendor-request.md). Additional exact blob matches are pinned in the manifest. No public release approval; the CLM has a stronger Raspberry Pi chain, but the full four-file set is not cleared. The vendor inquiry has not been sent.

## Local package decision

Use the working owner's files for private qualification, with `license=unknown`; see [local package instructions](local-package.md). No public redistribution approval. Manjaro is not selected. No firmware payload in Git or CI artifacts.
