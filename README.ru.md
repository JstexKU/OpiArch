<div align="center">

# 🍊 OpiArch

**Независимая система на основе Arch Linux ARM для Orange Pi**

[![Лицензия](https://img.shields.io/badge/license-GPL--3.0--only-blue)](LICENSE)
[![Плата](https://img.shields.io/badge/target-Orange%20Pi%203B%20v2.1-orange)](boards/orangepi-3b/README.md)
[![Архитектура](https://img.shields.io/badge/architecture-AArch64-lightgrey)](docs/architecture.md)
[![Релиз](https://img.shields.io/badge/release-v0.1.0--alpha.1%20planned-orange)](ROADMAP.ru.md)

[![Проверки репозитория](https://github.com/JstexKU/OpiArch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/ci.yml)
[![Ядро ARM64](https://github.com/JstexKU/OpiArch/actions/workflows/kernel-arm64.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/kernel-arm64.yml)
[![Графический слой](https://github.com/JstexKU/OpiArch/actions/workflows/desktop-layer.yml/badge.svg?branch=main)](https://github.com/JstexKU/OpiArch/actions/workflows/desktop-layer.yml)

[English](README.md) | **Русский**

[План разработки](ROADMAP.ru.md) · [Архитектура](docs/architecture.md) · [Сборки](https://github.com/JstexKU/OpiArch/actions) · [Ошибки и предложения](https://github.com/JstexKU/OpiArch/issues)

</div>

---

## Что такое OpiArch?

OpiArch — независимый проект на базе Arch Linux ARM для одноплатных компьютеров Orange Pi. Цель проекта — объединить гибкость rolling-release Linux, поддержку конкретной платы, удобную первоначальную настройку и выбор между лёгкой консольной системой и графическим окружением для сенсорных экранов.

Первая целевая плата — **Orange Pi 3B v2.1** на Rockchip RK3566 (64-битная архитектура ARM). Рабочая эталонная система загружается непосредственно с NVMe через существующий SPI U-Boot и исправленное ядро Linux. Независимая чистая установка ещё разрабатывается; работа эталонной системы не означает подтверждённую поддержку любых устройств и накопителей.

> [!IMPORTANT]
> OpiArch находится в разработке. Публичного установочного релиза пока нет. Архивы rootfs, пакеты и образы-кандидаты CI предназначены для разработки, а не для использования в качестве проверенного релиза. Не перезаписывайте рабочий диск и не прошивайте SPI этими кандидатами.

## Две редакции — одна основа

| | **OpiArch Base** | **OpiArch Touch** |
| --- | --- | --- |
| Окружение по умолчанию | Минимальная CLI | Phosh (целевое окружение после настройки) |
| Назначение | Сервер без монитора, разработка, администрирование | Сенсорный экран, планшетный интерфейс, повседневное использование |
| Ядро и загрузочные инструменты | Общие пакеты OpiArch | Те же, что в Base |
| Сеть | Ethernet, Wi-Fi, SSH, инструменты Bluetooth | Те же, что в Base |
| Графика и ввод | Опционально | Phosh/Phoc, Mesa, Squeekboard |
| Звук | Дополнительная группа пакетов | PipeWire, WirePlumber, ALSA |
| Настройка | CLI/TUI | CLI/TUI и разрабатываемый GUI GTK4/Libadwaita |

Другие графические окружения доступны в экспериментальном механизме выбора профилей. Plasma, GNOME и Xfce прошли нативную установку ARM64 и проверку активации дисплейного менеджера без запуска сессии (CI 48101260788); физические сессии ещё не приняты. Server выбирает CLI, Tablet — Phosh, Desktop — Xfce. Plasma и GNOME остаются явно выбираемыми профилями без отдельных образов. Touch содержит GNOME Shell/session как обязательные зависимости Phosh; пункт сессии GNOME уже может присутствовать, но профиль по умолчанию — Phosh. Plasma не предустановлена. Base остаётся CLI.

**Кандидат физической приёмки:** Base и Touch FIX-02 прошли нативные проверки образов (CI 48188568976); мастер FIX-03 на dialog прошёл регрессии frontend (CI 48189338179). Объединённый кандидат использует эти образы без пересборки ядра. Повторная физическая проверка и перенос ещё не выполнены. См. [FIX-02](docs/fix02.ru.md) и [FIX-03](docs/fix03.ru.md).


## Возможности и состояние разработки

| Компонент | Состояние |
| --- | --- |
| Linux 7.3.8 с исправлением Rockchip PCIe | Нативная сборка ARM64 и проверки установки Pacman пройдены |
| Резервное штатное ядро и отдельный initramfs | Проверены в контейнере |
| U-Boot 2026.01 для платы | Образы-кандидаты SPI и SD/eMMC собраны; жизненный цикл пакета проверен |
| Резервное копирование и подготовка обновления загрузчика | Реализованы; реальная прошивка и восстановление пока заблокированы |
| Общая система Base rootfs | Успешно собрана |
| Ограниченный SSH при первом запуске и создание администратора | Реальный SSH/sudo проверен в изолированном ARM64-контейнере |
| Phosh Touch rootfs | Графические пакеты, клавиатура и звук установлены и проверены |
| Переключение окружений и Control Center | Выбор при первом запуске, диагностика, пресет Xfce и проверки всех пяти профилей приняты |
| SD-установщик и миграция на NVMe/eMMC | Компактные microSD 5/8 ГиБ и расширение прошли CI; занято Base 2,03 ГиБ / Touch 3,54 ГиБ с boot; полный офлайн-перенос на loop-образы прошёл; утилита переноса и пересоздание initramfs приняты; реальная запись ожидает приёмки |
| Подписанный репозиторий пакетов OpiArch | Подписание, нативное обновление Pacman и все негативные проверки подписей прошли (CI 48114966789); продвижение подписанных снимков testing/stable и локальный HTTPS прошли (CI 48116040614); план GitHub Releases с закреплёнными версиями и подпись образов приняты (CI 48117066544); публичный репозиторий не включён |
| Чистая установка, обновление и восстановление на плате | Обязательные этапы перед релизом |

### Система и накопители

- Arch Linux ARM с Pacman и systemd; нативная сборка AArch64.
- Исправленное ядро для платы рядом со штатным ядром, отдельные загрузочные файлы и initramfs.
- Btrfs в качестве целевой корневой файловой системы с подтомами для системы, домашнего каталога, журналов, кэша и снимков.
- Конфигурация-кандидат ZRAM: 50% оперативной памяти, сжатие lzo-rle.
- NetworkManager, OpenSSH, rsync, средства Wi-Fi и Bluetooth в обеих редакциях.
- Подключаемые профили дисплеев: специфические EDID и масштабирование не должны применяться глобально.

### Первоначальная настройка и управление

- Уникальные SSH-ключи и идентификатор машины, создаваемые на устройстве.
- Ограниченная временная настройка под root на явно подготовленных устройствах; по умолчанию — локальная консоль.
- Создание администратора, запрет SSH-входа root, настройка имени устройства, языка, часового пояса и клавиатуры.
- Дополнительные группы пакетов: звук, консольные утилиты, разработка, браузер, мультимедиа, офис и сенсорные утилиты.
- Общий механизм настройки с CLI/TUI и адаптивным графическим интерфейсом без запуска от root.
- Явная авторизация привилегированных операций; никакой автоматической прошивки загрузчика.

Жизненный цикл первоначального SSH-доступа и пакетные слои окружений прошли проверки. Выбор профиля при первом запуске и переключение CLI/Phosh проверены в контейнере; загрузку systemd, применение настроек и реальный графический вход ещё предстоит принять.

## Целевое оборудование

| Параметр | Первая цель / предполагаемая конфигурация |
| --- | --- |
| Плата | Orange Pi 3B v2.1 |
| SoC | Rockchip RK3566 |
| Архитектура | AArch64 |
| Загрузчик | U-Boot для платы; кандидаты SPI и SD/eMMC |
| Накопители | microSD, NVMe и eMMC (требуется проверка каждого варианта) |
| Загрузка | FAT-раздел, extlinux, ядро, DTB, initramfs |
| Корневая файловая система | Btrfs |
| Графика | Целевая Mesa/Panfrost; требуется физическая приёмка |
| Сенсорный экран | Опциональные профили конкретного оборудования |

Другие ревизии Orange Pi 3B и другие модели плат не заявлены как поддерживаемые в первой Alpha.

## Планируемый процесс установки

Установщик релиза разрабатывается по принципу SD-first:

1. Проверить и записать соответствующий подписанный образ Base или Touch на microSD.
2. Загрузить систему, создать администратора, настроить язык и сеть.
3. Выбрать окружение и дополнительные группы пакетов.
4. Проверить существующий загрузчик; обновить только при необходимости, явном разрешении и проверенном восстановлении.
5. Остаться на microSD либо перенести настроенную систему на проверенный NVMe/eMMC.
6. Проверить фактический носитель загрузки и сохранить microSD для восстановления.

[Подробная инструкция по установке (Linux и Windows)](docs/installation.ru.md) описывает текущие тестовые SD-образы, первый запуск и подготовку переноса. Запись на реальные целевые накопители пока заблокирована; выше приведён планируемый финальный сценарий. Подробнее: [проектирование установщика](installer/README.md) и [требования восстановления загрузчика](bootloader/README.md).

## Сборки для разработки

| Артефакт | Проверенный CI | Кандидат |
| --- | --- | --- |
| Ядро и вспомогательный hook | [Проверки установки](https://github.com/JstexKU/OpiArch/actions/runs/48078796647) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48078796647/artifacts/16176655793) |
| Пакет U-Boot | [Проверки Pacman](https://github.com/JstexKU/OpiArch/actions/runs/48083793919) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48083793919/artifacts/16179375482) |
| Base rootfs | [Base CI](https://github.com/JstexKU/OpiArch/actions/runs/48091749810) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48091749810/artifacts/16182861797) |
| Touch rootfs | [SSH + Touch CI](https://github.com/JstexKU/OpiArch/actions/runs/48096061401) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48096061401/artifacts/16184156350) |
| Base + слой Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48097867054) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48097867054/artifacts/16183293981) |
| Touch + слой Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48097867054) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48097867054/artifacts/16185215716) |
| Base + профили первого запуска | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48099924051) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48099924051/artifacts/16184817401) |
| Touch + профили первого запуска | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48099924051) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48099924051/artifacts/16185372292) |
| Base + Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48101260889) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48101260889/artifacts/16184019627) |
| Touch + Control Center | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48101260889) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48101260889/artifacts/16184879619) |
| Base + Xfce preset | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48102586058) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48102586058/artifacts/16186782318) |
| Touch + Xfce preset | [Desktop CI](https://github.com/JstexKU/OpiArch/actions/runs/48102586058) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48102586058/artifacts/16185649297) |
| Base microSD кандидат | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48104693424) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48104693424/artifacts/16185569386) |
| Touch microSD кандидат | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48104693424) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48104693424/artifacts/16187898029) |
| Touch + утилиты накопителей | [Storage CI](https://github.com/JstexKU/OpiArch/actions/runs/48106438176) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48106438176/artifacts/16187787943) |
| Base microSD (5 GiB) | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48108903343) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16190371012) |
| Touch microSD (8 GiB) | [SD CI](https://github.com/JstexKU/OpiArch/actions/runs/48108903343) | [Артефакт](https://github.com/JstexKU/OpiArch/actions/runs/48108903343/artifacts/16188958077) |

Артефакты GitHub Actions имеют ограниченный срок хранения; для скачивания может понадобиться вход в GitHub. Таблица фиксирует проверенные этапы разработки, а не релизы или гарантированно последние ночные сборки. Новые результаты интеграции доступны в [списке запусков CI](https://github.com/JstexKU/OpiArch/actions). Публичные релизы появятся в разделе [Releases](https://github.com/JstexKU/OpiArch/releases) после выполнения всех требований приёмки.

## Структура проекта

| Каталог | Назначение |
| --- | --- |
| [kernel/](kernel/) | Рецепт ядра, конфигурация, upstream-исправление PCIe |
| [bootloader/](bootloader/) | U-Boot для платы и утилита загрузки/восстановления |
| [packaging/](packaging/) | Пакеты Pacman и вспомогательные hooks |
| [profiles/](profiles/) | Состав пакетов Base и Touch |
| [config/](config/) | Первоначальная настройка и общее конфигурационное ядро |
| [desktop/](desktop/) | Профили окружений, графический вход и Control Center |
| [overlays/](overlays/) | Шаблоны системной конфигурации |
| [installer/](installer/) | Проектирование SD-first установки и миграции |
| [scripts/](scripts/) · [tests/](tests/) | Автоматизация сборки и проверок |
| [docs/](docs/) | Архитектура, жизненный цикл, лицензии и интеграция |

## Путь к первой Alpha

**Цель: v0.1.0-alpha.1**

Первая публичная Alpha должна представлять собой пригодную для использования установку Base/Touch для целевой платы, а не только набор пакетов. Все этапы OPI, результаты приёмки и оставшиеся задачи перечислены в [русском ROADMAP](ROADMAP.ru.md) и [английском ROADMAP](ROADMAP.md).

## Участие и поддержка проекта

Приветствуются сообщения об ошибках, результаты тестов оборудования и вклад в разработку. Используйте [Issues](https://github.com/JstexKU/OpiArch/issues) и указывайте ревизию платы, тип накопителя, версии и шаги воспроизведения. Удаляйте пароли, закрытые ключи и личные данные из журналов. Перед внесением изменений ознакомьтесь с [правилами разработки](AGENTS.md) и [рекомендациями по безопасности](SECURITY.md).

Поддержать проект можно тестированием, обратной связью и участием в разработке. Ссылка для денежных пожертвований пока не настроена.

## Лицензия и независимость

Собственный код и документация OpiArch распространяются по лицензии [GPL-3.0-only](LICENSE). Linux, U-Boot, пакеты Arch Linux ARM и другие сторонние компоненты сохраняют свои лицензии. Подробнее в [документации о лицензировании](docs/licensing.md).

OpiArch — независимый проект, не являющийся официальным дистрибутивом Arch Linux ARM или Orange Pi.

---

<div align="center">

**🍊 OpiArch — Arch Linux ARM для Orange Pi**

[К началу страницы](#-opiarch) · [English](README.md)

</div>

Аудит безопасности, приватности и лицензирования перед Alpha: [состояние OPI-009 и доказательства](security/README.md). CI аудита 48120209207 принял оба образа (215/611 пакетов). [Разбор кандидатов](docs/alpha-security-review.md): 7/15 уникальных групп CVE, предварительный анализ применимости и лицензий; точные исправления ARM, новые CVE, соответствующие исходники и права на firmware/кодеки остаются открытыми. Публичный релиз заблокирован до аудита и физической приёмки.

Продолжение OPI-009: подготовлены [комплект проверки исходников/лицензий](release/license-review/README.md) и [задание независимого ревью Codex](docs/codex-alpha-review.md). Проверка точных исправлений ARM и права распространения ещё открыты; CI собирает только доказательства, без пересборки образов.

**OPI-010: начата подготовка закрытых испытаний на плате.** [Практический план на запасной SD](docs/physical-acceptance.ru.md), сначала Touch. Используем принятые образы, результаты аудита сохранены, без повторных расширенных проверок. На первом Touch подтверждены SD-загрузка, SSH, GNOME/Phosh; ZRAM и сканирование Wi-Fi/инициализация Bluetooth заработали после локальных исправлений. OPI-010-FIX-01/RC-02: программная приёмка и новые Base/Touch прошли [CI 48160266339](https://github.com/JstexKU/OpiArch/actions/runs/48160266339). OPI-010-UX-01: двуязычный адаптивный центр управления и отдельная авторизованная установка пакетов реализованы в исходниках; проверка UX-образов и физическая приёмка ожидаются. Публичный релиз остаётся заблокирован до решения реальных вопросов безопасности, исходников/прав распространения и восстановления.

### FIX-04 — единый конфигуратор

Интерфейс EN/RU, исправление Linux VT и интеграция утилит в `sudo opiarch-config`; обновление без записи SD. CI и физическая приёмка нового интерфейса ожидаются. [Инструкция](docs/fix04.ru.md).
