# Board firmware — OPI-010-FIX-01

Orange Pi 3B v2.1: physical testing identified SDIO BCM4345/9. Stock
linux-firmware-broadcom 20261124-1 lacks the four files below. Local test
with files recovered from the owner's working system enabled Wi-Fi scanning
on both bands and Bluetooth firmware initialization; connection/pairing
are still pending.

| File under usr/lib/firmware/brcm | Status |
| --- | --- |
| brcmfmac43456-sdio.bin | local test only |
| brcmfmac43456-sdio.clm_blob | local test only |
| brcmfmac43456-sdio.txt | local test only |
| BCM4345C5.hcd | local test only |

Potential upstream: https://github.com/orangepi-xunlong/firmware and
https://github.com/armbian/firmware. Buildroot's AP6256 recipe identifies
three of these files and marks the Armbian firmware proprietary:
https://github.com/buildroot/buildroot/blob/master/package/armbian-firmware/armbian-firmware.mk
This is not a redistribution grant or proof of byte identity. The fourth
CLM file and exact NVRAM provenance also require review. No binaries,
private backup or unverified license are shipped. Public release remains
blocked until all four files have exact source revisions, SHA256, applicable
license and required notices (or an independently approved acquisition
method). Do not rename BCM43455 files or bypass package signatures.

Private engineering test: mount the trusted existing system read-only,
then run `sudo bash firmware/install-local.sh /mnt/reference/usr/lib/firmware/brcm`
from a checkout on the test board. Supply only files you are entitled to use.
The script refuses to overwrite different files and records SHA256; it does
not establish redistribution rights. Install regulatory.db through the signed
wireless-regdb package in a coherent system transaction; no private copy is
included in release inputs.

## Русский

На Orange Pi 3B v2.1 подтверждены сканирование Wi-Fi 2,4/5 ГГц и загрузка
прошивки Bluetooth после локального копирования четырёх файлов. Подключение
и сопряжение ещё не проверены. Публичное распространение файлов не разрешено
до подтверждения источника, SHA256 и условий лицензии для каждого файла.
Локальный скрипт предназначен только для закрытой проверки; не подменяет
лицензионную проверку. Пакет wireless-regdb включён в манифест Base.
