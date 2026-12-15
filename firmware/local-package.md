# Local AP6256 package — private physical acceptance

Owner decision: use the existing working four-file set; package metadata
license=unknown. The local package recipe is GPL-3.0-only; the proprietary
payload is not relicensed. No permission to redistribute is inferred.
Manjaro is not selected (CI 48166874393: all four contents differ, metadata
license=unknown; signer trust not independently established).

Use only your own firmware that you are entitled to use. The preparation
tool snapshots the four files byte-for-byte, records SHA256 and generates
a PKGBUILD with pinned checksums. No downloads, remote repositories,
firmware blobs in Git or firmware artifacts in CI. Package version contains
the fingerprint of the local set. The package is architecture-independent
data; it depends on wireless-regdb and conflicts with ap6256-firmware.

On the working board, collect the four files into a private directory on
the build PC before replacing any SD image. Use the actual installed
working files, not a random mirror. On Arch (ordinary user, not root):

```sh
python3 firmware/prepare-local-package.py ~/opiarch-firmware-source ~/opiarch-firmware-build
cd ~/opiarch-firmware-build
sha256sum -c SHA256SUMS
makepkg --cleanbuild
```

If your local signature policy requires signing, build with makepkg --sign
using an independently trusted owner key; never disable signature checks.
Copy the resulting package (and its signature when required) privately to
a freshly booted test SD. Verify SHA256 of the package after transfer.
Use pacman -Qip and pacman -Qlp to inspect it. Check existing file owners
and conflicts; do not use --overwrite, --nodeps, or change SigLevel.
Install only on the fresh SD using sudo pacman -U with the actual local
package filename after checking that wireless-regdb is already installed.
Do not install over the manually copied firmware on the current working
SD: unowned files would conflict. Keep the existing SD as a reference.
Reboot and check wlan0, scan, association, Bluetooth and pairing. Do not
change regulatory calibration. No kernel compilation, SPI or NVMe writes.

## Русский

Используем четыре файла с рабочего устройства. Собираем локальный пакет
opiarch-firmware-ap6256 с license=unknown и фиксируем контрольные суммы. GPL-3.0
касается собственного кода, не прошивок. На свежей тестовой SD устанавливаем
пакет через pacman -U после проверки содержимого, контрольной суммы и
локальной политики подписи. Старую рабочую карту сохраняем как эталон.
Не включаем пакет в публичные образы/репозитории, пока права неизвестны.


## Signed private migration of the exact four-file overlay

The `firmware-private` mode of the approved migration helper verifies the
exact four installed payload paths, detached package signature, package bytes
against `confirmed.sha256`, and existing ownership. Unmodified unowned
copies are backed up before the local Pacman transaction. Modified paths,
symlinks and foreign package owners stop it. Run only on a test SD after
authorizing the device operation. The same `restore alpha-…` subcommand
recovers a failed transaction from the reported backup directory.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py firmware-private ./opiarch-firmware-ap6256-PACKAGE.pkg.tar.zst
```

Русский: режим `firmware-private` принимает подписанный частный пакет с
четырьмя подтверждёнными файлами. Точные файлы без владельца резервируются,
а изменённые копии, симлинки и чужое владение останавливают операцию.
Публичное распространение остаётся отдельным лицензионным условием.

## Owner-independent local import / Локальный импорт

Where the user may use the exact compatible files, build the package from
their own inputs on the board, using the existing recipe and Arch packaging
tools. Review the pinned hashes and sign the package with a key the system
administrator independently trusts in Pacman. The Control Center import takes
the package and its adjacent detached signature. It checks the actual payload
against the known board manifest. No OpiArch developer key is required.
For a clean installation without accessible firmware, Ethernet remains the
available path. No generally available compatible public AP6256 package or
redistribution grant has been confirmed.

При наличии своих законно полученных совместимых файлов соберите пакет на
плате по существующему рецепту. Проверьте закреплённые суммы, подпишите
пакет своим ключом, которому администратор доверяет в Pacman, и выберите
архив с соседней подписью в Control Center. Импорт сверяет сами файлы с
манифестом платы. Ключ разработчика OpiArch не нужен. Для чистой установки
без доступной прошивки используйте Ethernet. Общедоступный совместимый пакет
AP6256 и право его распространения пока не подтверждены.
