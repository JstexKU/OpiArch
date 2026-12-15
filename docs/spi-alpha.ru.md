# FIX3 · Закрытая приёмка SPI на Orange Pi 3B v2.1

Рабочий Armbian 2026.01 можно оставить. Публичная запись закрыта. Только владелец на стенде выполняет этапы 4–11. При любом расхождении остановитесь.

## Подготовка выпуска издателем

Один раз на доверенной станции проверьте SHA архива CI и source_commit в build.json. В чистом распакованном каталоге задайте FPR существующего ключа выпуска, ORIGINAL и IMAGE как абсолютные пути к принятой независимой копии 16 МиБ и ранее собранному u-boot-rockchip-spi.bin. EXPECTED возьмите из ранее проверенной записи SHA256 всех 16 МиБ. Не вычисляйте его из нового неизвестного дампа.

```bash
sha256sum -c SHA256SUMS &&
OPIARCH_SPI_EXPECTED="$EXPECTED" OPIARCH_SPI_ORIGINAL="$ORIGINAL" OPIARCH_SPI_IMAGE="$IMAGE" bash scripts/sign-touch-update.sh . "$FPR"
```

Передайте весь комплект приватно, без дампа и ключа. Обычная подпись пакетов без этих переменных не создаёт spi-release. На доверенной microSD с уже настроенным ключом Pacman и /etc/opiarch/repository-owner.{asc,fingerprint} закройте Control Center. Из проверенного каталога выполните

```bash
sha256sum -c SHA256SUMS &&
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before ./opiarch-management-0.1.0-30-any.pkg.tar.zst ./opiarch-control-center-0.1.0-26-any.pkg.tar.zst
```

Нужно сообщение Verified private SPI acceptance policy. Если установка материалов не прошла, проверьте версии пакетов отдельно. Подписи проверяются автоматически по установленному ключу.

## 1. Оригинал на microSD

```bash
sudo opiarchctl bootloader backup --device mtd0
```

Нужны verified и board_bound, полный SHA256 должен совпасть с независимым. Сохраните имя каталога backup-… в B. В Control Center доступны проверка и сохранение через Polkit.

## 2. Независимая копия

Выберите два разных готовых USB ext4 по UUID, исключите системные разделы. Задайте COPY и LOG их UUID. Используйте несмонтированные диски с корнем под управлением root. Каталог original должен отсутствовать.

```bash
lsblk -o NAME,TRAN,UUID,FSTYPE,MOUNTPOINTS
sudo install -d -m700 /mnt/opiarch-spi-backup /var/lib/opiarch-spi-ledger /var/lib/opiarch/backups
sudo mount -o rw,nodev,nosuid,noexec UUID="$COPY" /mnt/opiarch-spi-backup &&
sudo opiarchctl bootloader export-backup --device mtd0 --value "$B" &&
sudo umount /mnt/opiarch-spi-backup
```

Сверьте verified и SHA256. Сохраните исходную копию на отдельном ПК.

## 3. RAM Recovery перед каждой записью

Стабильное питание, проверенный комплект 1c44953 и rkdeveloptool 1.32 на ПК. Выключите плату, извлеките SD. Войдите в MaskROM через штатный USB с BOOT. На ПК из каталога комплекта выполните sudo rkdeveloptool ld. Только одно 2207:350a Maskrom. Отпустите BOOT, вставьте доверенную SD, повторите ld. При том же результате выполните один раз

```bash
sudo rkdeveloptool db opiarch-rk3566-ram-loader.bin
```

На плате в активной локальной VT без SSH восстановите переменные COPY и LOG. Проверьте /dev/mmcblk1p2[/@], /dev/mmcblk1p1, отсутствие монтирований NVMe и версию 2026.01-opiarch-ram-recovery-1c4495317d5c+.

```bash
findmnt /
findmnt /boot
lsblk -o NAME,TRAN,UUID,MOUNTPOINTS
sudo opiarch-boot status
sudo mount -o ro,nodev,nosuid,noexec UUID="$COPY" /mnt/opiarch-spi-backup &&
sudo mount -o rw,nodev,nosuid,noexec UUID="$LOG" /var/lib/opiarch-spi-ledger &&
sudo install -d -m700 /var/lib/opiarch-spi-ledger/receipts &&
sudo sha256sum /mnt/opiarch-spi-backup/original/spi-backup.bin
```

## 4. Локальное разрешение

Сверьте внешний SHA256. Выберите один путь. В sudo opiarch-config откройте проверку обновления / восстановления SPI, сверьте план и подтвердите два запроса только после проверок ниже. Если sudo выдаёт псевдотерминал, используйте sudo openvt -s -w -- /usr/bin/opiarch-config с физической консоли. В CLI на настоящей VT задайте ACTION=update, для шага 9 задайте ACTION=restore.

```bash
sudo opiarchctl bootloader local-plan --device mtd0 --action "$ACTION"
```

Требуются can_authorize=true, все checks, правильные before, after, backup и диапазон [0,0x1b2000). Публичные ready и writes_enabled остаются false. Введите plan_token в PLAN и полученный confirmation в CONFIRM. Каждый действителен однократно пять минут.

```bash
read -r PLAN
sudo opiarchctl bootloader local-authorize --device mtd0 --action "$ACTION" --confirm "$PLAN" --value verified-offboard-backup
```

## 5. Запись владельцем из Bash

```bash
read -r CONFIRM
sudo opiarchctl bootloader local-execute --device mtd0 --action "$ACTION" --confirm "$CONFIRM" --value "CONFIRM-${ACTION^^}"
```

## 6. Проверка

```bash
sudo sha256sum /dev/mtd0ro
```

Нужны readback=pass, число изменённых секторов по плану и полный SHA256, равный after. При ошибке записи или прерывании сохраните питание, /var/lib/opiarch/spi-interrupted.json и каталог snapshot. Не удаляйте блокировку и не повторяйте запись. Частичная запись требует отдельного разбора через независимый RAM Recovery.

## 7–11. Холодный старт и возврат

7. После успеха выполните sudo systemctl poweroff. После остановки отключите питание и USB, загрузитесь с microSD без RAM-загрузчика. Проверьте sudo opiarch-boot status и findmnt /.
8. Снова полностью выключите, извлеките SD и запустите NVMe. Проверьте OpiArch U-Boot и корень на NVMe.
9. Вернитесь к шагам 3–6 с restore и прежним оригиналом. Не создавайте новую копию поверх оригинала.
10. Сравните sudo cmp /dev/mtd0ro /mnt/opiarch-spi-backup/original/spi-backup.bin (код 0) и исходный SHA256. Проверьте холодный запуск Armbian.
11. Только после успеха повторите 3–6 с update и новой авторизацией. Публичный допуск не меняется.
