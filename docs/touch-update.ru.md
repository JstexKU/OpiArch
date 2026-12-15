# OpiArch Touch — обновление существующей microSD

Комплект предназначен для Touch с Management 0.1.0-8, Control Center
0.1.0-6 и Branding 0.1.0-7. Выполняйте установку, загрузившись с microSD
в исходный подтом `@`. Для этого обновления подходят уже скачанный образ
и четыре проверенных файла AP6256 владельца. Снимки, исходный корень
и подготовленный корень Recovery сохраняются.

## На gigarch

Распакуйте артефакт в отдельную папку, откройте её и сверьте
`source_commit` из `build.json` с коммитом целевого CI.

```bash
sha256sum -c SHA256SUMS
gpg --list-secret-keys --keyid-format long --fingerprint
```

Используйте полный отпечаток уже доверенного ключа подписания OpiArch.
Если такого ключа ещё нет, владелец один раз создаёт его локально и
защищает парольной фразой. Используйте тот же ключ для следующих выпусков
и пакетов репозиториев stable/testing. Экспортируется только публичная часть.

```bash
gpg --quick-generate-key 'OpiArch owner <owner@example.org>' ed25519 sign 0
gpg --list-secret-keys --fingerprint
```

Подставьте свою идентификацию и выбранный полный отпечаток. Если частный
пакет AP6256 уже есть, пропустите его сборку. Для первой сборки нужны
`makepkg`, `bsdtar` и каталог с четырьмя проверенными файлами владельца.

```bash
bash firmware/build-ap6256-package.sh "$HOME/private/firmware-backup" "$HOME/private/opiarch-ap6256"
AP="$HOME/private/opiarch-ap6256/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst"
FPR=ПОЛНЫЙ_ОТПЕЧАТОК
bash scripts/sign-touch-update.sh . "$FPR" "$AP"
```

Сценарий проверяет контрольные суммы комплекта, подписывает пакеты и
проверяет принадлежность подписей указанному ключу. Свежий каталог на
Orange Pi создаётся для этого обновления. Подставьте имя администратора и
адрес проверенной тестовой системы, загруженной с microSD.

```bash
TARGET=admin@opiarch
ssh "$TARGET" 'umask 077; mkdir -p "$HOME/opiarch-touch-update/AP6256"'
scp -r build.json SHA256SUMS owner-public.asc ./*.pkg.tar.zst ./*.pkg.tar.zst.sig \
  scripts packaging firmware docs "$TARGET:opiarch-touch-update/"
scp "$AP" "$AP.sig" "$TARGET:opiarch-touch-update/AP6256/"
ssh "$TARGET"
```

## На Orange Pi

```bash
cd "$HOME/opiarch-touch-update"
findmnt -no SOURCE,FSTYPE,FSROOT /
findmnt -no SOURCE,FSTYPE /boot
pacman -Q opiarch-management opiarch-control-center opiarch-branding
sha256sum -c SHA256SUMS
```

Сверьте источник корня и `/boot` с microSD и убедитесь, что `FSROOT` —
`/@`. При первом добавлении ключа сверьте весь отпечаток с gigarch по
отдельному доверенному каналу, затем подтвердите доверие вручную.
Для уже доверенного ключа эти действия повторять не нужно.

```bash
gpg --show-keys --fingerprint owner-public.asc
FPR=ПОЛНЫЙ_ОТПЕЧАТОК
sudo pacman-key --add owner-public.asc
sudo pacman-key --lsign-key "$FPR"
```

Проверьте подписи и установите комплект. Мигратор требует доверенную
подпись каждого пакета независимо от локальных параметров зеркал.

```bash
sudo pacman-key --verify opiarch-management-0.1.0-15-any.pkg.tar.zst.sig
sudo pacman-key --verify opiarch-control-center-0.1.0-13-any.pkg.tar.zst.sig
AP=AP6256/opiarch-firmware-ap6256-0.1.d1d1061dc4275766-1-any.pkg.tar.zst
sudo pacman-key --verify "$AP.sig"
sudo /usr/bin/python -I scripts/migrate-management.py install \
  ./opiarch-management-0.1.0-15-any.pkg.tar.zst ./opiarch-control-center-0.1.0-13-any.pkg.tar.zst
sudo /usr/bin/python -I scripts/migrate-management.py firmware-private "$AP"
pacman -Q opiarch-management opiarch-control-center opiarch-firmware-ap6256
(cd /usr/lib/firmware/brcm && sha256sum -c "$HOME/opiarch-touch-update/firmware/confirmed.sha256")
```

Для старого `staged: true` обновите сведения о загрузке в разделе
«Снимки и восстановление». Исходная подготовленная операция и её корень
остаются доступны. Соответствующая команда CLI —
`opiarchctl snapshots refresh-recovery --polkit`.

## Если установка прервалась

Сохраните вывод мигратора. При явном сообщении о незавершённой миграции
сверьте имя копии `alpha-…` в
`/var/lib/opiarch/management-migrations/` и используйте
`sudo /usr/bin/python -I scripts/migrate-management.py restore alpha-…`.
Восстановление копии останавливается, если пути уже принадлежат пакету.
Для возврата успешно установленных пакетов используйте имеющееся
офлайн-восстановление OpiArch или ранее сохранённые пакеты с доверенной
подписью. Исходный корень и данные восстановления удалять не требуется.

Изменение только загрузочного EDID отменяется отдельно через Control Center
или через исходную запись Extlinux. Если изображение не появилось и меню
недоступно, на обычном компьютере откройте FAT32-раздел microSD и в
`extlinux/extlinux.conf` верните исходный `DEFAULT` по
`extlinux/extlinux.before-edid`. Не заменяйте файл целиком, если позже
добавлялись записи восстановления.

## Новые проверки на Orange Pi

На логических 960×540 и 1024×600 проверьте нижний ряд GDM и кнопку
подтверждения на экране разблокировки Phosh. Правки используют
ресурсы установленных оболочек. При несовместимой версии остаётся штатная
разметка. Для EDID проверьте загрузку с проверенным файлом своего монитора,
затем возврат к исходной записи. Пока активна запись EDID, сначала отмените
подмену перед обновлением ядра или mkinitcpio, затем при необходимости
сформируйте её заново.

Для Keenetic достаточно одного сравнения. Используйте один тестовый SSID
WPA2-AES-only, свежий профиль на microSD и на эталоне NVMe и одну попытку
на каждой системе. Снимите `opiarch-radio-evidence` до и после попытки,
сопоставьте живой FDT, runtime PM SDIO и параметры профиля. Результат
смешанного WPA2/WPA3 проверяется отдельно после чистого A/B.

## Обновление кандидата OPI-031

Кандидат с Management 0.1.0-20 и Control Center 0.1.0-16 можно обновить без
перезаписи microSD. CI выдаёт комплект `opi-031-owner-update-*` с пакетами,
манифестом и SHA256. Распакуйте его на компьютере владельца, сверив хеш
артефакта на GitHub. Используйте уже доверенный ключ владельца.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . "$FPR"
```

Перенесите подписанный комплект на Orange Pi и из его каталога выполните:

```bash
sha256sum -c SHA256SUMS
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-23-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-19-any.pkg.tar.zst \
  ./opiarch-branding-0.1.0-11-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
```

Закройте и снова запустите Control Center. Branding обновляется до 0.1.0-11. Установленный частный AP6256 сохраняется. Ядро, DTB и U-Boot остаются принятых версий.

Этим же комплектом из трёх подписанных пакетов можно обновить установленный кандидат e464c3d напрямую.

## Обновление кандидата OPI-031 до OPI-032

Артефакт OPI-032 из Actions содержит Management 0.1.0-24 и Control Center 0.1.0-20. На кандидате уже должен стоять Branding 0.1.0-11. Перед переносом на плату проверьте комплект и подпишите оба пакета зарегистрированным ключом владельца.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . ОТПЕЧАТОК_КЛЮЧА_ВЛАДЕЛЬЦА
```

На плате из распакованного каталога обновления установите оба подписанных пакета одной транзакцией с защитным снимком.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-24-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-20-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
```

Откройте Control Center заново. После авторизации администратора проверьте список доступных целей переноса, смену WebP-превью обоев и причину отказа при проверке SPI. Сведения о системе показывают исходный коммит образа и коммит установленного пакета Management отдельными строками.

## Обновление OPI-032 до OPI-032-FIX2

Артефакт OPI-032-FIX2 из Actions содержит Management 0.1.0-25 и Control Center 0.1.0-21. На кандидате уже должен стоять Branding 0.1.0-11. Перед переносом на плату проверьте комплект и подпишите оба пакета зарегистрированным ключом владельца.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . ОТПЕЧАТОК_КЛЮЧА_ВЛАДЕЛЬЦА
```

На плате из распакованного каталога обновления установите оба подписанных пакета одной транзакцией с защитным снимком.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-25-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-21-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
```
