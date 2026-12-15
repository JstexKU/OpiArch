# OPI-032-FINAL-FIX1 · приёмка Orange Pi 3B v2.1

## Установленная Touch

Нужны Branding 0.1.0-11 и доверенный ключ владельца. В распакованном
opi032-final-fix1-owner-update сравните source_commit в build.json с SHA запуска.
На машине владельца проверьте файлы и подпишите оба пакета.

```bash
sha256sum -c SHA256SUMS
bash scripts/sign-touch-update.sh . "$FPR"
```

Перенесите подписанный комплект. На каждой проверяемой системе выполните
одну транзакцию из каталога комплекта. Закройте Control Center до установки.
Повторять перенос или устанавливать firmware отдельно не требуется.

```bash
sudo /usr/bin/python -I scripts/migrate-management.py install --snapshot-before \
  ./opiarch-management-0.1.0-28-any.pkg.tar.zst \
  ./opiarch-control-center-0.1.0-24-any.pkg.tar.zst
pacman -Q opiarch-management opiarch-control-center opiarch-branding
sudo opiarchctl storage switch-status
```

## Загрузка и возврат

1. Установите обновление и на уже перенесённую NVMe, и на microSD. Если NVMe
   ещё не обновлена, для первого входа доступен старый пункт nvme-UUID на SD.
   Вручную отключите ранее смонтированные в файловом менеджере разделы другой
   системы. Оставьте microSD вставленной. В Control Center или opiarch-config
   откройте «Накопители» → «Управление загрузкой». В CLI используйте команды ниже.
2. Проверьте target, UUID, selector и next. Подставьте выданный plan_token
   в течение пяти минут. После применения подтвердите перезагрузку отдельно.
   В режиме JSON перезагрузка не запускается. Не меняйте пакеты до перезапуска.
3. Проверьте switch-status, findmnt /, findmnt /boot и lsblk -f. Ожидаются
   system=nvme, configuration_source=sd, root_volume=@, /boot на NVMe.
   Без метки в командной строке источник unknown. Это не доказательство
   загрузки с NVMe. Менеджер меняет меню microSD и не меняет порядок обхода
   устройств в U-Boot. Если загрузчик игнорирует SD, проверьте его выбор по UART.
4. На NVMe разделы исходной карты должны оставаться отключёнными.
   Проверьте UDISKS_AUTO=0 через udevadm info -q property -n /dev/ИМЯ_РАЗДЕЛА.
   Для чтения явно откройте раздел в файловом менеджере и отключите его
   перед переключением. Проверьте штатное автомонтирование отдельной USB-флешки.
5. Создайте новый ручной снимок уже обновлённой NVMe. В разделе снимков
   последовательно выберите восстановление этого снимка, подготовку на устройстве
   и загрузку Recovery. Перезапустите плату. Ожидаются тот же UUID NVMe и
   /@opiarch-restore-… в findmnt -no FSROOT /. Проверьте сервисы и данные,
   подтвердите загрузку, выберите исходную систему, перезапустите и проверьте
   /@. Завершите восстановление. Это Btrfs Recovery, отдельная от RAM Recovery SPI.
6. Повторите план и применение с medium=sd. После перезапуска проверьте
   system=sd, configuration_source=sd и UUID карты. Проверьте systemctl --failed.
   При сбое выберите сохранённый исходный пункт через меню U-Boot.
   Копия предыдущего меню находится в extlinux/extlinux.before-switch на SD.

```bash
medium=nvme   # для возврата medium=sd
sudo opiarchctl storage switch-plan --medium "$medium"
read -r token
sudo opiarchctl storage switch-apply --medium "$medium" --confirm "$token"
```

## SPI · только проверка

Публичная запись закрыта. В рамках приёмки не выполняйте запись.
Используйте штатную проверку и резервирование SPI. Для локального допуска
нужны проверенная внешняя копия, зарегистрированная плата, OTP, внешний
журнал, активная локальная консоль и квалифицированная RAM Recovery. Сохранены
ограничения первого обновления, проверка чтением и восстановление в пределах
разрешённой области. Сбой не запускает автоматическую повторную запись.

Подпись u-boot-rockchip-spi.bin.sig проверяется рядом с бинарником в
/usr/share/opiarch/uboot зарегистрированным ключом выпуска. SHA256 бинарника
4bcba12431dbb8ed1c5140e8307b39b68f7e66a494e9f2670cf87107bcf07c12.
Ключ выпуска на плате нужен только в открытом виде.
Отдельный основной ключ подписи Ed25519 администратора размещается в
/etc/opiarch/physical-approval/admin.gpg.d (root, 0700, доступ через GPG agent).
Для окна квалификации владелец подписывает штатную регистрацию spi.json и
делегирование spi-admin.json с отдельными .sig в том же каталоге physical-approval.
Следующая команда создаёт шаблон из проверенной регистрации на станции владельца.
ADMIN_FPR задаётся полным отпечатком локального ключа в верхнем регистре.

```bash
jq --arg fp "$ADMIN_FPR" '{purpose:"opiarch-local-first-write-v1",fingerprint:$fp,
  case:[.board_id,.original_sha256,.candidate_sha256],ledger_uuid,reviewed_at,valid_until}' \
  spi.json > spi-admin.json
```

Окно до 24 ч. Локальное подтверждение выполняется в TUI через защищённое
обновление SPI и выбор локального администратора. Каждую операцию подписывает
локальный GPG по проверенному плану. Разрешение одноразовое, привязано к этой
загрузке и действительно до 15 минут. В рамках этой проверки остановитесь
на плане. Без подписи, делегирования или безопасной среды ожидается отказ.

```bash
sudo opiarchctl bootloader local-plan --device mtd0 --action update
```

## Частная сборка Base и Touch

Чистая копия коммита запуска, одноразовый нативный AArch64-хост вне CI,
loop, sudo, gh с доступом к артефактам. Выполнять обычным пользователем
из корня проекта. Входы лежат в $HOME/opi-inputs, выходной каталог должен
отсутствовать. Каталог ap6256 содержит четыре файла из firmware/confirmed.sha256.
Можно передать вместо каталога уже проверенный пакет владельца.
Запрещено публиковать частные образы. Проверка доступности ZIP выполняется
при сборке. Если артефакт истёк, не заменяйте его произвольной сборкой.

```bash
OPIARCH_LOCAL_FINAL=true bash scripts/build-engineering-refresh-local.sh both \
  "$HOME/opi-inputs/opiarch-base-16619632469.zip" "$HOME/opi-032-final" \
  "$HOME/opi-inputs/ap6256" "$HOME/opi-inputs/opiarch-touch-16620061295.zip"
(cd "$HOME/opi-032-final" && sha256sum -c SHA256SUMS)
```

ZIP по installer/engineering-refresh-inputs.json и release/alpha-final-candidate-pins.json.
Последние две строки относятся к проверочным материалам замены пакетов.

```text
Base 16619632469 74364d4faea39fe56195972bcddd8760cacf51cec52a59eadfa34440178f71cd
Touch 16620061295 66c371b01de3f1adcf5d860f4f4352f17c1a35b65129bce39bdc9c24cee21a67
stage-inputs 16776056793 e42896f2724854469cacb9729938b6ff272369218256ddc1fd4a0299b9b9a7ff
review 16789095310 c0549af57588ea331e0fd4237e315776da992ecc6fa22d01d7b83971dc3241ea
libraw 16786365078 c534dbfff0b4abd3882fec914bb341060e9b7358ddc46351ee2fd95b883f70c0
ghostscript 16785112136 91789fbe7adf570097317d2bea78a5422d22c0dc19a68ea138a7bfade3eb5946
ijs 16785021481 1ea2ce76ac3e0a1159a4a7eefaf7c7ce973ebd625d4d5a97402d994f44c54069
gsfonts 16784737111 5fc7d542e65e98eab052dc45facd2c49a0bbf1285ab7ee6db745d033792104ef
newt 16799208047 07854fd09bd010ef64fcefa0ab3984afbe06321a163df98dd202beae6f9f5afb
touch 16804177128 a6d07d9bce8935d6279d669eeb026d98276ccd29352281b29ed83fe6bf083f89
base 16802239357 3f5773ef1f8d24872a2a427950b84855ba318670a85ce49c08e09732c4f99541
```
