#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Unprivileged, bilingual GTK4/Libadwaita control center."""
from datetime import datetime
import json
import os
import re
import locale
from pathlib import Path
import sys
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gtk, Gio, GLib, GObject, Pango

PROFILES = ["cli", "phosh", "plasma", "gnome", "xfce"]
BACKEND = "/usr/bin/opiarch-desktop"
MANAGEMENT = "/usr/bin/opiarchctl"
# Complete EN/RU catalog; technical names and package identifiers stay intact.
RU = {
    "Full OpiArch installation on NVMe/eMMC": "Полная установка OpiArch на NVMe/eMMC",
    "Use OpiArch from microSD": "Использовать OpiArch с microSD",
    "No changes to SPI or internal storage.": "SPI и внутренние накопители останутся без изменений.",
    "Target already partitioned. Check Boot Manager and the migration report. No erase.": "На диске уже есть разделы. Проверьте Boot Manager и отчёт переноса. Стирание отменено.",
    "Restart from microSD and reopen Full installation.": "Перезагрузитесь с microSD и повторно откройте полную установку.",
    "SPI state or release signature unverified. Separate migration remains available.": "Состояние SPI или подпись выпуска не подтверждены. Доступен отдельный перенос.",
    "Back up and install SPI first. Connect OPIARCH_LEDGER. After reboot reopen Full installation. Disk erase requires separate confirmation.": "Подключите OPIARCH_LEDGER для копии и установки SPI. После перезагрузки снова откройте полную установку. Стирание диска подтверждается отдельно.",
    "Verified OpiArch SPI. Skip flashing.": "SPI OpiArch проверен. Прошивка пропускается.",
    "Shut down, remove microSD and power on.": "Выключите плату, извлеките microSD и включите питание.",

    "Install U-Boot in SPI": "Установить U-Boot в SPI",
    "Restore original SPI": "Восстановить исходный SPI",
    "Connect OPIARCH_LEDGER USB. Review the backup and confirm on the local console.":
        "Подключите USB OPIARCH_LEDGER. Проверьте копию и подтвердите операцию на локальной консоли.",
    "Writes enabled": "Запись разрешена",
    "First write qualification enabled": "Первая запись разрешена",
    "First write policy configured": "Политика первой записи настроена",
    "Write policy configured": "Политика записи настроена",
    "Physical write qualified": "Физическая запись проверена",
    "Sysfs": "Путь sysfs",
    "Erasesize": "Размер блока стирания",
    "Offset": "Смещение",
    "File": "Файл",
    "Size": "Размер",
    "Backup": "Резервная копия",
    "Sha256": "SHA256",

    "Export original to mounted backup USB?": "Сохранить оригинал на подключённый USB?",
    "Comparing source snapshot metadata and checksums…": "Сверка метаданных и контрольных сумм снимков…",
    "Checking target identity, mounts and capacity…": "Проверка устройства, точек монтирования и ёмкости цели…",
    "Storage migration failed.": "Перенос системы завершился ошибкой.",
    "Storage migration verified.": "Перенос системы проверен.",
    "Target write started": "Запись на целевой накопитель началась",
    "Diagnostic": "Диагностика", "Failed phase": "Этап сбоя", "Report path": "Путь к отчёту",
    "Change the microSD boot menu?": "Изменить меню загрузки microSD?",
    "Boot Manager": "Управление загрузкой",
    "Boot from microSD": "Загрузиться с microSD",
    "Boot from NVMe via microSD": "Загрузиться с NVMe через microSD",
    "Prepare NVMe boot?": "Подготовить загрузку с NVMe?",
    "Restart now?": "Перезагрузиться сейчас?",
    "Keep the microSD inserted. All sessions will close.": "Оставьте microSD в плате. Все сеансы будут закрыты.",
    "SPI update is optional. Keep a working compatible bootloader. Signed policy and local confirmation required.":
        "Обновление SPI необязательно. Можно оставить рабочий совместимый загрузчик. Нужны подписанная политика и локальное подтверждение.",
    "Check SPI update compatibility": "Проверить совместимость обновления SPI",
    "Check SPI recovery readiness": "Проверить готовность к восстановлению SPI",
    "Board bound": "Копия привязана к плате",
    "Export request": "Экспортировать запрос",

    "Login greeting": "Приветствие при входе", "System default": "Системное значение",
    "My preference": "Мой выбор", "Use system default": "Как в системе",
    "Compact MOTD": "Компактное MOTD", "Expanded MOTD": "Расширенное MOTD",

    "Samples every 4 seconds · last 72 seconds": "Интервал 4 секунды · последние 72 секунды",
    "Source": "Источник", "Output": "Результат", "Medium": "Носитель",
    "Scenario": "Сценарий", "Size gib": "Размер образа, ГиБ", "Boot mib": "Загрузочный раздел, МиБ",
    "Source bytes": "Размер источника", "Source sha256": "SHA256 источника",
    "Root start sector": "Начальный сектор корня", "Boot path": "Цепочка загрузки",
    "Physical write available": "Разрешена физическая запись", "Preserve identity": "Сохранить идентичность системы",
    "Transfer recovery history": "Перенести историю восстановления", "Output sha256": "SHA256 результата",
    "Filesystem": "Файловая система", "Destination": "Назначение",
    "configured": "настроенная", "clean": "чистая", "new-regular-image": "новый файл-образ",
    "spi-uboot": "совместимый U-Boot в SPI", "emmc-user-area": "загрузчик в области данных eMMC",
    "Prepare storage image": "Подготовить образ накопителя",
    "Private installer directory": "Закрытый каталог установщика",
    "Source image filename": "Имя исходного образа",
    "New image filename": "Имя нового образа",
    "Source SHA256": "SHA256 исходного образа",
    "Image size (GiB)": "Размер образа (ГиБ)",
    "Boot size (MiB)": "Размер загрузочного раздела (МиБ)",
    "Configured source": "Настроенная система", "Clean source": "Чистая система",
    "Review image preparation": "Проверить план подготовки образа",
    "Create a new private image from this plan?": "Создать новый частный образ по этому плану?",
    "Image prepared.": "Образ подготовлен.",
    "View last installation report": "Последний отчёт установки",
    "Export installation report": "Экспортировать отчёт установки",
    "Migrate installed system to NVMe or eMMC": "Перенести установленную систему на NVMe или eMMC",
    "Review storage migration": "Проверить план переноса",
    "No eligible NVMe or eMMC target was found.": "Подходящий NVMe или eMMC не обнаружен.",
    "Review the target. Its contents will be erased after approval.": "Проверьте цель. После подтверждения её содержимое будет удалено.",
    "Physical migration is closed pending independent review and owner approval.": "Физический перенос закрыт до независимого ревью и решения владельца.",
    "Erase this device and migrate the installed system?": "Удалить данные на этом накопителе и перенести установленную систему?",
    "Capturing the microSD source…": "Подготовка согласованного снимка microSD…",
    "Partitioning reviewed target…": "Разметка проверенного накопителя…",
    "NVMe migration verified.": "Результат переноса на NVMe проверен.",
    "View last NVMe migration report": "Последний отчёт переноса на NVMe",
    "The SD menu keeps the original default. Autonomous NVMe boot requires compatible SPI U-Boot.": "Меню microSD сохраняет исходную запись по умолчанию. Для автономной загрузки NVMe нужен совместимый SPI U-Boot.",
    "Checking source image…": "Проверка исходного образа…",
    "Partitioning disposable image…": "Разметка файла-образа…",
    "Creating filesystems…": "Создание файловых систем…",
    "Copying and comparing files…": "Копирование и сверка файлов…",
    "Configuring boot…": "Настройка загрузки…",
    "Verifying destination…": "Проверка результата…",
    "system": "системный", "boot": "загрузочный", "recovery": "восстановление",
    "Minimum / maximum": "Минимум / максимум",
    "B/s": "Б/с", "KiB/s": "КиБ/с", "MiB/s": "МиБ/с", "MHz": "МГц",
    "Configure display": "Настроить дисплей", "Preview display settings": "Проверить настройки дисплея",
    "Keep display settings": "Сохранить настройки дисплея",
    "The previous settings return after 20 seconds unless you keep these changes.": "Если не сохранить изменения, через 20 секунд вернутся прежние настройки.",
    "Main display": "Основной дисплей",
    "Import EDID profile": "Импортировать профиль EDID", "EDID profile saved.": "Профиль EDID сохранён.",
    "Use EDID at startup": "Использовать EDID при загрузке",
    "OK": "ОК",
    "Restart, then remove the startup EDID again to free its unused boot files.": "Перезагрузите систему, затем повторите удаление EDID, чтобы освободить место на загрузочном разделе.",
    "Startup EDID removed.": "Подмена EDID удалена.",
    "Remove startup EDID": "Отменить подмену EDID при загрузке",
    "Apply reviewed startup EDID change?": "Применить проверенное изменение EDID при загрузке?",
    "Restart to use the selected startup EDID.": "Перезапустите устройство, чтобы применить настройку EDID.",
    "Current default": "Текущая запись загрузки", "Next default": "Следующая запись загрузки",
    "Inspect EDID file": "Проверить файл EDID", "Export current EDID": "Экспортировать текущий EDID",
    "Clear touchscreen mapping": "Сбросить привязку тачскрина",
    "Original default": "Исходная запись загрузки",
    "Load state": "Состояние загрузки", "Service state": "Состояние службы", "Startup state": "Автозапуск",
    "loaded": "загружена", "not-found": "не найдена", "static": "статическая",
    "Synchronize hardware clock": "Синхронизировать аппаратные часы",
    "Use synchronized network time to update the hardware clock?": "Записать в аппаратные часы время, полученное по сети?",
    "Hardware clock verified.": "Время аппаратных часов проверено.",
    "Rtc utc": "Время RTC (UTC)", "Rtc drift seconds": "Расхождение RTC, с",
    "Last network clock": "Последнее время, полученное по сети",
    "Ap6256 firmware": "Файлы прошивок AP6256",
    "missing": "отсутствует", "damaged": "повреждён", "verified": "проверен",
    "Protect": "Защитить", "Remove protection": "Снять защиту",
    "This snapshot is used by recovery.": "Этот снимок используется для восстановления.",
    "Remove protection before deleting.": "Перед удалением снимите защиту.",
    "Active root": "Активный корень",
    "Recovery history": "История восстановления", "Default": "Запись по умолчанию",
    "Refresh recovery boot details": "Обновить сведения о загрузке восстановления",
    "Boot recovery on next restart": "Загрузить восстановленную систему при перезапуске",
    "Confirm recovered system": "Подтвердить работу восстановленной системы",
    "Boot original system on next restart": "Загрузить исходную систему при перезапуске",
    "Finish recovery": "Завершить восстановление",
    "Cancel prepared recovery": "Отменить подготовленное восстановление",
    "Apply this recovery action?": "Применить это действие восстановления?",
    "Recovery action completed.": "Действие восстановления выполнено.",
    "Restart to use the selected boot entry.": "Перезапустите устройство, чтобы использовать выбранную запись загрузки.",
    "scheduled": "Запланировано", "preparing": "Подготавливается", "prepared": "Подготовлено",
    "awaiting_boot": "Ожидает загрузки", "booted": "Загружено", "confirmed": "Подтверждено",
    "returning": "Возврат в исходную систему", "completed": "Завершено", "cancelled": "Отменено",
    "Used": "Занято", "Uptime": "Время работы", "Days": "дн.",
    "Network adapters": "Сетевые адаптеры", "Loopback": "Петлевой интерфейс",
    "Ip addresses": "IP-адреса", "Driver": "Драйвер",
    "Not checked yet": "Проверка ещё не выполнялась",
    "No updates available": "Обновлений нет", "Last failed check": "Последняя неудачная проверка",
    "Open desktop display settings": "Открыть настройки дисплея",
    "Current mode": "Текущий режим", "Available modes": "Доступные режимы",
    "Scale": "Масштаб", "Orientation": "Ориентация",
    "Normal": "Обычная", "Rotated right": "Поворот вправо",
    "Rotated left": "Поворот влево", "Upside down": "Перевёрнутая",
    "Mirrored": "Зеркальная", "Mirrored and rotated": "Зеркальная с поворотом",
    "Disks and partitions": "Диски и разделы", "Mounted subvolumes": "Смонтированные подтома",
    "Copy report": "Копировать отчёт", "Copy system information": "Копировать сведения о системе",
    "Report copied.": "Отчёт скопирован.", "Last successful check": "Последняя успешная проверка",
    "Review again to update.": "Перед установкой повторите проверку.",
    "Snapshot": "Снимок", "Clock": "Часы", "System time": "Системное время",
    "Rtc detected": "RTC обнаружен", "Rtc time": "Время RTC", "Rtc local": "RTC хранит местное время",
    "Ntp enabled": "NTP включён", "Ntp synchronized": "Время синхронизировано с NTP",
    "Saved clock": "Сохранённое время", "New login": "После нового входа",
    "New console or reboot": "В новой консоли или после перезагрузки",
    "Manual": "Ручной", "Periodic": "Периодический",
    "Before update": "Перед обновлением", "Before packages": "Перед установкой пакетов",
    "Before desktop": "Перед сменой окружения", "System build": "Сборка системы",
    "Boot bytes": "Копия загрузочных файлов", "Active governors": "Активные регуляторы частоты",
    "Configured profile": "Выбранный профиль", "Text scale": "Масштаб текста", "Cursor size": "Размер курсора",
    "License for OpiArch components": "Лицензия компонентов OpiArch",
    "OpiArch Control Center": "Центр управления OpiArch",
    "Environment": "Окружение", "System": "Система", "Refresh": "Обновить",
    "Choose desktop": "Рабочее окружение", "CLI (console)": "CLI (консоль)",
    "Phosh (touch)": "Phosh (сенсорный)", "Plasma (optional)": "Plasma (доп.)",
    "GNOME (optional)": "GNOME (доп.)", "Xfce (desktop)": "Xfce (рабочий стол)",
    "Quick presets": "Быстрые профили", "Server": "Сервер", "Tablet": "Планшет",
    "Desktop": "Рабочий стол", "Optional packages": "Дополнительные пакеты",
    "Sound": "Звук", "Console tools": "Консольные утилиты",
    "Development": "Разработка", "Web browser": "Браузер",
    "Multimedia": "Мультимедиа", "Office": "Офис", "Touch input": "Сенсорный ввод",
    "Preview plan": "Проверить состав", "Apply selection": "Применить выбор",
    "Changes take effect on next reboot.": "Изменения вступят в силу после перезагрузки.",
    "Graphical profiles are experimental.": "Графические профили экспериментальные.",
    "Profile: {profile}": "Профиль: {profile}", "Packages: {packages}": "Пакеты: {packages}",
    "Missing packages: {packages}": "Не хватает пакетов: {packages}",
    "None": "Нет", "Unknown": "Неизвестно", "Not detected": "Не обнаружено",
    "Checking…": "Проверка…", "Working…": "Выполняется…",
    "Apply installed profile?": "Применить установленный профиль?",
    "Only installed packages will be used. Administrator authentication is required.": "Будут использованы только установленные пакеты. Требуется пароль администратора.",
    "Install missing packages?": "Установить недостающие пакеты?",
    "This requires Internet access and a full signed system upgrade. Pacman may update or replace existing packages, including the stock kernel. Default transaction answers will be used. No signature bypass. Proceed only on an approved test system.": "Требуется интернет и полное подписанное обновление системы. Pacman может обновлять или заменять существующие пакеты, включая штатное ядро. Используются ответы транзакции по умолчанию. Проверка подписей не отключается. Продолжайте только на разрешённой тестовой системе.",
    "The current session and SSH are not deliberately stopped. Save your work first.": "Текущая сессия и SSH намеренно не останавливаются. Сначала сохраните работу.",
    "Cancel": "Отмена", "Apply": "Применить", "Install and apply": "Установить и применить",
    "Profile applied. Reboot when ready.": "Профиль применён. Перезагрузитесь, когда будете готовы.",
    "Authorization cancelled or denied.": "Авторизация отменена или отклонена.",
    "Operation failed. Check the details below.": "Операция не выполнена. Проверьте подробности ниже.",
    "Could not read system information.": "Не удалось получить сведения о системе.",
    "Could not load configuration.": "Не удалось загрузить конфигурацию.",
    "Another operation may be running. Retry after it completes.": "Возможно, выполняется другая операция. Повторите после её завершения.",
    "At least 2 GiB of free space is required for installation.": "Для установки требуется не менее 2 ГиБ свободного места.",
    "Complete first-boot setup before changing profiles.": "Завершите первоначальную настройку перед сменой профилей.",
    "Package transaction failed. Check network, signatures, space and package-manager logs; do not bypass signatures.": "Ошибка транзакции пакетов. Проверьте сеть, подписи, место и журнал менеджера пакетов; не отключайте проверку подписей.",
    "Details": "Подробности", "Desktop profile": "Графический профиль", "Kernel": "Ядро",
    "Architecture": "Архитектура", "Hostname": "Имя компьютера", "RAM": "ОЗУ", "Board": "Плата",
    "Storage and performance": "Накопитель и производительность", "Root filesystem": "Корневая ФС",
    "Free storage": "Свободное место", "CPU governor": "Регулятор частоты CPU",
    "Network and services": "Сеть и службы", "up": "подключено", "down": "отключено",
    "enabled": "включена", "disabled": "выключена", "active": "активна",
    "inactive": "неактивна", "failed": "ошибка", "GiB": "ГиБ", "MiB": "МиБ",
    "Refresh system information": "Обновить сведения о системе",
    "GPU and video diagnostics": "Диагностика GPU и видео",
    "Wi-Fi networks": "Сети Wi-Fi", "Scan again": "Искать снова", "Hidden network": "Скрытая сеть",
    "Wi-Fi name": "Имя Wi-Fi", "Wi-Fi password": "Пароль Wi-Fi", "Connect": "Подключить",
    "Network connection may change. Continue?": "Текущее подключение может измениться. Продолжить?",
    "NetworkManager denied authorization.": "NetworkManager отказал в авторизации.",
    "NetworkManager could not complete the request.": "NetworkManager не выполнил запрос.",
    "NetworkManager is unavailable.": "NetworkManager недоступен.",
    "No Wi-Fi adapter is available.": "Адаптер Wi-Fi недоступен.",
    "Unsupported Wi-Fi security in this dialog. Use the connection editor.": "Этот тип защиты доступен в редакторе подключений.",
    "Check the network name and password.": "Проверьте имя сети и пароль.",
    "Network request accepted. Refresh status to check the connection.": "Запрос принят. Обновите состояние, чтобы проверить подключение.",
    "Saved Wi-Fi and Ethernet settings": "Сохранённые сети Wi-Fi и настройки Ethernet",
    "Saved connections": "Сохранённые подключения", "Disconnect": "Отключить", "Open": "Открытая",
    "Touchscreen mapping": "Привязка тачскрина", "Graphics and media diagnostics": "Диагностика графики и мультимедиа",
    "Apply touchscreen mapping?": "Применить привязку тачскрина?",
    "Select touchscreen and display": "Выберите тачскрин и дисплей",
    "Sections": "Разделы", "Search settings": "Поиск настроек", "Capabilities": "Возможности",
    "Unavailable": "Недоступно", "Available": "Доступно", "Cpu usage percent": "Загрузка CPU, %",
    "Preview redacted report": "Предпросмотр отчёта без персональных данных",
    "Save report as JSON": "Сохранить отчёт в JSON", "Save report as text": "Сохранить отчёт в TXT",
    "Report saved.": "Отчёт сохранён.", "Select a local file": "Выберите локальный файл",
    "Search configured firmware repositories": "Искать прошивки в подключённых репозиториях",
    "No verified compatible repository package": "Нет пакета из репозитория с подтверждённой совместимостью",
    "eMMC uses its user-area bootloader. The original microSD is preserved.": "eMMC использует загрузчик в пользовательской области. Исходная microSD сохраняется.",
    "Apply OpiArch Violet": "Применить OpiArch Violet", "Restore previous appearance": "Вернуть прежнее оформление",
    "Back up SPI": "Создать копию SPI", "Review SPI candidate": "Проверить кандидат для SPI",
    "Read SPI into a private verified backup?": "Сохранить проверенную резервную копию SPI в закрытом каталоге?",
    "Review signed firmware from repository": "Проверить подписанный пакет прошивки из репозитория",
    "Current wallpaper": "Текущие обои",
    "Import wallpaper…": "Импортировать обои…",
    "Image source commit": "Исходный коммит образа",
    "Installed update source commit": "Коммит установленного обновления",
    "Installed version": "Установленная версия",
    "Installed Management package": "Установленный пакет Management",
    "Package signatures and board compatibility are checked during review.":
        "Подписи пакетов и совместимость с платой проверяются при просмотре плана.",
    "Wallpaper gallery": "Галерея обоев", "Preview unavailable": "Предпросмотр недоступен",
    "Local time": "Местное время", "UTC time": "Время UTC",
    "Select wallpaper": "Выберите обои", "Custom wallpaper…": "Пользовательские обои…",
    "Set wallpaper": "Установить обои", "Enable login greeting": "Включить приветствие",
    "Disable login greeting": "Отключить приветствие", "Apply appearance setting?": "Применить настройку оформления?",
    "Abstract": "Абстракция",
    "Sea": "Море",
    "Beach": "Пляж",
    "Mountains": "Горы",
    "Forest": "Лес",
    "Forest and Mountains": "Лес и горы",
    "Desert": "Пустыня",
    "Space": "Космос",
    "Lake": "Озеро",
    "Sunset": "Закат",
    "Sunset on Water": "Закат на воде",
    "Anime Girl": "Аниме-девочка",
    "Setting applied.": "Настройка применена.", "Desktop Dark": "Тёмные обои",
    "Desktop Light": "Светлые обои", "Touch Portrait": "Портретные обои",
    "Touch Landscape": "Альбомные обои", "State": "Состояние", "Version": "Версия",
    "Release channel": "Канал выпусков", "Root mount": "Корневая ФС",
    "Boot mount": "Загрузочный раздел", "Devices": "Устройства", "Interfaces": "Интерфейсы",
    "Addresses": "Адреса", "Nameservers": "DNS-серверы", "Routes v4": "Маршруты IPv4",
    "Routes v6": "Маршруты IPv6", "Services": "Службы", "Network manager devices": "Устройства NetworkManager",
    "Kernel": "Ядро", "Running kernel": "Запущенное ядро", "Architecture": "Архитектура",
    "Packages": "Пакеты", "Repositories": "Репозитории", "Channels": "Каналы",
    "Transaction pending": "Выполняется транзакция", "Load average": "Средняя нагрузка",
    "Cpu frequency khz": "Частота CPU, кГц", "Thermal": "Температуры", "Gpu drivers": "Драйверы GPU",
    "Governors": "Регуляторы CPU", "Memory bytes": "Память, байт", "Power watts": "Мощность, Вт",
    "Snapshot mount": "Раздел снимков", "Snapshots": "Снимки", "Subvolumes": "Подтома",
    "Migration": "Перенос системы", "Recovery": "Восстановление", "Tools": "Инструменты",
    "Board compatible": "Совместимость платы", "Local spi image": "Локальный образ SPI",
    "Spi gates": "Гейты SPI", "Installed uboot package": "Установленный пакет U-Boot",
    "Running uboot": "Загрузчик при запуске", "Backup directory count": "Каталоги резервных копий",
    "Locale": "Локаль", "Timezone": "Часовой пояс", "Console": "Консоль",
    "Git commit": "Коммит Git", "Stage": "Стадия", "Backend version": "Версия backend",
    "Api version": "Версия API", "Branding version": "Версия оформления", "Logo status": "Статус логотипа",
    "Repository": "Репозиторий", "Roadmap": "План разработки", "Documentation": "Документация",
    "License": "Лицензия", "Upstream": "Проекты upstream", "True": "Да", "False": "Нет",
    "STALE_PLAN": "Состояние изменилось. Проверьте новый план.",
    "Uptime, seconds": "Время работы, секунды", "Device Tree compatible": "Совместимость Device Tree", "Swap": "Подкачка",
    "OpiArch": "OpiArch", "About OpiArch": "Об OpiArch",
    "Operating system": "Операционная система", "System version": "Версия системы",
    "Branding package": "Пакет оформления", "Installed U-Boot package": "Установленный пакет U-Boot",
    "Running U-Boot": "Загрузчик при запуске", "SPI write access": "Доступ на запись SPI",
    "Allowed": "Разрешён", "Blocked": "Заблокирован",
    "Back": "Назад",
    "Install selected applications": "Установить выбранные приложения",
    "Last checked": "Последняя проверка",
    "Available updates": "Доступные обновления",
    "Download size": "Объём загрузки",
    "System updates": "Обновления системы",
    "Check for updates": "Проверить обновления",
    "OpiArch repository": "Репозиторий OpiArch",
    "No managed repository configured": "Управляемый репозиторий не настроен",
    "Review testing channel": "Проверить канал testing",
    "Review stable channel": "Проверить канал stable",
    "Disable OpiArch repository": "Отключить репозиторий OpiArch",
    "Apply repository configuration?": "Применить настройки репозитория?",
    "Only the OpiArch repository configuration will change. Packages are unchanged.": "Будут изменены только настройки репозитория OpiArch. Установленные пакеты сохранятся.",
    "Update notifications": "Уведомления об обновлениях",
    "Review": "Просмотреть", "Disabled": "Отключено",
    "Control Center": "Центр управления", "Arch Linux ARM": "Arch Linux ARM",
    "Daily": "Ежедневно",
    "Weekly": "Еженедельно",
    "Desktop packages": "Пакеты рабочего окружения",
    "Firmware packages": "Пакеты firmware",
    "Bootloader packages": "Пакеты загрузчика",
    "Verified author and database": "Подписант и база проверены",
    "Review and update": "Просмотреть и обновить",
    "Install a full system update?": "Установить полное обновление системы?",
    "All packages in the reviewed update will be processed with signature verification.": "Для всех пакетов в транзакции будут проверены подписи.",
    "Transaction history": "История транзакций",
    "System updated.": "Система обновлена.",
    "Selection applied.": "Выбранные настройки применены.",
    "Restart to activate updated system components.": "Перезагрузите систему для активации обновлённых компонентов.",
    "The selected environment will be active at the next boot.": "Выбранное окружение запустится при следующей загрузке.",
    "Display and touch input": "Дисплей и сенсорный ввод",
    "Release name": "Название выпуска",
    "Current mapping": "Текущая привязка",
    "Changes": "Изменения",
    "No packaged changelog is available.": "В установленном пакете нет списка изменений.",
    "Estimated download: {size}": "Предполагаемый объём загрузки: {size}",
    "{installed} installed · {missing} missing": "Установлено {installed} · отсутствует {missing}",
    "Installed packages": "Установленные пакеты",
    "Refreshing repository metadata…": "Обновляются данные репозиториев…",
    "Downloading packages…": "Загружаются пакеты…",
    "Checking signing keys…": "Проверяются ключи подписей…",
    "Checking package signatures…": "Проверяются подписи пакетов…",
    "Installing packages…": "Устанавливаются пакеты…",
    "Running transaction hooks…": "Выполняются обработчики транзакции…",
    "Configuring desktop…": "Настраивается рабочее окружение…",
    "About": "О системе",
    "Activation": "Активация",
    "Affected": "Затрагиваемые компоненты",
    "Appearance": "Персонализация",
    "Authorization": "Авторизация",
    "Band": "Диапазон",
    "Bootloader": "Загрузчик",
    "Btrfs subvolumes": "Подтома Btrfs",
    "Build id": "Идентификатор сборки",
    "Changed": "Изменено",
    "Changelog": "Список изменений",
    "Check updates": "Проверка обновлений",
    "Checked at": "Время проверки",
    "Children": "Дочерние элементы",
    "Clock": "Системное время",
    "Code": "Код",
    "Codec playback": "Воспроизведение кодеков",
    "Completed": "Завершено",
    "Component versions": "Версии компонентов",
    "Configured": "Настроено",
    "Connection editor": "Редактор подключений",
    "Connector": "Разъём",
    "Console current": "Текущий шрифт консоли",
    "Console font": "Шрифт консоли",
    "Console fonts": "Шрифты консоли",
    "Control center version": "Версия центра управления",
    "Count": "Количество",
    "Current": "Текущее",
    "Default siglevel": "Политика подписей по умолчанию",
    "Description": "Описание",
    "Device": "Устройство",
    "Diagnostics": "Диагностика",
    "Documentation ru": "Документация на русском",
    "Download bytes": "Объём загрузки, байт",
    "Driver": "Драйвер",
    "Dt compatible": "Совместимость Device Tree",
    "Fastfetch installed": "Fastfetch установлен",
    "Firmware health": "Состояние микропрограмм",
    "Format": "Формат",
    "Frequency mhz": "Частота, МГц",
    "Greeting": "Приветствие",
    "Groups": "Группы",
    "Gstreamer elements": "Элементы GStreamer",
    "History": "История",
    "Identity": "Идентификатор",
    "Image commit": "Коммит образа",
    "Installed": "Установлено",
    "Interface": "Интерфейс",
    "Kernel controller detected": "Контроллер обнаружен ядром",
    "Kernel device detected": "Устройство обнаружено ядром",
    "Key trust verified": "Доверие к ключу проверено",
    "Keyboard change": "Смена раскладки",
    "Keymap": "Раскладка",
    "Keyring present": "Связка ключей присутствует",
    "Last full upgrade in log": "Последнее полное обновление в журнале",
    "Last review": "Последняя проверка",
    "Local greeting enabled": "Локальное приветствие включено",
    "Locale change": "Смена локали",
    "Logo": "Логотип",
    "Map touch": "Привязка тачскрина",
    "Mapping": "Привязка",
    "Medium": "Носитель",
    "Message": "Сообщение",
    "Migrate": "Перенос",
    "Missing components": "Недостающие компоненты",
    "Module": "Модуль",
    "Module version": "Версия модуля",
    "Modules": "Модули",
    "Name": "Имя",
    "Network": "Сеть",
    "Nm session authorization": "Авторизация сессии NetworkManager",
    "Node": "Узел",
    "Nodes": "Узлы",
    "Ntp enabled": "Синхронизация NTP включена",
    "Ntp synchronized": "Время синхронизировано по NTP",
    "Operation": "Операция",
    "Operations": "Операции",
    "Output": "Вывод",
    "Outputs": "Дисплеи",
    "Package": "Пакет",
    "Path": "Путь",
    "Pending packages": "Доступные обновления",
    "Performance": "Производительность",
    "Persist": "Сохранение",
    "Plan token": "Токен плана",
    "Powered": "Питание включено",
    "Presets": "Профили",
    "Profile": "Профиль",
    "Project": "Проект",
    "Proposed": "Предлагаемое",
    "Reason": "Причина",
    "Redacted": "Обезличено",
    "Reference recovery access qualified": "Доступ к восстановлению проверен на эталоне",
    "Regional": "Региональные настройки",
    "Repo signature levels": "Политика подписей репозиториев",
    "Report": "Отчёт",
    "Requires reboot": "Требуется перезагрузка",
    "Rollback": "Откат",
    "Root free bytes": "Свободно в корневой ФС, байт",
    "Root total bytes": "Размер корневой ФС, байт",
    "Rtc detected": "Аппаратные часы обнаружены",
    "Rtc local": "Аппаратные часы используют местное время",
    "Rtc time": "Время аппаратных часов",
    "Running in recovery": "Запущена среда восстановления",
    "Saved clock": "Последнее сохранённое время",
    "Schema version": "Версия схемы",
    "Search terms": "Поисковые термины",
    "Security": "Защита",
    "Session": "Сессия",
    "Session restart": "Смена сеанса",
    "Set preset": "Выбор предустановки",
    "Setting": "Настройка",
    "Signal": "Сигнал",
    "Speed mbps": "Скорость, Мбит/с",
    "Started": "Начато",
    "Status": "Состояние",
    "Storage": "Накопители",
    "Suggestion": "Предложение",
    "Theme preference": "Предпочтение темы",
    "Touchscreens": "Тачскрины",
    "Updates": "Обновления",
    "Upstream url": "Адрес сайта проекта",
    "Uptime seconds": "Время работы, секунды",
    "Verified": "Проверено",
    "Video": "Видео",
    "Vulkan devices": "Устройства Vulkan",
    "Wallpaper": "Обои",
    "Wallpapers": "Обои",
    "Warnings": "Предупреждения",
    "Wifi": "Wi-Fi",
    "Wireless": "Беспроводной интерфейс",
    "Write spi": "Запись SPI",
    "Written": "Записано",
    "No": "Нет",
    "Yes": "Да",
    "unknown": "неизвестно",
    "next boot": "при следующей загрузке",
    "first-boot settings pending": "ожидается первоначальная настройка",
    "unavailable": "недоступно",
    "available": "доступно",
    "unsupported": "не поддерживается",
    "connected": "подключено",
    "disconnected": "отключено",
    "unmanaged": "вне управления",
    "configuring": "настраивается",
    "activating": "запускается",
    "deactivating": "останавливается",
    "experimental": "экспериментальный",
    "engineering": "инженерная сборка",
    "stable": "стабильный",
    "testing": "тестовый",
    "working mark": "рабочий логотип",
    "enabled-runtime": "включена на время сеанса",
    "static": "подключается другой службой",
    "masked": "заблокирована",
    "no-carrier": "нет сигнала",
    "dormant": "ожидание сигнала",
    "default": "по умолчанию",
    "prefer-dark": "тёмная",
    "prefer-light": "светлая",
    "Label": "Метка",
    "Filesystem": "Файловая система",
    "Fstype": "Тип файловой системы",
    "Source": "Источник",
    "Target": "Точка монтирования",
    "Avail": "Доступное место",
    "Uuid": "UUID",
    "Partuuid": "UUID раздела",
    "Mac": "MAC",
    "Board model": "Модель платы",
    "Bytes": "Байты",
    "Free bytes": "Свободное место, байт",
    "Total bytes": "Размер, байт",
    "Celsius": "Температура, °C",
    "Zone": "Зона",
    "Compression": "Сжатие",
    "Services enabled": "Настройка запуска служб",
    "Services active": "Состояние служб",
    "Network list": "Список сетей",
    "Boot target": "Цель запуска",
    "Memory": "Память",
    "Address": "Адрес",
    "Gateway": "Шлюз",
    "Physical": "Физическое устройство",
    "Ssid": "SSID",
    "Rfkill": "rfkill",
    "Id": "ID",
    "Drm": "DRM",
    "Cpu": "CPU",
    "Mtd": "MTD",
    "Btrfs": "Btrfs",
    "Bluetooth": "Bluetooth",
    "Backup protection": "Защита резервными копиями",
    "Enabled": "Включено",
    "Configure external backup": "Настроить внешнее резервирование",
    "Choose a profile and destination. Provision the private credential file separately.": "Выберите профиль и хранилище. Отдельно подготовьте закрытый файл пароля.",
    "Destination path or SFTP URL": "Каталог назначения или адрес SFTP",
    "Mount point": "Точка монтирования",
    "Mount UUID or network source": "UUID раздела или адрес сетевого ресурса",
    "Private restore directory": "Закрытый каталог восстановления",
    "Custom directories, separated by commas": "Каталоги пользовательского профиля через запятую",
    "External backup configuration": "Настройка внешнего резервирования",
    "Initialize encrypted repository": "Создать зашифрованный репозиторий",
    "Create external backup": "Создать внешнюю копию",
    "List backups": "Список резервных копий",
    "Verify backup repository": "Проверить репозиторий резервных копий",
    "Backup history": "История резервирования",
    "Review retention": "Проверить политику хранения",
    "Last successful backup": "Последняя успешная копия",
    "Last backup error": "Последняя ошибка резервирования",
    "Next backup": "Следующая копия",
    "Backup schedule": "Расписание резервирования",
    "Time in HH:MM": "Время в формате ЧЧ:ММ",
    "Monthly": "Ежемесячно",
    "Copying to the encrypted repository…": "Копирование в зашифрованный репозиторий…",
    "Checking the recorded backup…": "Проверка записанной резервной копии…",
    "Review backup action": "Проверить действие с резервной копией",
    "Inspect or restore backup": "Просмотреть или восстановить копию",
    "Snapshot ID": "Идентификатор копии",
    "Archived file or directory": "Архивный файл или каталог",
    "Use a full snapshot identifier and path from the archive listing.": "Укажите полный идентификатор копии и путь из списка содержимого.",
    "Backup tool or configuration missing": "Требуется инструмент резервирования или настройки",
    "Browse archive": "Просмотреть архив",
    "Restore to a new directory": "Восстановить в новый каталог",
    "Repository may share the source device.": "Репозиторий может находиться на одном накопителе с источником.",
    "System backup": "Системная копия",
    "Home backup": "Копия домашних каталогов",
    "Complete backup": "Полная копия",
    "Custom backup": "Выбранные каталоги",
    "Keep a backup": "Защитить копию",
    "Remove expired backups": "Удалить истёкшие копии",
    "Free backup repository space": "Освободить место в репозитории",
    "Review repository": "Проверить хранилище",
    "System snapshots keep user data separate. Keep an independent backup.": "Системные снимки отделены от пользовательских данных. Храните отдельную резервную копию.",
    "Snapshot name": "Название снимка",
    "Create recovery point": "Создать точку восстановления",
    "Create a read-only system snapshot and save its boot files?": "Создать снимок только для чтения и сохранить его файлы загрузки?",
    "Change snapshot protection": "Изменить защиту снимка",
    "Protected snapshots are kept during automatic cleanup.": "Защищённые снимки сохраняются при автоматической очистке.",
    "Delete selected snapshot": "Удалить выбранный снимок",
    "This will remove the selected recovery point.": "Выбранная точка восстановления будет удалена.",
    "Schedule offline recovery": "Запланировать офлайн-восстановление",
    "Preparing a plan does not change the running system.": "Работающая система при подготовке плана не меняется.",
    "Restart to reload wireless firmware.": "Перезагрузите устройство, чтобы загрузить прошивку.",
    "Apply wireless firmware change?": "Применить изменение беспроводной прошивки?",
    "Select a trusted .pkg.tar.zst with its matching .sig beside it.": "Выберите доверенный .pkg.tar.zst. Его файл .sig должен находиться рядом.",
    "Install or reinstall local firmware": "Установить или переустановить локальную прошивку",
    "Remove managed wireless firmware": "Удалить управляемую беспроводную прошивку",
    "blocked": "Заблокировано", "detected": "Обнаружено",
    "hardware not detected": "Устройство не обнаружено", "firmware mismatch": "Прошивка не совпадает с проверенной",
    "firmware missing": "Прошивка отсутствует", "initialized": "Инициализировано",
    "driver unavailable": "Драйвер недоступен", "initialization unconfirmed": "Инициализация не подтверждена",
    "initialization error": "Ошибка инициализации", "Kernel errors": "Ошибки ядра",
    "Prepare recovery on this device": "Подготовить восстановление на этом устройстве",
    "Prepare alternate root and boot files without switching the default boot entry?": "Подготовить отдельный корневой раздел и загрузочные файлы без переключения записи загрузки по умолчанию?",
    "Cancel scheduled recovery": "Отменить запланированное восстановление",
    "Cancel the request before starting offline recovery.": "Отменить заявку до запуска офлайн-восстановления.",
    "Snapshots": "Снимки",
    "Pending": "Запланировано",
    "Policy": "Политика",
    "Filesystem": "Файловая система",
    "Device statistics": "Счётчики устройств",
    "Read only": "Только чтение",
    "System build": "Сборка системы",
    "Boot bytes": "Объём копии /boot, байт",
    "Transaction": "Транзакция",
    "Title": "Название",
    "Type": "Тип",
    "Created at": "Создано",
    "Protected": "Защищён",
    "Offline only": "Только офлайн",
    "Minimum free mib": "Минимум свободного места, МиБ",
    "Keep automatic": "Хранить автоматических снимков",
    "Before update": "Перед обновлением",
    "Before packages": "Перед установкой приложений",
    "Before desktop": "Перед сменой окружения",
    "Periodic": "Периодически",
    "Root volume": "Корневой подтом",
    "Processor": "Процессор",
    "Memory": "Память",
    "Temperature": "Температура",
    "Frequency": "Частота",
    "Storage activity": "Активность накопителей",
    "Network activity": "Сетевая активность",
    "Performance profiles": "Профили производительности",
    "Custom performance settings": "Ручные настройки производительности",
    "Extended performance diagnostics": "Расширенная диагностика производительности",
    "Benchmark tools": "Инструменты измерений",
    "Nvme temperatures": "Температуры NVMe",
    "Process count": "Число процессов",
    "Short CPU benchmark": "Короткий тест CPU",
    "Screen and power settings": "Экран и питание",
    "High temperature": "Высокая температура",
    "Apply performance settings?": "Применить настройки производительности?",
    "Choose a profile to review before applying.": "Выберите профиль и проверьте параметры перед применением.",
    "New value": "Новое значение",
    "Change one setting and review the plan.": "Измените один параметр и проверьте план.",
    "Use the desktop's native screen and power settings.": "Откройте штатные настройки дисплея и питания.",
    "Idle and lock delay use seconds. Power button accepts interactive or nothing.": "Интервалы бездействия и блокировки задаются в секундах. Для кнопки питания доступны interactive и nothing.",
    "Run a three-second CPU test? Stop it if temperature rises.": "Запустить трёхсекундный тест CPU? Отмените его при росте температуры.",
    "power-saver": "Энергосбережение",
    "balanced": "Сбалансированный",
    "performance": "Производительный",
    "server": "Сервер",
    "custom": "Пользовательский",
    "default": "Штатный",
    "Current frequency": "Текущая частота",
    "Minimum": "Минимум",
    "Maximum": "Максимум",
    "Brightness": "Яркость",
    "Cooling": "Охлаждение",
    "Controls": "Регуляторы",
    "Swappiness": "Swappiness",
    "Pressure": "Давление PSI",
    "Power supplies": "Источники питания",
    "Sleep modes": "Режимы сна",
    "Backlights": "Подсветка",
    "Mode": "Режим",
    "Size mib": "Размер, МиБ",
    "Algorithm": "Алгоритм",
    "Priority": "Приоритет",
    "Warning c": "Предупреждение, °C",
    "Duration seconds": "Длительность, с",
    "Bytes processed": "Обработано байт",
    "Skipped": "Пропущено",
    "Conflicting services": "Управляющие службы",
    "Power button": "Кнопка питания",
    "Idle delay": "Таймер бездействия",
    "Lock delay": "Задержка блокировки",
}
GROUPS = {"sound":"Sound", "console":"Console tools", "development":"Development",
          "browser":"Web browser", "multimedia":"Multimedia", "office":"Office", "touch":"Touch input",
          "hardware":"GPU and video diagnostics", "benchmark":"Benchmark tools"}


def translator(language=None):
    if language is None:
        language = (os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or
                    os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or
                    locale.getlocale()[0] or "en")
    return lambda message: RU.get(message, message) if language.lower().startswith("ru") else message


def error_message(details, tr, status=None):
    if status in (126, 127):
        return tr("Authorization cancelled or denied.")
    if "less than 2 GiB" in details:
        return tr("At least 2 GiB of free space is required for installation.")
    if "first-boot" in details or "administrator and root authorization" in details:
        return tr("Complete first-boot setup before changing profiles.")
    if "Resource temporarily unavailable" in details or "unable to lock database" in details:
        return tr("Another operation may be running. Retry after it completes.")
    if "pacman" in details or "transaction" in details:
        return tr("Package transaction failed. Check network, signatures, space and package-manager logs; do not bypass signatures.")
    return tr("Operation failed. Check the details below.")


class App(Adw.Application):
    def __init__(self, language=None):
        super().__init__(application_id="org.opiarch.ControlCenter")
        self.tr = translator(language)
        self.busy = False
        self.groups = {}
        self.current_profile = "Unknown"
        self.has_management = os.path.isfile(MANAGEMENT)
        self.pages = {}
        self.reading = set()
        self.timer = None
        self.plan_token = None
        self.connect("activate", self.activate_window)

    def label(self, value):
        label = Gtk.Label(label=value, wrap=True, xalign=0, selectable=True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return label

    def page(self, name, title):
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True,
                                    hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=720, tightening_threshold=380)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                       margin_top=12, margin_bottom=18, margin_start=12, margin_end=12)
        clamp.set_child(body)
        scroll.set_child(clamp)
        self.stack.add_titled(scroll, name, title)
        return body

    def row(self, group, title, value):
        row = Adw.ActionRow(title=title, subtitle=str(value), use_markup=False)
        group.add(row)

    def query(self, arguments, callback):
        target = BACKEND
        if self.has_management:
            target = MANAGEMENT
            action = arguments[0]
            args = {"status": ["desktop", "status"], "presets": ["desktop", "presets"],
                    "plan": ["desktop", "plan"], "inventory": ["system", "status"]}
            arguments = ["--json", *args.get(action, [action]), *arguments[1:]]
        try:
            proc = Gio.Subprocess.new([target, *arguments],
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
            if self.has_management:
                stdout = proc.get_stdout_pipe()
                stderr = Gio.DataInputStream.new(proc.get_stderr_pipe())
                progress_labels = {
                    "refresh": "Refreshing repository metadata…", "download": "Downloading packages…",
                    "keyring": "Checking signing keys…", "signatures": "Checking package signatures…",
                    "install": "Installing packages…", "hooks": "Running transaction hooks…",
                    "configure": "Configuring desktop…",
                    "source_capture": "Capturing the microSD source…", "validation": "Checking source image…",
                    "source_verification": "Comparing source snapshot metadata and checksums…",
                    "target_verification": "Checking target identity, mounts and capacity…",
                    "partitioning": ("Partitioning reviewed target…" if "live-apply" in arguments
                                     else "Partitioning disposable image…"),
                    "filesystems": "Creating filesystems…", "copying": "Copying and comparing files…",
                    "boot_configuration": "Configuring boot…", "verification": "Verifying destination…",
                    "backup_copy": "Copying to the encrypted repository…",
                    "backup_verify": "Checking the recorded backup…",
                }
                progress = getattr(self, "operation_progress", None)
                pending = {"finished": False}

                def line_ready(stream, result):
                    try:
                        line, _ = stream.read_line_finish_utf8(result)
                    except GLib.Error:
                        return
                    if line is None:
                        return
                    prefix = "OPIARCH_PROGRESS "
                    if progress and not pending["finished"] and line.startswith(prefix):
                        stage = progress_labels.get(line[len(prefix):])
                        if stage:
                            progress(self.tr(stage))
                    stream.read_line_async(GLib.PRIORITY_DEFAULT, None, line_ready)

                def copied(buffer, result):
                    pending["finished"] = True
                    try:
                        buffer.splice_finish(result)
                        reply = json.loads(buffer.steal_as_bytes().get_data())
                        if not reply["ok"]:
                            error = reply["error"]
                            lang = self.language()
                            detail = error.get("detail", {}).get(lang)
                            report = reply["data"] if "live-apply" in arguments else None
                            data, message = report or None, detail or error["message"][lang]
                        else:
                            data, message = reply["data"], ""
                    except (GLib.Error, ValueError, KeyError, TypeError):
                        data, message = None, self.tr("Could not load configuration.")
                    callback(data, message)
                stderr.read_line_async(GLib.PRIORITY_DEFAULT, None, line_ready)
                buffer = Gio.MemoryOutputStream.new_resizable()
                flags = Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET
                buffer.splice_async(stdout, flags, GLib.PRIORITY_DEFAULT, None, copied)
            else:
                def done(p, result):
                    try:
                        _, out, err = p.communicate_utf8_finish(result)
                        if not p.get_successful():
                            raise ValueError(err or out or self.tr("Could not load configuration."))
                        data = json.loads(out)
                    except (GLib.Error, ValueError) as exc:
                        callback(None, str(exc))
                        return
                    callback(data, "")
                proc.communicate_utf8_async(None, None, done)
        except GLib.Error:
            callback(None, self.tr("Could not load configuration."))

    def activate_window(self, app):
        if self.get_active_window():
            self.get_active_window().present()
            return
        tr = self.tr
        self.window = Adw.ApplicationWindow(application=self, title=tr("OpiArch Control Center"))
        self.window.set_default_size(400, 520)
        self.window.connect("close-request", lambda *_: self.busy)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        title = Adw.WindowTitle(title="OpiArch", subtitle=tr("OpiArch Control Center"))
        header.set_title_widget(title)
        layout.append(header)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        switcher = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER,
                                     margin_top=6, margin_bottom=6)
        if self.has_management:
            self.build_navigation(layout, header)
        else:
            layout.append(switcher)
            layout.append(self.stack)

        env = self.page("environment", tr("Environment"))
        brand = Gtk.Image.new_from_icon_name("opiarch-brand" if Path("/usr/share/opiarch/branding/logo.svg").is_file() else "org.opiarch.ControlCenter")
        brand.set_pixel_size(48)
        env.append(brand)
        env.append(Gtk.Label(label="OpiArch", css_classes=["title-1"]))
        self.choice = Adw.ComboRow(title=tr("Choose desktop"), model=Gtk.StringList.new([
            tr("CLI (console)"), tr("Phosh (touch)"), tr("Plasma (optional)"),
            tr("GNOME (optional)"), tr("Xfce (desktop)")]))
        group = Adw.PreferencesGroup(title=tr("Environment"), description=tr("Graphical profiles are experimental."))
        group.add(self.choice)
        env.append(group)
        self.preset_group = Adw.PreferencesGroup(title=tr("Quick presets"))
        env.append(self.preset_group)
        optional = Adw.PreferencesGroup(title=tr("Optional packages"))
        env.append(optional)
        try:
            manifest = json.loads(Path("/usr/share/opiarch/packages.json").read_text())
            for name in manifest["groups"]:
                row = Adw.SwitchRow(title=tr(GROUPS.get(name, name)))
                optional.add(row)
                self.groups[name] = row
        except (OSError, ValueError, KeyError) as exc:
            self.configuration_error = str(exc)
        else:
            self.configuration_error = ""
        self.summary = self.label("")
        env.append(self.summary)
        self.spinner = Gtk.Spinner()
        env.append(self.spinner)
        self.preview_button = Gtk.Button(label=tr("Preview plan"))
        self.preview_button.connect("clicked", lambda *_: self.plan(False))
        env.append(self.preview_button)
        self.apply_button = Gtk.Button(label=tr("Apply selection"))
        self.apply_button.add_css_class("suggested-action")
        self.apply_button.connect("clicked", lambda *_: self.plan(True))
        env.append(self.apply_button)
        self.apply_groups_button = Gtk.Button(label=tr("Install selected applications"))
        self.apply_groups_button.connect("clicked", lambda *_: self.plan(True, groups_only=True))
        env.append(self.apply_groups_button)
        details = Gtk.Expander(label=tr("Details"))
        self.details = self.label("")
        self.details_expander = details
        details.set_child(self.details)
        env.append(details)
        self.system_body = self.page("system", tr("System"))
        self.refresh_button = Gtk.Button(label=tr("Refresh system information"))
        self.refresh_button.connect("clicked", lambda *_: self.refresh_inventory())
        self.system_body.append(self.refresh_button)
        self.system_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.system_body.append(self.system_info)
        self.window.set_content(layout)
        self.window.present()
        self.set_busy(True)
        self.query(["status"], self.loaded_status)
        self.refresh_inventory()
        if self.has_management:
            self.query(["modules"], self.load_modules)

    def language(self):
        return "ru" if self.tr("Sections") == RU["Sections"] else "en"

    def build_navigation(self, layout, header):
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8,
                          margin_start=8, margin_end=8, margin_bottom=8)
        search = Gtk.SearchEntry(placeholder_text=self.tr("Search settings"))
        sidebar.append(search)
        self.navigation = Gtk.ListBox(css_classes=["navigation-sidebar"])
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(self.navigation)
        sidebar.append(scroll)
        self.split = Adw.OverlaySplitView(sidebar=sidebar, content=self.stack,
                                         min_sidebar_width=190, max_sidebar_width=250)
        layout.append(self.split)
        menu = Gtk.ToggleButton(icon_name="open-menu-symbolic", tooltip_text=self.tr("Sections"))
        menu.bind_property("active", self.split, "show-sidebar",
                           GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        header.pack_start(menu)
        menu.set_active(True)
        point = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 700sp"))
        point.add_setter(self.split, "collapsed", True)
        point.add_setter(self.split, "show-sidebar", False)
        self.window.add_breakpoint(point)
        self.navigation.set_filter_func(lambda row: all(term in row.term for term in search.get_text().casefold().split()))
        search.connect("search-changed", lambda *_: self.navigation.invalidate_filter())
        self.navigation.connect("row-activated", self.open_module)
        self.stack.connect("notify::visible-child-name", self.page_changed)
        self.window.connect("unrealize", lambda *_: self.stop_performance())

    def load_modules(self, data, error):
        if not data:
            self.system_body.append(self.label(error))
            return
        for module in data["modules"]:
            name = module["id"]
            title = module["name"][self.language()]
            current = {"desktop": "environment"}.get(name, name)
            row = Gtk.ListBoxRow()
            row.module = current
            terms = module.get("search_terms", {})
            row.term = " ".join((title, name, terms.get("en", ""), terms.get("ru", ""))).casefold()
            label = self.label(title)
            label.set_selectable(False)
            label.set_margin_top(8)
            label.set_margin_bottom(8)
            row.set_child(label)
            self.navigation.append(row)
            if current not in ("system", "environment"):
                self.pages[name] = self.page(name, title)
        self.navigation.select_row(self.navigation.get_first_child())

    def open_module(self, _, row):
        self.stack.set_visible_child_name(row.module)
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)

    def stop_performance(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def page_changed(self, *_):
        self.stop_performance()
        page = self.stack.get_visible_child_name()
        if page in self.pages:
            self.refresh_module(page)
        if page == "performance":
            self.timer = GLib.timeout_add_seconds(4, self.performance_tick)

    def performance_tick(self):
        if self.stack.get_visible_child_name() != "performance":
            self.timer = None
            return GLib.SOURCE_REMOVE
        self.refresh_module("performance")
        return GLib.SOURCE_CONTINUE

    def refresh_module(self, name):
        if name in self.reading:
            return
        self.reading.add(name)
        self.query([name, "status"], lambda data, error: self.show_module(name, data, error))

    def show_module(self, name, data, error):
        self.reading.discard(name)
        page = self.pages[name]
        if name == "performance" and (data is not None or hasattr(self, "performance_view")):
            if data is not None and self.stack.get_visible_child_name() == "performance":
                self.show_performance(page, data)
            return
        while (child := page.get_first_child()) is not None:
            page.remove(child)
        if data is None:
            page.append(self.label(error))
            self.module_button(page, "Refresh", lambda: self.refresh_module(name))
            return
        tr = self.tr
        capabilities = data.get("capabilities", {})
        if name != "performance":
            button = Gtk.Button(label=tr("Refresh"))
            button.connect("clicked", lambda *_: self.refresh_module(name))
            page.append(button)
        if name == "updates":
            self.update_controls(page, data)
        elif name == "snapshots":
            self.snapshot_controls(page, data)
        elif name == "backup":
            self.backup_controls(page, data)
        elif name == "about":
            lang = self.language()
            for title, key in (("Repository", "repository"), ("Documentation", "documentation"), ("Roadmap", "roadmap")):
                url = data.get(key + "_ru") if lang == "ru" else None
                page.append(Gtk.LinkButton(uri=url or data[key], label=tr(title)))
            self.module_button(page, "Copy system information", lambda: self.copy_text(self.format_data(
                {key: value for key, value in data.items() if key not in {"logo", "logo_status"}})))
            logo = data.get("logo")
            if logo and Path(logo).is_file():
                picture = Gtk.Picture.new_for_filename(logo)
                picture.set_size_request(-1, 100)
                picture.set_can_shrink(True)
                page.prepend(picture)
        elif name == "appearance":
            self.appearance_controls(page, data, capabilities)
            page.append(self.label(tr("Display and touch input")))
            self.query(["appearance", "display"], lambda result, err: self.show_monitors(page, result, err))
            self.module_button(page, "Touchscreen mapping",
                               lambda: self.query(["appearance", "display"], self.display_options))
            self.module_button(page, "Remove startup EDID", lambda: self.boot_edid_action("clear"))
            self.module_button(page, "Inspect EDID file", lambda: self.select_file(
                False, lambda path: self.query(["appearance", "inspect-edid", "--path", path],
                                               lambda result, err: self.notice(self.format_data(result) if result else err))))
        elif name == "diagnostics":
            self.diagnostic_controls(page, data)
        elif name == "network":
            self.module_button(page, "Wi-Fi networks", self.network_options)
            self.module_button(page, "Saved connections", lambda: self.network_options(saved=True))
            if capabilities.get("connection_editor", {}).get("available"):
                self.module_button(page, "Saved Wi-Fi and Ethernet settings", self.open_network_editor)
            self.network_cards(page, data)
        elif name == "bootloader":
            page.append(self.label(self.tr("SPI update is optional. Keep a working compatible bootloader. Signed policy and local confirmation required.")))
            targets = [row for row in (data.get("mtd") or []) if row.get("type") == "nor"]
            if len(targets) == 1 and re.fullmatch(r"mtd[0-9]{1,4}", targets[0].get("device", "")):
                device = targets[0]["device"]
                def sd_session(action):
                    def launch():
                        def finished(proc, result):
                            try:
                                proc.wait_check_finish(result)
                            except GLib.Error:
                                self.notice(self.tr("Authorization cancelled or denied."))
                        proc = Gio.Subprocess.new(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-spi-sd",
                                                   action, self.language()], Gio.SubprocessFlags.NONE)
                        proc.wait_check_async(None, finished)
                    self.prompt("Install U-Boot in SPI" if action == "update" else "Restore original SPI",
                                "Connect OPIARCH_LEDGER USB. Review the backup and confirm on the local console.",
                                launch)
                self.module_button(page, "Install U-Boot in SPI", lambda: sd_session("update"))
                self.module_button(page, "Restore original SPI", lambda: sd_session("restore"))
                def display_spi(result, error):
                    self.notice(self.format_data(result) if result else error)
                def backed_up(result, error):
                    if not result or not result.get("board_bound"):
                        display_spi(result, error)
                        return
                    self.prompt("Back up SPI", self.format_data(result) + "\n" +
                                self.tr("Export original to mounted backup USB?"),
                                lambda: self.query(["bootloader", "export-backup", "--device", device,
                                                    "--value", Path(result["backup"]).name, "--polkit"], display_spi))
                self.module_button(page, "Back up SPI", lambda: self.prompt(
                    "Back up SPI", "Read SPI into a private verified backup?",
                    lambda: self.query(["bootloader", "backup", "--device", device, "--polkit"], backed_up)))
                def review_spi(action):
                    def reviewed(result, error):
                        if result is None:
                            self.notice(error)
                            return
                        self.notice(result["summary"][self.language()])
                    self.query(["bootloader", "local-plan", "--device", device, "--action", action,
                                "--polkit"], reviewed)
                self.module_button(page, "Check SPI update compatibility", lambda: review_spi("update"))
                self.module_button(page, "Check SPI recovery readiness", lambda: review_spi("restore"))
        elif name == "wireless":
            self.wireless_controls(page, data)
        elif name == "regional":
            def sync_rtc():
                self.prompt("Synchronize hardware clock", "Use synchronized network time to update the hardware clock?",
                            lambda: self.query(["regional", "sync-rtc", "--polkit"], self.rtc_finished))
            button = self.module_button(page, "Synchronize hardware clock", sync_rtc)
            clock = data.get("clock", {})
            button.set_sensitive(bool(clock.get("ntp_synchronized") and clock.get("rtc_utc") and
                                      clock.get("rtc_local") is False))
        elif name == "storage":
            self.module_button(page, "Boot Manager", lambda: self.query(
                ["storage", "switch-status", "--polkit"],
                lambda data, error: self.notice(error or data["summary"][self.language()])))
            for medium, title in (("sd", "Boot from microSD"), ("nvme", "Boot from NVMe via microSD")):
                self.module_button(page, title, lambda target=medium: self.switch_boot(target))
            self.module_button(page, "Use OpiArch from microSD", lambda: self.notice(self.tr("No changes to SPI or internal storage.")))
            self.module_button(page, "Full OpiArch installation on NVMe/eMMC", lambda: self.live_migration(page, full=True))
            self.module_button(page, "Migrate installed system to NVMe or eMMC", lambda: self.live_migration(page))
            self.module_button(page, "View last NVMe migration report", lambda: self.query(
                ["storage", "live-report", "--polkit"], self.show_install_report))
            self.module_button(page, "Prepare storage image", lambda: self.install_wizard(page))
            self.module_button(page, "View last installation report", lambda: self.query(
                ["storage", "install-report", "--polkit"],
                self.show_install_report))
            self.storage_cards(page, data.get("devices") or [])
        group = Adw.PreferencesGroup(title=tr("State"))
        page.append(group)
        for key, value in data.items():
            if key in {"capabilities", "warnings", "logo", "wallpapers", "last_review", "logo_status", "greeting_modes",
                       "repository", "roadmap", "documentation", "roadmap_ru", "documentation_ru"} or (
                    name == "snapshots" and key in {"snapshots", "free_bytes", "pending", "boot_review", "prepare_review", "recovery_history"}) or (
                    name == "storage" and key == "devices") or (
                    name == "network" and key in {"interfaces", "addresses"}) or (
                    name == "updates" and key in {"last_failed_check", "checked_at", "pending_packages", "download_bytes"}):
                continue
            title = tr("License for OpiArch components") if key == "license" else self.field_title(key)
            if isinstance(value, (dict, list)):
                row = Adw.ExpanderRow(title=title)
                row.set_use_markup(False)
                child = self.label(self.format_data(value))
                child.set_margin_start(12)
                child.set_margin_end(12)
                child.set_margin_top(8)
                child.set_margin_bottom(8)
                row.add_row(child)
                group.add(row)
            else:
                self.row(group, title, self.format_field(key, value))
        for warning in data.get("warnings", []):
            page.append(self.label(warning.get(self.language(), "")))
        if capabilities:
            blocked = Adw.PreferencesGroup(title=tr("Capabilities"))
            page.append(blocked)
            for capability, state in capabilities.items():
                reason = state.get("reason", {}).get(self.language())
                title = tr(capability.replace("_", " ").capitalize())
                self.row(blocked, title, reason or tr("Available" if state["available"] else "Unavailable"))

    def module_button(self, page, label, action):
        button = Gtk.Button(label=self.tr(label))
        button.connect("clicked", lambda *_: action())
        page.append(button)
        return button

    def dialog(self, heading=None, body=None, content=None):
        dialog = Adw.MessageDialog(transient_for=self.window, heading=heading, heading_use_markup=False)
        # Style only the outer window; focused buttons and editors keep their native indicators.
        frame = Gtk.CssProvider()
        frame.load_from_data(b"window.opiarch-dialog:focus { outline-style: none; }")
        dialog.add_css_class("opiarch-dialog")
        dialog.get_style_context().add_provider(frame, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if body or content is not None:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            if body:
                box.append(self.label(body))
            if content is not None:
                box.append(content)
            available = self.window.get_height() or 520
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        max_content_height=max(80, min(320, available - 220)),
                                        propagate_natural_height=True)
            scroll.set_child(box)
            dialog.set_extra_child(scroll)
        return dialog

    def notice(self, text):
        if text and (len(text) > 240 or text.count("\n") > 5):
            dialog = Gtk.Window(transient_for=self.window, modal=True, default_width=620, default_height=380)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            scroll = Gtk.ScrolledWindow(vexpand=True, overlay_scrolling=False,
                                        hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.ALWAYS)
            view = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                left_margin=12, right_margin=12, top_margin=12, bottom_margin=12)
            view.get_buffer().set_text(text)
            scroll.set_child(view)
            box.append(scroll)
            close = Gtk.Button(label=self.tr("OK"))
            close.connect("clicked", lambda *_: dialog.close())
            box.append(close)
            dialog.set_child(box)
            dialog.present()
            return dialog
        dialog = self.dialog(body=text)
        dialog.add_response("close", self.tr("OK"))
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        dialog.present()

    def prompt(self, heading, body, callback, content=None, apply="Apply"):
        tr = self.tr
        dialog = self.dialog(tr(heading), tr(body), content)
        dialog.add_response("cancel", tr("Cancel"))
        dialog.add_response("apply", tr(apply))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _, choice: callback() if choice == "apply" else None)
        dialog.present()
        return dialog

    def show_monitors(self, page, data, error):
        if not data:
            page.append(self.label(error))
            return
        tr = self.tr
        group = Adw.PreferencesGroup()
        directions = ("Normal", "Rotated right", "Upside down", "Rotated left")
        for monitor in data.get("monitors", []):
            row = Adw.ExpanderRow(title=monitor["name"], subtitle=monitor["connector"], use_markup=False)
            transform = monitor.get("transform")
            if isinstance(transform, int) and 0 <= transform < 8:
                orientation = tr(directions[transform]) if transform < 4 else tr(
                    "Mirrored" if transform == 4 else "Mirrored and rotated")
                row.add_row(Adw.ActionRow(title=tr("Orientation"), subtitle=orientation))
            if monitor.get("scale") is not None:
                row.add_row(Adw.ActionRow(title=tr("Scale"), subtitle=f'{monitor["scale"]:g}×'))
            for mode in sorted(monitor["modes"], key=lambda mode: not mode["current"]):
                resolution = f'{mode["width"]} × {mode["height"]} · {mode["refresh_hz"]:.2f} Hz'
                row.add_row(Adw.ActionRow(title=resolution,
                                          subtitle=tr("Current mode") if mode["current"] else ""))
            if monitor["active"] and monitor["modes"]:
                change = Gtk.Button(label=tr("Configure display"), valign=Gtk.Align.CENTER)
                change.connect("clicked", lambda _, m=monitor: self.configure_monitor(m))
                row.add_suffix(change)
            download = Gtk.Button(label=tr("Export current EDID"))
            download.connect("clicked", lambda _, m=monitor: self.select_file(True, lambda path: self.query(
                ["appearance", "export-edid", "--device", m["connector"], "--output", path],
                lambda result, err: self.notice(tr("Report saved.") if result else err)), m["connector"] + ".bin"))
            row.add_row(download)
            if monitor["active"]:
                upload = Gtk.Button(label=tr("Import EDID profile"))
                upload.connect("clicked", lambda _, m=monitor: self.select_file(False, lambda path: self.query(
                    ["appearance", "import-edid", "--device", m["connector"], "--path", path],
                    lambda result, err: self.notice(tr("EDID profile saved.") if result else err))))
                row.add_row(upload)
                startup = Gtk.Button(label=tr("Use EDID at startup"))
                startup.connect("clicked", lambda _, m=monitor: self.select_file(
                    False, lambda path: self.boot_edid_action("set", m["connector"], path)))
                row.add_row(startup)
            group.add(row)
        if data.get("monitors"):
            page.append(group)
        for device in data["touchscreens"]:
            current = " ".join(device.get("current", [])) or tr("None")
            self.row(group, device["name"], tr("Current mapping") + " · " + current)
        if data["touchscreens"] and not data.get("monitors"):
            page.append(group)
        session = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":")
        if set(session) & {"gnome", "phosh"} and Path("/usr/bin/gnome-control-center").is_file():
            self.module_button(page, "Open desktop display settings", self.open_display_settings)

    def boot_edid_action(self, action, connector=None, path=None):
        args = ["--action", action, "--polkit"]
        if path:
            args += ["--device", connector, "--path", path]
        def reviewed(plan, error):
            if not plan:
                self.notice(error)
                return
            details = {key: plan[key] for key in ("current_default", "next_default", "connector", "edid") if key in plan}
            def apply():
                if self.busy:
                    return
                self.set_busy(True)
                self.query(["appearance", "apply-boot-edid", *args, "--confirm", plan["plan_token"]], finished)
            self.prompt("Apply reviewed startup EDID change?", self.format_data(details), apply)
        def finished(data, error):
            self.set_busy(False)
            if not data:
                self.notice(error)
            elif data.get("cleanup_pending"):
                self.notice(self.tr("Restart, then remove the startup EDID again to free its unused boot files."))
            elif data.get("requires_reboot"):
                self.notice(self.tr("Restart to use the selected startup EDID."))
            else:
                self.notice(self.tr("Startup EDID removed."))
        self.query(["appearance", "plan-boot-edid", *args], reviewed)

    def configure_monitor(self, monitor):
        tr = self.tr
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        modes = monitor["modes"]
        mode = Gtk.DropDown.new_from_strings([
            f'{item["width"]} × {item["height"]} · {item["refresh_hz"]:.2f} Hz' for item in modes])
        mode.set_selected(next((index for index, item in enumerate(modes) if item["current"]), 0))
        scale = Gtk.DropDown()
        previous_scales = []
        def scales(*_):
            item = modes[mode.get_selected()]
            values = item["scales"]
            index = scale.get_selected()
            selected = previous_scales[index] if index < len(previous_scales) else monitor["scale"]
            scale.set_model(Gtk.StringList.new([f"{value:g}×" for value in values]))
            if values:
                scale.set_selected(values.index(selected) if selected in values else values.index(min(values)))
            previous_scales[:] = values
        mode.connect("notify::selected", scales)
        scales()
        directions = ["Normal", "Rotated right", "Upside down", "Rotated left"]
        turn = Gtk.DropDown.new_from_strings([tr(name) for name in directions])
        current_rotation = monitor.get("transform") or 0
        turn.set_selected(current_rotation if current_rotation < len(directions) else 0)
        primary = Gtk.CheckButton(label=tr("Main display"), active=monitor["primary"])
        primary.set_sensitive(not monitor["primary"])
        for label, field in (("Current mode", mode), ("Scale", scale), ("Orientation", turn)):
            box.append(self.label(tr(label)))
            box.append(field)
        box.append(primary)
        def preview():
            item = modes[mode.get_selected()]
            choices = item["scales"]
            if not choices:
                self.notice(tr("Unavailable"))
                return
            values = {"mode": item["mode_id"], "scale": choices[scale.get_selected()], "rotation": turn.get_selected()}
            if primary.get_active():
                values["primary"] = True
            options = ["--settings", json.dumps({monitor["connector"]: values})]
            def reviewed(plan, error):
                if not plan:
                    self.notice(error)
                    return
                self.query(["appearance", "apply-display", *options, "--confirm", plan["plan_token"]],
                           self.display_preview)
            self.query(["appearance", "plan-display", *options], reviewed)
        self.prompt("Preview display settings", "", preview, box)

    def display_preview(self, result, error):
        if not result:
            self.notice(error)
            return
        token = result["preview_token"]
        def finish(operation):
            self.query(["appearance", operation, "--confirm", token],
                       lambda data, err: self.refresh_module("appearance") if data else self.notice(err))
        dialog = self.prompt("Keep display settings",
                             "The previous settings return after 20 seconds unless you keep these changes.",
                             lambda: finish("keep-display"))
        dialog.connect("response", lambda _, response: finish("revert-display") if response == "cancel" else None)
        def expire():
            if dialog.get_visible():
                dialog.response("cancel")
            return GLib.SOURCE_REMOVE
        GLib.timeout_add_seconds(result["expires_in"], expire)

    def open_display_settings(self):
        try:
            Gio.Subprocess.new(["/usr/bin/gnome-control-center", "display"], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.notice(self.tr("Unavailable"))

    def network_cards(self, page, data):
        group = Adw.PreferencesGroup(title=self.tr("Network adapters"))
        addresses = {row["ifname"]: [addr["local"] for addr in row.get("addr_info", []) if addr.get("local")]
                     for row in data.get("addresses") or []}
        for nic in data.get("interfaces", []):
            name = nic["interface"]
            kind = "Loopback" if name == "lo" else "Wi-Fi" if nic["wireless"] else "Ethernet"
            link = [self.tr(kind), self.tr(nic["state"] or "Unknown")]
            if (speed := nic.get("speed_mbps")) and speed.isdigit() and int(speed) > 0:
                link.append(f"{speed} Mbit/s")
            if addresses.get(name):
                link.append(", ".join(addresses[name]))
            self.row(group, name, " · ".join(link))
        if data.get("interfaces"):
            page.append(group)

    def show_install_report(self, report, error, title="Export installation report"):
        if not report:
            self.notice(error)
            return
        def export():
            def saved(path):
                try:
                    with Path(path).open("x", encoding="utf-8") as stream:
                        json.dump(report, stream, ensure_ascii=False, indent=2)
                        stream.write("\n")
                    self.notice(self.tr("Report saved."))
                except OSError:
                    self.notice(self.tr("Unavailable"))
            self.select_file(True, saved, "opiarch-install-report.json")
        detail = self.format_data(report)
        self.prompt(title, f"{error}\n\n{detail}" if error else detail, export, apply="Export installation report")

    def switch_boot(self, medium):
        options = ["--medium", medium, "--polkit"]

        def restart():
            try:
                Gio.Subprocess.new(["/usr/bin/systemctl", "reboot"], Gio.SubprocessFlags.NONE)
            except GLib.Error as exc:
                self.notice(str(exc))

        def applied(result, error):
            if error or not result or not result.get("requires_reboot"):
                self.notice(error or self.tr("Unavailable"))
                return
            self.prompt("Restart now?", "Keep the microSD inserted. All sessions will close.", restart)

        def review(plan, error):
            if not plan:
                self.notice(error)
                return
            self.prompt("Change the microSD boot menu?", plan["summary"][self.language()], lambda: self.query(
                ["storage", "switch-apply", *options, "--confirm", plan["plan_token"]], applied))

        self.query(["storage", "switch-plan", *options], review)

    def live_migration(self, page, full=False):
        if self.busy:
            return
        tr = self.tr

        def found(result, error):
            if not result:
                self.notice(error)
                return
            targets = [(alias, item) for item in result["targets"] for alias in item["by_id"][:1]]
            if not targets:
                self.notice(tr("No eligible NVMe or eMMC target was found."))
                return
            picker = Gtk.DropDown.new_from_strings([
                f'{item.get("model") or "NVMe"} · {self.bytes_label(item["bytes"])} · {alias}'
                for alias, item in targets])

            def selected():
                alias = targets[picker.get_selected()][0]

                def reviewed(plan, err):
                    if not plan:
                        self.notice(err)
                        return
                    summary = self.format_data(plan["targets"][0]) + "\n\n" + tr(
                        "eMMC uses its user-area bootloader. The original microSD is preserved."
                        if plan["targets"][0]["medium"] == "emmc" else
                        "The SD menu keeps the original default. Autonomous NVMe boot requires compatible SPI U-Boot.")
                    if full:
                        step = plan.get("install_step")
                        if step == "update":
                            self.prompt("Install U-Boot in SPI", summary + "\n" + tr("Back up and install SPI first. Connect OPIARCH_LEDGER. After reboot reopen Full installation. Disk erase requires separate confirmation."),
                                        lambda: Gio.Subprocess.new(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-spi-sd",
                                                                     "update", self.language()], Gio.SubprocessFlags.NONE))
                            return
                        if step not in ("installed", "emmc"):
                            self.notice(tr({"occupied": "Target already partitioned. Check Boot Manager and the migration report. No erase.", "restart": "Restart from microSD and reopen Full installation."}.get(step, "SPI state or release signature unverified. Separate migration remains available.")))
                            return
                        if step == "installed":
                            summary += "\n" + tr("Verified OpiArch SPI. Skip flashing.")
                    def apply():
                        if self.busy:
                            return
                        self.set_busy(True)
                        label = self.label(tr("Capturing the microSD source…"))
                        page.prepend(label)
                        self.operation_progress = label.set_text

                        def done(report, failure):
                            self.operation_progress = None
                            self.set_busy(False)
                            label.set_text(tr("Storage migration failed.") if failure else tr("Storage migration verified."))
                            if full and not failure and report:
                                self.notice(tr("Shut down, remove microSD and power on."))
                            if not failure and report and report.get("next_boot"):
                                self.prompt("Prepare NVMe boot?", self.format_data(report),
                                            lambda: self.switch_boot("nvme"))
                                return
                            self.show_install_report(report, failure, "Storage migration failed." if failure
                                                     else "Storage migration verified.")
                        self.query(["storage", "live-apply", "--device", alias, "--confirm",
                                    plan["plan_token"], "--polkit"], done)

                    self.prompt("Erase this device and migrate the installed system?", summary, apply)

                self.query(["storage", "live-plan", "--device", alias], reviewed)

            self.prompt("Review storage migration", "Review the target. Its contents will be erased after approval.",
                        selected, picker)

        self.query(["storage", "live-plan"], found)

    def install_wizard(self, page):
        if self.busy:
            return
        tr = self.tr
        source = Gtk.Entry(placeholder_text=tr("Source image filename"), max_length=85)
        output = Gtk.Entry(placeholder_text=tr("New image filename"), max_length=85)
        sha = Gtk.Entry(placeholder_text=tr("Source SHA256"), max_length=64)
        size = Gtk.SpinButton.new_with_range(3, 999, 1)
        size.set_value(10)
        boot = Gtk.SpinButton.new_with_range(512, 4096, 128)
        boot.set_value(1024)
        medium = Gtk.DropDown.new_from_strings(["NVMe", "eMMC"])
        scenario = Gtk.DropDown.new_from_strings([tr("Configured source"), tr("Clean source")])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        for widget in (scenario, medium, source, output, sha, self.label(tr("Image size (GiB)")), size,
                       self.label(tr("Boot size (MiB)")), boot):
            box.append(widget)

        def review():
            options = ["--source", source.get_text(), "--output", output.get_text(), "--sha256", sha.get_text(),
                       "--size", str(size.get_value_as_int()), "--boot-mib", str(boot.get_value_as_int()),
                       "--medium", ("nvme", "emmc")[medium.get_selected()],
                       "--scenario", ("configured", "clean")[scenario.get_selected()], "--polkit"]
            def reviewed(result, error):
                if not result:
                    self.notice(error)
                    return
                fields = {key: value for key, value in result.items() if key not in {"plan_token", "source_identity"}}
                def execute():
                    if self.busy:
                        return
                    self.set_busy(True)
                    progress = self.label(tr("Checking source image…"))
                    page.prepend(progress)
                    self.operation_progress = progress.set_text
                    def finished(report, err):
                        self.operation_progress = None
                        self.set_busy(False)
                        progress.set_text(tr("Image prepared.") if report else err)
                        self.notice(self.format_data(report) if report else err)
                    self.query(["storage", "install-apply", *options, "--confirm", result["plan_token"]], finished)
                self.prompt("Create a new private image from this plan?", self.format_data(fields), execute)
            self.query(["storage", "install-plan", *options], reviewed)

        dialog = self.prompt("Review image preparation", tr("Private installer directory") +
                             " · /var/lib/opiarch/install", review, box)
        def validate(*_):
            names = [entry.get_text() for entry in (source, output)]
            ready = all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}\.img", name) for name in names)
            ready = ready and names[0] != names[1] and bool(re.fullmatch(r"[a-f0-9]{64}", sha.get_text()))
            dialog.set_response_enabled("apply", ready)
        for field in (source, output, sha):
            field.connect("changed", validate)
        validate()

    def storage_cards(self, page, devices):
        tr = self.tr
        group = Adw.PreferencesGroup(title=tr("Disks and partitions"))
        def item(node):
            mounts = ", ".join(path for path in node.get("mountpoints", []) if path)
            qualifiers = (node.get("medium"), node.get("fstype"), mounts,
                          self.bytes_label(node["size"]) if node.get("size") is not None else None)
            row = Adw.ExpanderRow(title=node.get("model") or node["name"], use_markup=False,
                                   subtitle=" · ".join(str(value) for value in qualifiers if value))
            path = node.get("path") or node["name"]
            details = [path]
            if node.get("roles"):
                details.append(" · ".join(tr(role) for role in node["roles"]))
            identity = " · ".join(value.strip() for value in (node.get("vendor"), node.get("serial")) if value and value.strip())
            if identity:
                details.append(identity)
            if node.get("temperature_c") is not None:
                details.append(f'{node["temperature_c"]:.1f} °C')
            if isinstance(node.get("fsavail"), int):
                details.append(tr("Free storage") + " · " + self.bytes_label(node["fsavail"]))
            if isinstance(node.get("fsused"), int):
                details.append(tr("Used") + " · " + self.bytes_label(node["fsused"]))
            row.add_row(self.label("\n".join(details)))
            for child in node.get("children", []):
                row.add_row(item(child))
            return row
        for device in devices:
            group.add(item(device))
        if devices:
            page.append(group)

    def display_options(self, data, error):
        if not data:
            self.notice(error)
            return
        devices, outputs = data["touchscreens"], data["outputs"]
        if not (devices and outputs):
            owner = data["capabilities"]["map_touch"]
            self.notice(owner.get("reason", {}).get(self.language(), self.tr("Unavailable")))
            return
        suggestion = data.get("suggestion")
        if suggestion:
            self.review_display(suggestion["device"], suggestion["output"])
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        inputs = Gtk.DropDown.new_from_strings([row["name"] + " (" + row["id"] + ")" for row in devices])
        current = self.label("")
        def mapping(*_):
            identity = devices[inputs.get_selected()].get("current") or []
            selected = next((index for index, row in enumerate(outputs) if row["identity"] == identity), None)
            current.set_text(self.tr("Current mapping") + " · " + (
                " ".join(str(value) for value in identity if value) or self.tr("None")))
            if selected is not None:
                displays.set_selected(selected)
        inputs.connect("notify::selected", mapping)
        displays = Gtk.DropDown.new_from_strings([row["connector"] + " · " + " ".join(row["identity"][:2])
                                                  for row in outputs])
        box.append(inputs)
        box.append(current)
        box.append(displays)
        mapping()
        dialog = self.prompt("Select touchscreen and display", "", lambda: self.review_display(
            devices[inputs.get_selected()]["id"], outputs[displays.get_selected()]["connector"]), box)
        dialog.add_response("reset", self.tr("Clear touchscreen mapping"))
        dialog.connect("response", lambda _, response: self.review_display(
            devices[inputs.get_selected()]["id"], "automatic") if response == "reset" else None)

    def review_display(self, device, connector):
        options = ["--device", device, "--output", connector]
        def reviewed(plan, error):
            if not plan:
                self.notice(error)
                return
            self.prompt("Apply touchscreen mapping?", self.format_data(plan["current"]) + " → "
                        + self.format_data(plan["proposed"]), lambda: self.query(
                        ["appearance", "apply-touch", *options, "--confirm", plan["plan_token"]],
                        lambda result, err: self.notice(self.tr("Setting applied.") if result else err)))
        self.query(["appearance", "plan-touch", *options], reviewed)

    def open_network_editor(self):
        try:
            Gio.Subprocess.new(["/usr/bin/nm-connection-editor"], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.notice(self.tr("Unavailable"))

    def network_options(self, saved=False):
        if "/usr/lib/opiarch" not in sys.path:
            sys.path.insert(0, "/usr/lib/opiarch")
        try:
            from management import connectivity
            from management.core import Error
        except ImportError:
            self.notice(self.tr("NetworkManager is unavailable."))
            return
        try:
            nm, glib = connectivity.bindings()
        except Error:
            self.notice(self.tr("NetworkManager is unavailable."))
            return
        def ready(_, result):
            try:
                client = nm.Client.new_finish(result)
            except glib.Error:
                self.notice(self.tr("NetworkManager is unavailable."))
                return
            if not client.get_nm_running():
                self.notice(self.tr("NetworkManager is unavailable."))
            elif saved:
                self.saved_networks(client, nm, glib, connectivity)
            else:
                self.wifi_options(client, nm, glib, connectivity)
        nm.Client.new_async(None, ready)

    def wifi_options(self, client, nm, glib, api):
        tr = self.tr
        devices = api.wifi_devices(client, nm)
        if not devices:
            self.notice(tr("No Wi-Fi adapter is available."))
            return
        rows = api.scan_rows(client, nm)
        entries = [f'{r["ssid"]} · {r["band"] or str(r["frequency_mhz"]) + " MHz"} · {r["signal"]}% · {r["security"]}'
                   + (" ✓" if r["active"] else "") for r in rows] + [tr("Hidden network")]
        picker = Gtk.DropDown.new_from_strings(entries)
        extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        extra.append(picker)
        refresh = Gtk.Button(label=tr("Scan again"))
        extra.append(refresh)
        def select():
            index = picker.get_selected()
            row = rows[index] if index < len(rows) else None
            self.wifi_credentials(client, nm, glib, api, devices, row)
        dialog = self.prompt("Wi-Fi networks", "", select, extra, "Connect")
        def rescan(_):
            dialog.close()
            pending = len(devices)
            failures = []
            def scanned(dev, result):
                nonlocal pending
                try:
                    dev.request_scan_finish(result)
                except glib.Error as error:
                    failures.append(api.completion_error(nm, error))
                pending -= 1
                if not pending:
                    if failures:
                        self.notice(tr(failures[0]))
                    else:
                        GLib.timeout_add_seconds(2, refresh_list)
            def refresh_list():
                self.wifi_options(client, nm, glib, api)
                return GLib.SOURCE_REMOVE
            for dev in devices:
                dev.request_scan_async(None, scanned)
        refresh.connect("clicked", rescan)

    def wifi_credentials(self, client, nm, glib, api, devices, row):
        from management.core import Error
        tr = self.tr
        if row and row["security"] == "other":
            self.notice(tr("Unsupported Wi-Fi security in this dialog. Use the connection editor."))
            return
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        secret = Gtk.PasswordEntry(placeholder_text=tr("Wi-Fi password"))
        ssid = Gtk.Entry(placeholder_text=tr("Wi-Fi name"))
        mode = Gtk.DropDown.new_from_strings(["WPA-PSK", "SAE", tr("Open")])
        nic = Gtk.DropDown.new_from_strings([dev.get_iface() for dev in devices])
        if row is None:
            for widget in (ssid, mode, nic, secret):
                form.append(widget)
            mode.connect("notify::selected", lambda *_: secret.set_visible(mode.get_selected() != 2))
        elif row["security"] != "open":
            form.append(secret)
        def submit():
            password = secret.get_text()
            secret.set_text("")
            try:
                api.connect(client, nm, glib, row["interface"] if row else devices[nic.get_selected()].get_iface(),
                            ssid.get_text().encode(), row["security"] if row else ("wpa-psk", "sae", "open")[mode.get_selected()],
                            password, row["path"] if row else None, completed)
            except Error:
                self.notice(tr("Check the network name and password."))
        def completed(error):
            self.notice(tr(error or "Network request accepted. Refresh status to check the connection."))
            if not error:
                self.refresh_module("network")
        self.prompt("Connect", "Network connection may change. Continue?", submit, form, "Connect")

    def saved_networks(self, client, nm, glib, api):
        combinations = [(device, connection) for device in client.get_devices()
                        if device.get_managed() and isinstance(device, (nm.DeviceWifi, nm.DeviceEthernet))
                        for connection in device.get_available_connections()
                        if connection.get_connection_type() in {"802-11-wireless", "802-3-ethernet"}]
        if not combinations:
            self.notice(self.tr("None"))
            return
        choices = Gtk.DropDown.new_from_strings([f"{device.get_iface()} · {conn.get_id()}" for device, conn in combinations])
        def finish(client, result, deactivate):
            callback = client.deactivate_connection_finish if deactivate else client.activate_connection_finish
            try:
                callback(result)
            except glib.Error as error:
                self.notice(self.tr(api.completion_error(nm, error)))
                return
            self.refresh_module("network")
        def activate():
            device, conn = combinations[choices.get_selected()]
            client.activate_connection_async(conn, device, None, None,
                lambda nm_client, result: finish(nm_client, result, False))
        def disconnect():
            device, conn = combinations[choices.get_selected()]
            active = device.get_active_connection()
            if active and active.get_uuid() == conn.get_uuid():
                client.deactivate_connection_async(active, None,
                    lambda nm_client, result: finish(nm_client, result, True))
        dialog = self.prompt("Saved connections", "Network connection may change. Continue?", activate, choices, "Connect")
        dialog.add_response("disconnect", self.tr("Disconnect"))
        dialog.connect("response", lambda _, response: disconnect() if response == "disconnect" else None)

    def format_data(self, value):
        if isinstance(value, dict):
            return "\n".join(f"{self.field_title(key)}  {self.format_field(key, item)}"
                             for key, item in value.items())
        if isinstance(value, list):
            return "\n".join(self.format_data(item) for item in value) or self.tr("None")
        return self.tr("Unknown") if value is None else self.tr(str(value))

    def format_field(self, key, value):
        if isinstance(value, int) and not isinstance(value, bool) and (key.endswith("_bytes") or
                key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}):
            return self.bytes_label(value)
        if key in {"created_at", "checked_at", "started", "completed", "system_time", "scheduled_at"}:
            return self.local_time(value)
        if key == "type" and value in {"manual", "periodic", "before_update", "before_packages", "before_desktop"}:
            return self.tr(value.replace("_", " ").capitalize())
        if value in ("new-login", "new-console-or-reboot"):
            return self.tr(value.replace("-", " ").capitalize())
        return self.format_data(value)

    def copy_text(self, text):
        self.window.get_clipboard().set(text)
        self.notice(self.tr("Report copied."))

    def field_title(self, key):
        title = {"LoadState": "Load state", "ActiveState": "Service state", "UnitFileState": "Startup state"}.get(
            key, key.replace("_", " ").capitalize())
        if "." in key or "/" in key or "-" in key:
            return key
        return self.tr(title)

    def select_file(self, save, callback, filename=None):
        tr = self.tr
        chooser = Gtk.FileChooserNative(title=tr("Select a local file"), transient_for=self.window,
                                        action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
        if filename:
            chooser.set_current_name(filename)
        def selected(dialog, response):
            file = dialog.get_file() if response == Gtk.ResponseType.ACCEPT else None
            if file and file.get_path():
                callback(file.get_path())
            dialog.destroy()
        chooser.connect("response", selected)
        chooser.show()

    def firmware_catalog_text(self, result):
        rows = [{key: entry[key] for key in ("repository", "package", "version", "installed_version")}
                for entry in result["candidates"]]
        details = self.format_data(rows)
        if rows and not result["compatible_repository_package_verified"]:
            details += "\n\n" + self.tr("Package signatures and board compatibility are checked during review.")
        return details

    def wireless_controls(self, page, data):
        tr = self.tr

        def done(result, error):
            self.set_busy(False)
            self.refresh_module("wireless")
            self.notice(tr("Restart to reload wireless firmware.") if result else error)

        def review(action, path=None, source=None):
            if self.busy:
                return
            args = ["--action", action]
            if path:
                args.extend(["--path", path])
            if source:
                args.extend(["--source", source])

            def confirm(plan, error):
                if not plan:
                    self.notice(error)
                    return

                def apply():
                    if not self.busy:
                        self.set_busy(True)
                        self.query(["wireless", "apply", *args, "--confirm", plan["plan_token"], "--polkit"], done)

                fields = {key: plan[key] for key in ("package", "installed_version", "version", "archive_sha256")}
                self.prompt("Apply wireless firmware change?", self.format_data(fields), apply)

            self.query(["wireless", "plan", *args], confirm)

        def searched(result, error):
            if result is None:
                self.notice(error)
                return
            choices = [item["repository"] for item in result["candidates"]
                       if item["package"] == "opiarch-firmware-ap6256"]
            if not choices or not data.get("board_compatible"):
                self.notice(tr("No verified compatible repository package") + "\n" + self.firmware_catalog_text(result))
                return
            picker = Gtk.DropDown.new_from_strings(choices)
            self.prompt("Review signed firmware from repository", self.firmware_catalog_text(result),
                        lambda: review("install", source=choices[picker.get_selected()]), picker)

        self.module_button(page, "Search configured firmware repositories",
                           lambda: self.query(["wireless", "catalog"], searched))
        if data.get("local_available"):
            page.append(self.label(tr("Select a trusted .pkg.tar.zst with its matching .sig beside it.")))
            self.module_button(page, "Install or reinstall local firmware",
                               lambda: self.select_file(False, lambda path: review("install", path)))
        if data.get("installed_version") and data.get("board_compatible"):
            self.module_button(page, "Remove managed wireless firmware", lambda: review("remove"))
        self.module_button(page, "Copy report", lambda: self.copy_text(self.format_data(data)))

    def diagnostic_controls(self, page, data):
        tr = self.tr
        preview = Gtk.Expander(label=tr("Preview redacted report"))
        text = self.format_data(data)
        preview.set_child(self.label(text))
        page.append(preview)
        self.module_button(page, "Copy report", lambda: self.copy_text(text))
        for fmt, title in (("json", "Save report as JSON"), ("txt", "Save report as text")):
            button = Gtk.Button(label=tr(title))
            def export(_, fmt=fmt):
                self.select_file(True, lambda path: self.query(
                    ["diagnostics", "export", "--format", fmt, "--output", path],
                    lambda result, err: self.notice(tr("Report saved.") if result else err)),
                    f"opiarch-diagnostics.{fmt}")
            button.connect("clicked", export)
            page.append(button)

    def wallpaper_collection(self):
        directory = Path("/usr/share/backgrounds/opiarch/collection")
        try:
            catalog = json.loads((directory / "catalog.json").read_text())
        except (OSError, ValueError):
            return {}
        result = {}
        for stem, item in catalog.items():
            if not stem or "/" in stem:
                continue
            wallpaper = directory / f"{stem}.webp"
            if not wallpaper.is_file():
                continue
            thumbnail = directory / "previews" / wallpaper.name
            result[str(wallpaper)] = (
                self.tr(item["en"]), str(thumbnail if thumbnail.is_file() else wallpaper)
            )
        return result

    def appearance_controls(self, page, data, capabilities):
        tr = self.tr
        available = capabilities.get("wallpaper", {}).get("available")
        assets = {name: (tr(name.replace("-", " ").title()), path)
                  for name, path in data.get("wallpapers", {}).items()}
        assets.update(self.wallpaper_collection())
        if assets:
            choices = list(assets)
            active = ((data.get("wallpaper") or {}).get("picture-uri") or "").strip("'\"")
            def wallpaper_uri(name):
                path = Path(name if name.startswith("/") else assets[name][1])
                return path.as_uri() if path.is_absolute() else None

            selected = next((index for index, name in enumerate(choices)
                             if wallpaper_uri(name) == active), None)
            current = assets[choices[selected]][0] if selected is not None else tr("Unknown")
            if selected is None and active.startswith("file://"):
                active_file = Gio.File.new_for_uri(active)
                current = active_file.get_basename() or current
            page.append(Gtk.Label(label=f'{tr("Current wallpaper")} · {current}', xalign=0, wrap=True))
            picker = Gtk.DropDown.new_from_strings([assets[name][0] for name in choices])
            picker.set_selected(selected if selected is not None else 0)
            page.append(picker)
            picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
            picture.set_size_request(-1, 180)
            page.append(picture)

            def update_preview(*_):
                index = picker.get_selected()
                texture = None
                if index < len(choices):
                    title, path = assets[choices[index]]
                    try:
                        if Path(path).suffix.lower() == ".svg":
                            icon = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 480, 270, True)
                            texture = Gdk.Texture.new_for_pixbuf(icon)
                        else:
                            texture = Gdk.Texture.new_from_file(Gio.File.new_for_path(path))
                        picture.set_alternative_text(title)
                    except GLib.Error:
                        picture.set_alternative_text(tr("Preview unavailable"))
                picture.set_paintable(texture)

            picker.connect("notify::selected", update_preview)
            update_preview()
            if available:
                button = Gtk.Button(label=tr("Set wallpaper"))

                def apply_selection(*_):
                    index = picker.get_selected()
                    if index < len(choices):
                        self.change_appearance("wallpaper", choices[index])

                button.connect("clicked", apply_selection)
                page.append(button)
        if available:
            button = Gtk.Button(label=tr("Import wallpaper…"))
            button.connect("clicked", lambda *_: self.select_file(False,
                           lambda path: self.change_appearance("wallpaper", path)))
            page.append(button)
        for name, enabled in data.get("violet_components", {}).items():
            title = tr("Restore previous appearance" if enabled else "Apply OpiArch Violet")
            button = Gtk.Button(label=f"{title} · {name}")
            button.connect("clicked", lambda _, n=name, restore=enabled:
                           self.change_appearance("violet", ("restore-" if restore else "install-") + n))
            page.append(button)
        greeting = data.get("greeting_modes")
        if greeting:
            names = {"inherit": "Use system default", "compact": "Compact MOTD",
                     "expanded": "Expanded MOTD", "fastfetch": "Fastfetch", "off": "Disabled"}
            group = Adw.PreferencesGroup(title=tr("Login greeting"))
            for scope, title in (("system", "System default"), ("user", "My preference")):
                options = [key for key in names if scope == "user" or key != "inherit"]
                row = Adw.ComboRow(title=tr(title), model=Gtk.StringList.new([tr(names[key]) for key in options]))
                row.set_selected(options.index(greeting[scope]))
                row.connect("notify::selected", lambda widget, _, kind=scope, keys=options:
                            self.change_appearance("greeting-" + kind, keys[widget.get_selected()]))
                group.add(row)
            page.append(group)
        elif capabilities.get("greeting", {}).get("available"):
            enabled = data["local_greeting_enabled"]
            button = Gtk.Button(label=tr("Disable login greeting" if enabled else "Enable login greeting"))
            button.connect("clicked", lambda *_: self.change_appearance("greeting", "off" if enabled else "on"))
            page.append(button)

    def change_appearance(self, setting, value):
        tr = self.tr
        args = ["--setting", setting, "--value", value]
        def planned(plan, error):
            page = self.pages["appearance"]
            if plan is None:
                page.append(self.label(error))
                return
            dialog = self.dialog(tr("Apply appearance setting?"),
                                 self.format_data(plan["current"]) + "\n→ " + self.format_data(plan["proposed"]))
            dialog.add_response("cancel", tr("Cancel"))
            dialog.add_response("apply", tr("Apply"))
            dialog.set_close_response("cancel")
            dialog.set_default_response("cancel")
            def respond(_, answer):
                if answer != "apply":
                    if setting in {"greeting-user", "greeting-system"}:
                        self.refresh_module("appearance")
                    return
                def applied(result, error):
                    if result:
                        self.refresh_module("appearance")
                    else:
                        page.append(self.label(error))
                self.query(["appearance", "apply", *args, "--confirm", plan["plan_token"],
                            *(["--polkit"] if setting == "greeting-system" else [])], applied)
            dialog.connect("response", respond)
            dialog.present()
        self.query(["appearance", "plan", *args], planned)

    def set_busy(self, busy):
        self.busy = busy
        self.spinner.set_spinning(busy)
        for widget in (self.choice, self.preset_group, *self.groups.values(),
                       self.preview_button, self.apply_button, self.apply_groups_button):
            widget.set_sensitive(not busy and not self.configuration_error)

    def loaded_status(self, data, error):
        if data is None or self.configuration_error:
            self.configuration_error = self.configuration_error or error
            self.summary.set_text(self.tr("Could not load configuration."))
            self.details.set_text(self.configuration_error)
            self.set_busy(False)
            return
        self.current_profile = data.get("profile", "Unknown")
        self.choice.set_selected(PROFILES.index(data["profile"]) if data.get("profile") in PROFILES else 0)
        self.show_desktop_status(data)
        self.query(["presets"], self.loaded_presets)

    def loaded_presets(self, data, error):
        if data:
            for name, preset in data.items():
                button = Gtk.Button(label=self.tr(name.capitalize()))
                button.connect("clicked", self.select_preset, preset)
                self.preset_group.add(button)
        elif error:
            self.details.set_text(error)
        self.set_busy(False)

    def show_desktop_status(self, data):
        installed = data.get("installed_groups", {})
        for name, row in self.groups.items():
            state = installed.get(name)
            row.set_active(name in data.get("groups", []))
            if state is not None:
                row.set_subtitle(self.tr("{installed} installed · {missing} missing").format(
                    installed=len(state["installed"]), missing=len(state["missing"])))

    def select_preset(self, button, preset):
        self.choice.set_selected(PROFILES.index(preset["profile"]))
        for name, row in self.groups.items():
            row.set_active(name in preset["groups"])

    def selection(self):
        return ["--profile", PROFILES[self.choice.get_selected()],
                *[v for name, row in self.groups.items() if row.get_active() for v in ("--group", name)]]

    def plan(self, apply, groups_only=False):
        if self.busy:
            return
        selection = self.selection()
        if groups_only:
            if self.current_profile not in PROFILES:
                return
            selection[1] = self.current_profile
        self.set_busy(True)
        self.summary.set_text(self.tr("Checking…"))
        self.details.set_text("")
        self.query(["plan", *selection], lambda data, error: self.planned(data, error, selection, apply))

    def planned(self, data, error, selection, apply):
        tr = self.tr
        if data is None:
            self.summary.set_text(error)
            self.details.set_text(error)
            self.details_expander.set_expanded(True)
            self.set_busy(False)
            return
        missing = data.get("missing_packages", [])
        summary = "\n".join((tr("Profile: {profile}").format(profile=data["profile"]),
                    tr("Missing packages: {packages}").format(
                        packages=f"{len(missing)}" + (" · " + ", ".join(missing[:3]) if missing else "")),
                    tr("Estimated download: {size}").format(size=self.bytes_label(data.get("download_bytes")))))
        installed = data.get("installed_packages", [name for name in data["packages"] if name not in missing])
        self.details_expander.set_expanded(False)
        self.details.set_text(tr("Installed packages") + "\n" + ", ".join(installed) + "\n\n" +
                              tr("Missing packages: {packages}").format(packages=", ".join(missing) or tr("None")))
        self.summary.set_text(summary)
        if not apply:
            self.set_busy(False)
            return
        self.plan_token = data.get("plan_token")
        install = bool(missing)
        heading = tr("Install missing packages?" if install else "Apply installed profile?")
        body = (tr("Missing packages: {packages}").format(packages=", ".join(missing)) + "\n\n" +
                tr("This requires Internet access and a full signed system upgrade. Pacman may update or replace existing packages, including the stock kernel. Default transaction answers will be used. No signature bypass. Proceed only on an approved test system.")) if install else tr("Only installed packages will be used. Administrator authentication is required.")
        body += "\n\n" + tr("The current session and SSH are not deliberately stopped. Save your work first.")
        dialog = self.dialog(heading, body)
        dialog.add_response("cancel", tr("Cancel"))
        dialog.add_response("apply", tr("Install and apply" if install else "Apply"))
        dialog.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        def response(d, result):
            if result != "apply":
                self.set_busy(False)
                return
            self.authorized_apply(selection, install)
        self.confirmation = dialog
        dialog.connect("response", response)
        dialog.present()

    def authorized_apply(self, selection, install):
        tr = self.tr
        self.summary.set_text(tr("Working…"))
        if self.has_management:
            if not self.plan_token:
                self.summary.set_text(tr("Could not load configuration."))
                self.set_busy(False)
                return
            self.operation_progress = self.summary.set_text
            def completed(data, error):
                self.operation_progress = None
                self.set_busy(False)
                if data:
                    self.current_profile = data["profile"]
                    self.summary.set_text(self.operation_result(data, "Selection applied."))
                    self.query(["status"], lambda state, err: self.show_desktop_status(state) if state else None)
                    self.refresh_inventory()
                else:
                    self.summary.set_text(error)
                    self.details.set_text(error)
                    self.details_expander.set_expanded(True)
            self.query(["desktop", "apply", "--polkit", "--confirm", self.plan_token,
                        *selection, *(["--install"] if install else [])], completed)
            return
        helper = "/usr/lib/opiarch/" + ("install-desktop" if install else "apply-desktop")
        try:
            proc = Gio.Subprocess.new(["/usr/bin/pkexec", helper, *selection],
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
            def done(p, result):
                try:
                    _, out, err = p.communicate_utf8_finish(result)
                    details = "\n".join(s for s in (out, err) if s)
                    self.details.set_text(details)
                    if p.get_successful():
                        self.current_profile = selection[1]
                    self.summary.set_text(tr("Profile applied. Reboot when ready.") if p.get_successful()
                                          else error_message(details, tr, p.get_exit_status() if p.get_if_exited() else None))
                except GLib.Error as exc:
                    self.summary.set_text(error_message(str(exc), tr))
                    self.details.set_text(str(exc))
                finally:
                    self.set_busy(False)
                    self.refresh_inventory()
            proc.communicate_utf8_async(None, None, done)
        except GLib.Error as exc:
            self.summary.set_text(error_message(str(exc), tr))
            self.details.set_text(str(exc))
            self.set_busy(False)

    def bytes_label(self, size):
        if not isinstance(size, int):
            return self.tr("Unknown")
        base, unit = (1024**3, "GiB") if size >= 1024**3 else (1024**2, "MiB")
        return f"{size / base:.1f} {self.tr(unit)}"

    def local_time(self, value):
        if not value:
            return self.tr("Unknown")
        try:
            local = datetime.fromisoformat(value).astimezone()
        except ValueError:
            return value
        return local.strftime("%d.%m.%Y %H:%M %Z" if self.language() == "ru" else "%Y-%m-%d %H:%M %Z")

    def operation_result(self, data, message):
        notices = [self.tr(message)]
        if data.get("snapshot_id"):
            notices.append(self.tr("Snapshot") + " · " + data["snapshot_id"])
        if data.get("requires_reboot"):
            notices.append(self.tr("Restart to activate updated system components."))
        elif data.get("session_restart"):
            notices.append(self.tr("The selected environment will be active at the next boot."))
        return "\n".join(notices)

    def show_performance(self, page, data):
        tr = self.tr
        axes = ("Processor", "Memory", "Temperature", "Frequency", "Storage activity", "Network activity")
        if not hasattr(self, "performance_view"):
            self.performance_view = {}
            self.performance_latest = {}
            cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=12,
                                row_spacing=12, min_children_per_line=1, max_children_per_line=2)
            for name in axes:
                group = Adw.PreferencesGroup(title=tr(name), width_request=215)
                bars = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1, height_request=24)
                series = []
                for _ in range(18):
                    bar = Gtk.ProgressBar(orientation=Gtk.Orientation.VERTICAL, inverted=True, hexpand=True)
                    bars.append(bar)
                    series.append(bar)
                row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                value = self.label(tr("Unknown"))
                row.append(value)
                row.append(bars)
                group.add(row)
                cards.append(group)
                self.performance_view[name] = (value, series, [])
            page.append(cards)
            page.append(self.label(tr("Samples every 4 seconds · last 72 seconds")))
            self.governors = self.label("")
            page.append(self.governors)
            self.module_button(page, "Performance profiles", self.performance_profiles)
            self.module_button(page, "Custom performance settings", self.performance_custom)
            self.module_button(page, "Screen and power settings", self.performance_session)
            self.module_button(page, "Extended performance diagnostics", lambda: self.query(
                ["performance", "diagnostics"], lambda state, err: self.notice(self.format_data(state) if state else err)))
            self.module_button(page, "Graphics and media diagnostics", lambda: self.query(
                ["performance", "media"], lambda state, err: self.notice(self.format_data(state) if state else err)))
            self.module_button(page, "Short CPU benchmark", self.performance_benchmark)
            self.performance_details = self.label("")
            self.performance_expander = Gtk.Expander(label=tr("Details"), child=self.performance_details)
            self.performance_expander.connect("notify::expanded", lambda *_: self.render_performance_details())
            page.append(self.performance_expander)
        self.performance_latest = data
        def sensor_name(name):
            value = name.lower()
            if "gpu" in value or "mali" in value:
                return "GPU"
            if "cpu" in value or value.startswith("policy"):
                return "CPU"
            return name
        governors = [f'{sensor_name(name)}: {row["current"]["governor"]}' for name, row in data.get("controls", {}).items()
                     if row.get("current", {}).get("governor")]
        self.governors.set_text(tr("Configured profile") + " · " + tr(data.get("profile") or "Unknown") + "\n" +
                                tr("Active governors") + " · " + (" · ".join(governors) or tr("Unknown")))
        memory = data.get("memory") or {}
        zones = [z for z in data.get("thermal", []) if isinstance(z.get("temperature_millic"), int)]
        hot = max(zones, key=lambda z: z["temperature_millic"]) if zones else None
        sensors = {k: v for k, v in data.get("controls", {}).items() if v.get("current_frequency")}
        frequencies = {k: v["current_frequency"] / (1000 if v["unit"] == "kHz" else 1000000)
                       for k, v in sensors.items()}
        current_frequencies = " · ".join(f"{sensor_name(key)} {value:.0f} {tr('MHz')}" for key, value in frequencies.items())
        def formatted(value, unit):
            if unit == "B/s" and value >= 1024:
                divisor, unit = (1024**2, "MiB/s") if value >= 1024**2 else (1024, "KiB/s")
                value /= divisor
            return f"{value:.1f} {tr(unit)}"
        measures = {
            "Processor": (data.get("cpu_usage_percent"), 100, "%"),
            "Memory": ((memory.get("used") or 0) / memory["total"] * 100 if memory.get("total") else None, 100, "%"),
            "Temperature": (hot["temperature_millic"] / 1000 if hot else None, 100, "°C"),
            "Frequency": (max(frequencies.values()) if frequencies else None, 0, "MHz"),
            "Storage activity": (sum(sum(row.values()) for row in data["storage_activity"].values()) if "storage_activity" in data else None, 0, "B/s"),
            "Network activity": (sum(sum(row.values()) for row in data["network_activity"].values()) if "network_activity" in data else None, 0, "B/s"),
        }
        for name, (amount, limit, unit) in measures.items():
            label, bars, series = self.performance_view[name]
            message = tr("Unknown") if amount is None else formatted(amount, unit)
            if name == "Frequency" and current_frequencies:
                message = current_frequencies
            elif name == "Temperature" and hot:
                message = f'{sensor_name(hot["type"] or hot["sensor"])} · {message}'
            label.set_text(message)
            series.append(amount)
            del series[:-len(bars)]
            visible = [item for item in series if item is not None]
            peak = limit or max(visible, default=1) or 1
            if visible:
                span = f"{formatted(min(visible), unit)} / {formatted(max(visible), unit)}"
                scale_hint = f"  (0–{limit} {tr(unit)})" if limit else ""
                label.set_text(message + "\n" + tr("Minimum / maximum") + " · " + span + scale_hint)
            for index, bar in enumerate(bars):
                item = series[index - (len(bars) - len(series))] if index >= len(bars) - len(series) else None
                bar.set_fraction(min(1, max(0, item / peak)) if item is not None else 0)
        self.render_performance_details()
        if hot:
            self.performance_warning(hot, data.get("warning_c", 80))

    def render_performance_details(self):
        if not self.performance_expander.get_expanded():
            return
        data = self.performance_latest
        self.performance_details.set_text(self.format_data({name: data[name] for name in (
            "profile", "cpu_cores_percent", "controls", "zram", "swappiness", "pressure", "thermal", "cooling", "fans",
            "throttle_counters", "root_free_bytes", "nvme_temperatures", "process_count", "power_supplies",
            "sleep_modes", "memory_sleep_modes", "backlights"
        ) if name in data}))

    def performance_warning(self, row, threshold):
        if row["temperature_millic"] < (threshold - 5) * 1000:
            self.temperature_warned = False
        if row["temperature_millic"] < threshold * 1000 or getattr(self, "temperature_warned", False):
            return
        import datetime
        self.temperature_warned = True
        title = self.tr("High temperature")
        body = f'{row["type"] or row["sensor"]} · {row["temperature_millic"] / 1000:.1f} °C'
        notification = Gio.Notification.new(title)
        notification.set_body(body)
        self.send_notification("opiarch-temperature", notification)
        history = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "opiarch/thermal-events.json"
        try:
            previous = json.loads(history.read_text()) if history.is_file() else []
            history.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            import tempfile
            with tempfile.NamedTemporaryFile(mode="w", dir=history.parent, delete=False) as out:
                previous = previous if isinstance(previous, list) else []
                json.dump((previous + [{"created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                                         "sensor": row["sensor"], "temperature_millic": row["temperature_millic"]}])[-40:], out)
                out.flush()
                os.replace(out.name, history)
        except (OSError, ValueError):
            pass

    def performance_change(self, preset, values=None):
        args = ["--preset", preset]
        if values is not None:
            args += ["--settings", json.dumps(values)]
        def reviewed(plan, error):
            if not plan:
                self.notice(error)
                return
            def apply():
                if self.busy:
                    return
                self.set_busy(True)
                def complete(result, err):
                    self.set_busy(False)
                    self.notice(self.operation_result(result, "Setting applied.") if result else err)
                self.query(["performance", "apply", *args, "--confirm", plan["plan_token"], "--polkit"], complete)
            self.prompt("Apply performance settings?", self.format_data({key: value for key, value in plan.items()
                         if key != "plan_token"}), apply)
        self.query(["performance", "plan", *args], reviewed)

    def performance_profiles(self):
        names = ("power-saver", "balanced", "performance", "server", "default")
        choices = Gtk.DropDown.new_from_strings([self.tr(name) for name in names])
        selected = self.performance_latest.get("profile")
        if selected in names:
            choices.set_selected(names.index(selected))
        self.prompt("Performance profiles", "Choose a profile to review before applying.",
                    lambda: self.performance_change(names[choices.get_selected()]), choices)

    def performance_custom(self):
        devices = self.performance_latest.get("controls", {})
        targets = [(key, field) for key, row in devices.items() for field in row["current"]]
        targets += [("memory", "swappiness"), ("thermal", "warning_c"),
                    ("zram", "mode"), ("zram", "size_mib"), ("zram", "algorithm"), ("zram", "priority")]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        selection = Gtk.DropDown.new_from_strings([key + " · " + self.field_title(field) for key, field in targets])
        current = self.label("")
        entry = Gtk.Entry(placeholder_text=self.tr("New value"))
        def selected(*_):
            key, field = targets[selection.get_selected()]
            row = devices.get(key, {})
            supported = (row.get("governors") if field == "governor" else row.get("schedulers") if field == "scheduler"
                         else row.get("frequencies") or row.get("limits"))
            value = row.get("current", {}).get(field)
            if field == "mode":
                supported = ("automatic", "minimal", "balanced")
            if field == "algorithm":
                supported = self.performance_latest.get("zram", {}).get("zram0", {}).get("algorithms")
            current.set_text(self.tr("Current") + " · " + (str(value) if value is not None else self.tr("Unknown"))
                             + ("\n" + ", ".join(map(str, supported)) if supported else ""))
        selection.connect("notify::selected", selected)
        selected()
        for widget in (selection, current, entry):
            box.append(widget)
        def submit():
            key, field = targets[selection.get_selected()]
            raw = entry.get_text().strip()
            numeric = int(raw) if raw.isdecimal() and len(raw) <= 12 else None
            if key == "zram":
                current_zram = self.performance_latest.get("zram", {}).get("zram0", {})
                amount = (current_zram.get("size_bytes") or 0) // 1024**2
                value = {"mode": "custom", "size_mib": amount, "priority": current_zram.get("swap_priority") or 100}
                if field == "mode":
                    value = {"mode": raw}
                else:
                    value[field] = raw if field == "algorithm" else numeric
                values = {"zram": value}
            elif key in ("memory", "thermal"):
                values = {field: numeric}
            else:
                values = {"devices": {key: {field: numeric if field in {"minimum", "maximum", "brightness"} else raw}}}
            self.performance_change("custom", values)
        self.prompt("Custom performance settings", "Change one setting and review the plan.", submit, box)

    def performance_session(self):
        def show(data, error):
            if not data or not data["session_settings"]:
                self.notice(error or self.tr("Use the desktop's native screen and power settings."))
                return
            keys = list(data["session_settings"])
            fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            select = Gtk.DropDown.new_from_strings([self.field_title(k) for k in keys])
            value = Gtk.Entry(placeholder_text=self.tr("New value"))
            fields.append(select)
            fields.append(value)
            def submit():
                args = ["--setting", keys[select.get_selected()], "--value", value.get_text()]
                def review(plan, err):
                    if not plan:
                        self.notice(err)
                        return
                    self.prompt("Apply performance settings?", self.format_data(plan),
                                lambda: self.query(["performance", "session", *args, "--confirm", plan["plan_token"]],
                                                   lambda result, err: self.notice(self.tr("Setting applied.") if result else err)))
                self.query(["performance", "session", *args], review)
            self.prompt("Screen and power settings", "Idle and lock delay use seconds. Power button accepts interactive or nothing.",
                        submit, fields)
        self.query(["performance", "session"], show)

    def performance_benchmark(self):
        def go():
            try:
                proc = Gio.Subprocess.new([MANAGEMENT, "--json", "performance", "benchmark", "--seconds", "3"],
                                          Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error:
                self.notice(self.tr("Unavailable"))
                return
            dialog = self.dialog(self.tr("Short CPU benchmark"), self.tr("Working…"))
            dialog.add_response("cancel", self.tr("Cancel"))
            dialog.set_close_response("cancel")
            cancelled = False
            def cancel(*_):
                nonlocal cancelled
                cancelled = True
                proc.force_exit()
            dialog.connect("response", cancel)
            dialog.present()
            def complete(p, result):
                try:
                    _, out, _ = p.communicate_utf8_finish(result)
                    state = json.loads(out or "{}")
                except (GLib.Error, ValueError):
                    state = {}
                if not cancelled:
                    dialog.destroy()
                    self.notice(self.format_data(state["data"]) if state.get("ok") else self.tr("Unavailable"))
            proc.communicate_utf8_async(None, None, complete)
        self.prompt("Short CPU benchmark", "Run a three-second CPU test? Stop it if temperature rises.",
                    go)

    def rtc_finished(self, result, error):
        self.notice(self.tr("Hardware clock verified.") if result else error)
        if result:
            self.refresh_module("regional")

    def backup_controls(self, page, data):
        tr = self.tr
        profile_ids = ("system", "home", "complete", "custom")
        profile_labels = ("System backup", "Home backup", "Complete backup", "Custom backup")
        group = Adw.PreferencesGroup(title=tr("Backup protection"))
        page.append(group)
        self.row(group, tr("Backup schedule"), tr("Enabled") if data["scheduled"] else tr("Disabled"))
        for label, key in (("Last successful backup", "last_success"), ("Last backup error", "last_error"),
                           ("Next backup", "next_run")):
            if data.get(key):
                self.row(group, tr(label), data[key])
        feedback = self.label("")
        page.append(feedback)

        def run(args, finish=None):
            if self.busy:
                return
            self.set_busy(True)
            self.operation_progress = feedback.set_text
            feedback.set_text(tr("Working…"))

            def completed(result, error):
                self.operation_progress = None
                self.set_busy(False)
                feedback.set_text(error)
                if result is not None:
                    if finish:
                        finish(result)
                    else:
                        self.notice(self.format_data(result))

            self.query(["backup", *args, "--polkit"], completed)

        def confirm(operation, reviewed, args=()):
            details = self.format_data({k: v for k, v in reviewed.items() if k != "plan_token"})
            if reviewed.get("destination", {}).get("separate_device") is False:
                details += "\n" + tr("Repository may share the source device.")
            self.prompt("Review backup action", details, lambda: run(
                [operation, *args, "--confirm", reviewed["plan_token"]],
                lambda result: (self.refresh_module("backup"), self.notice(self.format_data(result)))))

        def configure():
            fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            profiles = Gtk.DropDown.new_from_strings([tr(name) for name in profile_labels])
            profiles.set_selected(2)
            fields.append(profiles)

            def field(label, default=""):
                entry = Gtk.Entry(placeholder_text=tr(label), text=default)
                fields.append(entry)
                return entry

            dest = field("Destination path or SFTP URL")
            mount = field("Mount point")
            identity = field("Mount UUID or network source")
            target = field("Private restore directory", "/var/lib/opiarch/backup-restore")
            custom = field("Custom directories, separated by commas")

            def review():
                settings = {"profile": profile_ids[profiles.get_selected()], "destination": dest.get_text(),
                            "mount": mount.get_text() or None, "mount_identity": identity.get_text() or None,
                            "password_file": "/etc/opiarch/backup-credentials/password",
                            "restore_directory": target.get_text(),
                            "paths": [p.strip() for p in custom.get_text().split(",") if p.strip()]}
                args = ["--settings", json.dumps(settings)]
                run(["configure", *args], lambda result: confirm("configure", result, args))

            self.prompt("Configure external backup",
                        "Choose a profile and destination. Provision the private credential file separately.",
                        review, fields)

        if data["available"]:
            self.module_button(page, "Configure external backup", configure)
        if not data["available"] or not data["configured"]:
            page.append(self.label(tr("Backup tool or configuration missing")))
            return
        self.module_button(page, "Review repository", lambda: run(["destinations"]))
        for operation, title in (("init", "Initialize encrypted repository"), ("create", "Create external backup")):
            self.module_button(page, title, lambda op=operation: run(
                ["plan"], lambda result: confirm(op, result)))
        for operation, title in (("list", "List backups"), ("verify", "Verify backup repository"),
                                 ("history", "Backup history"), ("retention-plan", "Review retention")):
            self.module_button(page, title, lambda op=operation: run([op]))
        self.module_button(page, "Remove expired backups", lambda: run(
            ["retention-plan"], lambda result: confirm("forget", result)))
        self.module_button(page, "Free backup repository space", lambda: run(
            ["prune"], lambda result: confirm("prune", result)))

        def inspect():
            fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            ident = Gtk.Entry(placeholder_text=tr("Snapshot ID"), max_length=64)
            path = Gtk.Entry(placeholder_text=tr("Archived file or directory"))
            fields.append(ident)
            fields.append(path)

            def select(operation):
                args = ["--snapshot", ident.get_text()]
                if path.get_text():
                    args += ["--path", path.get_text()]
                if operation == "browse":
                    run([operation, *args])
                else:
                    if operation == "protect":
                        args = args[:2]
                    plan = "restore-plan" if operation == "restore" else operation
                    run([plan, *args], lambda result: confirm(operation, result, args))

            dialog = self.dialog(tr("Inspect or restore backup"),
                                 tr("Use a full snapshot identifier and path from the archive listing."), fields)
            for operation, label in (("browse", "Browse archive"), ("restore", "Restore to a new directory"),
                                     ("protect", "Keep a backup"), ("cancel", "Cancel")):
                dialog.add_response(operation, tr(label))
            dialog.set_close_response("cancel")
            dialog.connect("response", lambda _, op: select(op) if op != "cancel" else None)
            dialog.present()

        def schedule():
            fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            periods = ("off", "daily", "weekly", "monthly")
            period = Gtk.DropDown.new_from_strings([tr(word) for word in ("Disabled", "Daily", "Weekly", "Monthly")])
            clock = Gtk.Entry(placeholder_text=tr("Time in HH:MM"), text="03:00", max_length=5)
            fields.append(period)
            fields.append(clock)

            def selected():
                if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock.get_text()):
                    self.notice(tr("Time in HH:MM"))
                    return
                hours, minutes = map(int, clock.get_text().split(":"))
                args = ["--value", periods[period.get_selected()], "--seconds", str(hours * 3600 + minutes * 60)]
                run(["schedule", *args], lambda result: confirm("schedule", result, args))

            self.prompt("Backup schedule", "Time in HH:MM", selected, fields)

        self.module_button(page, "Inspect or restore backup", inspect)
        self.module_button(page, "Backup schedule", schedule)

    def snapshot_controls(self, page, data):
        tr = self.tr
        if not data.get("available"):
            reason = data.get("message") or {}
            page.append(self.label(reason.get(self.language()) or tr("Unavailable")))
            return
        note = self.label(tr("System snapshots keep user data separate. Keep an independent backup."))
        page.append(note)
        buttons = []
        chooser = None
        def completed(result, error):
            self.set_busy(False)
            self.refresh_module("snapshots")
            if result is None:
                self.notice(error)
            else:
                message = tr("Recovery action completed.")
                if result.get("requires_reboot"):
                    message += "\n" + tr("Restart to use the selected boot entry.")
                self.notice(message)
        def run(args):
            if self.busy:
                return
            self.set_busy(True)
            if chooser is not None:
                chooser.set_sensitive(False)
            for button in buttons:
                button.set_sensitive(False)
            self.query(["snapshots", *args], completed)
        def new_snapshot():
            fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            name = Gtk.Entry(placeholder_text=tr("Snapshot name"), max_length=80)
            desc = Gtk.Entry(placeholder_text=tr("Description"), max_length=240)
            fields.append(name)
            fields.append(desc)
            self.prompt("Create recovery point", "Create a read-only system snapshot and save its boot files?",
                        lambda: run(["create", "--title", name.get_text(),
                                     "--description", desc.get_text(), "--polkit"]), fields)
        buttons.append(self.module_button(page, "Create recovery point", new_snapshot))
        group = Adw.PreferencesGroup(title=tr("State"))
        self.row(group, tr("Free storage"), self.bytes_label(data.get("free_bytes")))
        page.append(group)
        pending = data.get("pending") or {}
        review = data.get("boot_review")
        recovery = Adw.PreferencesGroup(title=tr("Recovery"))
        self.row(recovery, tr("Active root"), data.get("root_volume") or tr("Unknown"))
        self.row(recovery, tr("State"), tr((review or pending).get("state", "None")))
        if review:
            self.row(recovery, tr("Default"), review["default"])
        page.append(recovery)
        if pending:
            buttons.append(self.module_button(page, "Refresh recovery boot details",
                                              lambda: run(["refresh-recovery", "--polkit"])))
        def review_action(action, title):
            common = ["--action", action, "--snapshot", pending["id"]]
            def planned(plan, error):
                if not plan:
                    self.notice(error)
                    return
                fields = {key: plan[key] for key in ("active_root", "default", "original_default")}
                prompt = ("Prepare alternate root and boot files without switching the default boot entry?"
                          if action == "prepare-recovery" else "Apply this recovery action?")
                self.prompt(title, tr(prompt) + "\n" + self.format_data(fields),
                            lambda: run(["apply", *common, "--confirm", plan["plan_token"], "--polkit"]))
            self.query(["snapshots", "plan", *common], planned)
        if data.get("prepare_review") and data.get("root_volume") == "@":
            title = "Prepare recovery on this device"
            buttons.append(self.module_button(page, title, lambda: review_action("prepare-recovery", title)))
        for action, title in (
            ("boot-recovery", "Boot recovery on next restart"), ("confirm-boot", "Confirm recovered system"),
            ("boot-original", "Boot original system on next restart"), ("finish-recovery", "Finish recovery"), ("cancel-prepared", "Cancel prepared recovery"),
        ):
            if action in (review or {}).get("actions", []):
                buttons.append(self.module_button(page, title, lambda a=action, t=title: review_action(a, t)))
        if data.get("recovery_history"):
            expander = Gtk.Expander(label=tr("Recovery history"))
            expander.set_child(self.label(self.format_data(data["recovery_history"])))
            page.append(expander)
        points = data["snapshots"]
        if not points:
            return
        chooser = Gtk.DropDown.new_from_strings([
            ("🔒 " if point["protected"] else "") +
            f'{point["title"] or point["id"]} · {self.local_time(point["created_at"])}' for point in points])
        self.snapshot_selection = getattr(self, "snapshot_selection", None)
        chooser.set_selected(next((index for index, row in enumerate(points)
                                   if row["id"] == self.snapshot_selection), 0))
        page.append(chooser)
        details = self.label("")
        info = Gtk.Expander(label=tr("Details"), child=details)
        page.append(info)
        def selection_changed(*_):
            point = points[chooser.get_selected()]
            self.snapshot_selection = point["id"]
            protect.set_label(tr("Remove protection" if point["protected"] else "Protect"))
            in_use = pending.get("id") == point["id"]
            delete.set_sensitive(not point["protected"] and not in_use)
            delete.set_tooltip_text(tr("This snapshot is used by recovery.") if in_use else
                                    tr("Remove protection before deleting.") if point["protected"] else None)
            schedule.set_sensitive(not pending)
            cancel.set_sensitive(in_use and not pending.get("staged") and pending.get("state") != "preparing")
            fields = ("description", "type", "kernel", "system_build", "protected", "read_only",
                      "boot_bytes", "transaction", "id")
            details.set_text(self.format_data({key: point[key] for key in fields if key in point}))
        def change(action, header, body):
            point = points[chooser.get_selected()]
            common = ["--action", action, "--snapshot", point["id"]]
            if action == "protect":
                common += ["--value", "off" if point["protected"] else "on"]
            def reviewed(plan, error):
                if plan is None:
                    self.notice(error)
                    return
                dialog = self.prompt(header, tr(body) + "\n" + self.format_data(plan["point"]),
                                     lambda: run(["apply", *common, "--confirm", plan["plan_token"], "--polkit"]))
                if action == "delete":
                    dialog.set_response_appearance("apply", Adw.ResponseAppearance.DESTRUCTIVE)
            self.query(["snapshots", "plan", *common], reviewed)
        protect = self.module_button(page, "Protect", lambda: change(
            "protect", protect.get_label(), "Protected snapshots are kept during automatic cleanup."))
        delete = self.module_button(page, "Delete selected snapshot", lambda: change(
            "delete", "Delete selected snapshot", "This will remove the selected recovery point."))
        schedule = self.module_button(page, "Schedule offline recovery", lambda: change(
            "restore", "Schedule offline recovery", "Preparing a plan does not change the running system."))
        cancel = self.module_button(page, "Cancel scheduled recovery", lambda: change(
            "cancel", "Cancel scheduled recovery", "Cancel the request before starting offline recovery."))
        buttons.extend((protect, delete, schedule, cancel))
        chooser.connect("notify::selected", selection_changed)
        selection_changed()

    def update_controls(self, page, data):
        tr = self.tr
        state = data.get("last_review")
        group = Adw.PreferencesGroup(title=tr("System updates"))
        page.append(group)
        checked = data.get("checked_at")
        self.row(group, tr("Last successful check"), self.local_time(checked) if checked else tr("Not checked yet"))
        if last_error := data.get("last_failed_check"):
            diagnostic = last_error["error"]
            message = (diagnostic.get("detail") or diagnostic["message"])[self.language()]
            self.row(group, tr("Last failed check"), self.local_time(last_error["checked_at"]) + " · " + message)
        availability = (state["count"] or tr("No updates available")) if state else (
            tr("Review again to update.") if checked else tr("Unknown"))
        self.row(group, tr("Available updates"), availability)
        self.row(group, tr("Download size"), self.bytes_label(state.get("download_bytes")) if state else tr("Unknown"))
        message = self.label("")
        buttons = []
        def run(arguments, finish):
            if self.busy or "updates" in self.reading:
                return
            self.set_busy(True)
            self.reading.add("updates")
            for button in buttons:
                button.set_sensitive(False)
            message.set_text(tr("Working…"))
            self.operation_progress = message.set_text
            def completed(result, error):
                self.operation_progress = None
                self.reading.discard("updates")
                self.set_busy(False)
                for button in buttons:
                    button.set_sensitive(True)
                if result is None:
                    message.set_text(error)
                else:
                    finish(result)
            self.query(["updates", *arguments], completed)
        buttons.append(self.module_button(page, "Check for updates", lambda: run(
            ["check"], lambda result: self.refresh_module("updates"))))
        def history():
            self.query(["updates", "history"], lambda result, err: self.notice(self.format_data(
                result["history"]) if result and result["available"] else err or tr("Unavailable")))
        buttons.append(self.module_button(page, "Transaction history", history))
        managed = data.get("managed_repository") or {}
        active = managed.get("active")
        channels = Adw.ExpanderRow(title=tr("OpiArch repository"),
                                  subtitle=f"{active['channel']} · {active['generation']}" if active else
                                  tr("No managed repository configured"))
        group.add(channels)
        if active:
            channels.add_row(Adw.ActionRow(title=tr("Verified author and database"),
                                           subtitle=active["fingerprint"], use_markup=False))
        def review_channel(channel):
            arguments = ["--channel", channel]
            def confirm(result):
                target = result["target"]
                details = (f"{target['channel']} · {target['generation']}\n{target['fingerprint']}\n"
                           if target else "")
                details += tr("Only the OpiArch repository configuration will change. Packages are unchanged.")
                self.prompt("Apply repository configuration?", details, lambda: run(
                    ["repository-apply", *arguments, "--polkit", "--confirm", result["plan_token"]],
                    lambda _: self.refresh_module("updates")))
                message.set_text("")
            run(["repository-plan", *arguments], confirm)
        for channel, title in (("stable", "Review stable channel"), ("testing", "Review testing channel"),
                               ("disabled", "Disable OpiArch repository")):
            if channel == "disabled" and not active:
                continue
            row = Adw.ActionRow(title=tr(title))
            button = Gtk.Button(label=tr("Review"), valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _, chosen=channel: review_channel(chosen))
            row.add_suffix(button)
            channels.add_row(row)
            buttons.append(button)
        notification_row = Adw.ExpanderRow(title=tr("Update notifications"))
        group.add(notification_row)
        def notification_status(result, error):
            periods = result["periods"] if result else []
            notification_row.set_subtitle(error or ", ".join(tr({"daily": "Daily", "weekly": "Weekly"}[period])
                                           for period in periods) or tr("Disabled"))
        self.query(["updates", "notifications"], notification_status)
        for value, label in (("disabled", "Disabled"), ("daily", "Daily"), ("weekly", "Weekly")):
            row = Adw.ActionRow(title=tr(label))
            button = Gtk.Button(label=tr("Apply"), valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _, selected=value: run(
                ["notifications", "--value", selected], lambda result: (
                    message.set_text(""), notification_status(result, None))))
            row.add_suffix(button)
            notification_row.add_row(row)
            buttons.append(button)
        if state and state["count"]:
            def apply():
                self.prompt("Install a full system update?", "All packages in the reviewed update will be processed with signature verification.",
                            lambda: run(["apply", "--polkit", "--confirm", state["plan_token"]],
                                        lambda result: self.update_success(result)))
            button = self.module_button(page, "Review and update", apply)
            button.set_sensitive(not data.get("transaction_pending"))
            buttons.append(button)
            entries = Adw.ExpanderRow(title=tr("Available updates"))
            group.add(entries)
            for item in state["packages"]:
                row = Adw.ActionRow(title=item["package"], use_markup=False, subtitle=(
                    (item.get("installed") or tr("None")) + " → " + item["available"] + " · " +
                    " · ".join((item.get("repository", ""), self.bytes_label(item.get("download_bytes")),
                                 tr({"arch-arm": "Arch Linux ARM", "opiarch": "OpiArch", "desktop": "Desktop packages",
                                     "firmware": "Firmware packages", "bootloader": "Bootloader packages",
                                     "kernel": "Kernel", "control-center": "Control Center"}.get(
                                         item.get("category"), "Unknown"))))))
                link = Gtk.Button(label=tr("Changes"), valign=Gtk.Align.CENTER)
                if item.get("changelog"):
                    link.connect("clicked", lambda _, changes=item["changelog"]: self.notice(changes))
                else:
                    link.connect("clicked", lambda _, name=item["package"]: self.package_changes(name))
                row.add_suffix(link)
                entries.add_row(row)
        page.append(message)

    def update_success(self, result):
        self.refresh_module("updates")
        self.notice(self.operation_result(result, "System updated."))

    def package_changes(self, name):
        def show(result, error):
            if not result:
                self.notice(error)
                return
            url = result["upstream_url"]
            link = Gtk.LinkButton(uri=url, label=self.tr("Upstream")) if url else None
            dialog = self.dialog(name, result["changelog"] or self.tr("No packaged changelog is available."), link)
            dialog.add_response("close", self.tr("Back"))
            dialog.present()
        self.query(["updates", "changelog", "--package", name], show)

    def refresh_inventory(self):
        self.refresh_button.set_sensitive(False)
        self.query(["inventory"], self.show_inventory)

    def show_inventory(self, data, error):
        tr = self.tr
        while self.system_info.get_first_child():
            self.system_info.remove(self.system_info.get_first_child())
        self.refresh_button.set_sensitive(True)
        if not data:
            self.system_info.append(self.label(tr("Could not read system information.") + "\n" + error))
            return
        def value(v):
            return tr(str(v)) if v is not None else tr("Unknown")
        def size(n, power, unit):
            return f"{n / 1024**power:.2f} {tr(unit)}" if n is not None else tr("Unknown")
        status = Adw.PreferencesGroup(title=tr("About OpiArch"))
        self.system_info.append(status)
        for label, key in (("Operating system", "os_name"), ("System version", "os_version"),
                           ("Branding package", "branding_version"),
                           ("Installed U-Boot package", "bootloader_package_version"),
                           ("Running U-Boot", "bootloader_running_version")):
            self.row(status, tr(label), value(data.get(key)))
        spi = data.get("spi_writes_enabled")
        self.row(status, tr("SPI write access"),
                 tr({True: "Allowed", False: "Blocked"}.get(spi, "Unknown")))
        self.row(status, tr("Desktop profile"), tr(self.current_profile))
        for name, key in (("Board","board"), ("Kernel","kernel"), ("Architecture","architecture"), ("Hostname","hostname")):
            self.row(status, tr(name), value(data.get(key)))
        self.row(status, tr("RAM"), size(data.get("memory_bytes", {}).get("MemTotal"), 3, "GiB"))
        if self.has_management:
            seconds = data.get("uptime_seconds")
            if isinstance(seconds, (int, float)):
                days, remaining = divmod(int(seconds), 86400)
                hours, minutes = divmod(remaining // 60, 60)
                elapsed = (f"{days} {tr('Days')} " if days else "") + f"{hours:02}:{minutes:02}"
                self.row(status, tr("Uptime"), elapsed)
            self.row(status, tr("Image source commit"), value(data.get("image_commit")))
            self.row(status, tr("Installed update source commit"), value(data.get("update_commit")))
            self.row(status, tr("Installed Management package"), value(data.get("management_package_version")))
            self.row(status, tr("Device Tree compatible"), self.format_data(data.get("dt_compatible")))
            self.row(status, tr("CPU"), self.format_data(data.get("cpu")))
            for mount_key in ("root_mount", "boot_mount"):
                self.row(status, tr(mount_key.replace("_", " ").capitalize()),
                         self.format_data(data.get(mount_key)))
            self.row(status, tr("Swap"), size(data.get("memory_bytes", {}).get("SwapTotal"), 3, "GiB"))

        storage = Adw.PreferencesGroup(title=tr("Storage and performance"))
        self.system_info.append(storage)
        disk = data.get("root", {})
        self.row(storage, tr("Root filesystem"), value(disk.get("filesystem")))
        self.row(storage, tr("Free storage"), size(disk.get("free_bytes"), 3, "GiB"))
        self.row(storage, "ZRAM", ", ".join(z["device"] + ": " + size(z.get("bytes"), 2, "MiB")
                 for z in data.get("zram", [])) or tr("Not detected"))
        self.row(storage, tr("CPU governor"), ", ".join(sorted({g["current"] for g in data.get("governors", []) if g.get("current")})) or tr("Unknown"))
        for zone in data.get("thermal", []):
            self.row(storage, zone["zone"], f'{zone["celsius"]:.1f} °C')
        network = Adw.PreferencesGroup(title=tr("Network and services"))
        self.system_info.append(network)
        for interface in data.get("network", []):
            self.row(network, interface["interface"], value(interface.get("state")))
        for service, enabled in data.get("services_enabled", {}).items():
            self.row(network, service, value(enabled) + " / " + value(data.get("services_active", {}).get(service)))


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Run Control Center as a normal user.")
    App().run()
