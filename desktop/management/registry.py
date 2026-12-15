# SPDX-License-Identifier: GPL-3.0-only
"""Static modules and explicit operation dispatch."""
from dataclasses import dataclass
from pathlib import Path
import os

from . import appearance, backup, boot_edid, connectivity, desktop, installer, devices, diagnostics, display, edid, live_install, media, monitor_config, packages, performance, regional, repository, rtc, snapshots, spi_manager, system, wireless
from .core import Error, SCHEMA_VERSION, VERSION, localized


SEARCH = {
    "system": ("kernel board architecture build RAM uptime mount", "ядро плата архитектура сборка память время"),
    "desktop": ("profile XFCE Phosh Plasma GNOME presets applications", "профиль пресеты программы пакеты"),
    "updates": ("pacman repositories stable testing signatures keyring", "репозитории подписи ключи обновления"),
    "performance": ("CPU GPU governor thermal temperature ZRAM swap power", "температура регулятор питание память подкачка"),
    "storage": ("disk microSD NVMe eMMC USB filesystem migration", "диск раздел файловая система перенос"),
    "snapshots": ("Btrfs backup restore rollback subvolumes", "резервирование откат восстановление подтома"),
    "backup": ("external backup restic usb sftp disaster recovery", "внешние резервные копии usb sftp восстановление"),
    "wireless": ("Wi-Fi Bluetooth firmware AP6256 rfkill", "вайфай блютуз прошивка AP6256"),
    "network": ("Wi-Fi wifi Bluetooth Ethernet SSH DNS route IP MAC", "вайфай блютуз подключение маршруты адрес"),
    "bootloader": ("U-Boot SPI NOR firmware recovery", "прошивка загрузчик восстановление"),
    "appearance": ("wallpaper theme greeting Fastfetch font", "обои тема приветствие шрифт"),
    "diagnostics": ("redacted report export TXT JSON", "обезличенный отчёт диагностика экспорт"),
    "regional": ("language date time RTC clock NTP timezone hostname locale keyboard", "язык дата время RTC часы NTP часовой пояс имя устройства локаль раскладка"),
    "about": ("license version API Git commit upstream documentation", "лицензия версия коммит документация"),
}


@dataclass(frozen=True)
class Module:
    id: str
    en: str
    ru: str
    collector: object
    components: tuple = ()
    extra: tuple = ()

    def metadata(self):
        missing = [path for path in self.components if not Path(path).is_file()]
        return {"id": self.id, "version": 1, "name": localized(self.en, self.ru),
                "available": not missing, "missing_components": missing,
                "search_terms": localized(*SEARCH[self.id]),
                "operations": {"status": "read-only", **dict(self.extra)}}


def about():
    versions = system.pacman_packages()
    inventory = system.inventory(optional=True) or {}
    image_commit = system.image_commit()
    return {"project": "OpiArch", "release_name": inventory.get("os_name") or "OpiArch",
            "system_version": inventory.get("os_version"),
            "stage": inventory.get("os_variant") or ("engineering" if image_commit else None),
            "control_center_version": versions["opiarch-control-center"],
            "backend_version": VERSION, "api_version": SCHEMA_VERSION,
            "branding_version": versions["opiarch-branding"], "architecture": os.uname().machine,
            "image_commit": image_commit, "update_commit": system.update_commit(versions["opiarch-management"]),
            "management_package_version": versions["opiarch-management"],
            "git_commit": image_commit, "build_id": image_commit[:12] if image_commit else None,
            "kernel": os.uname().release, "component_versions": versions, "license": "GPL-3.0-only",
            "logo_status": "working mark",
            "logo": "/usr/share/opiarch/branding/logo.svg",
            "repository": "https://github.com/JstexKU/OpiArch",
            "roadmap": "https://github.com/JstexKU/OpiArch/blob/main/ROADMAP.md",
            "documentation": "https://github.com/JstexKU/OpiArch/tree/main/docs",
            "upstream": ["Arch Linux ARM", "Linux", "U-Boot", "GTK", "Libadwaita"],
            "documentation_ru": "https://github.com/JstexKU/OpiArch/blob/main/README.ru.md",
            "roadmap_ru": "https://github.com/JstexKU/OpiArch/blob/main/ROADMAP.ru.md"}


MODULES = {mod.id: mod for mod in (
    Module("system", "System", "Система", system.system, ("/usr/bin/opiarch-inventory",)),
    Module("desktop", "Desktop and applications", "Окружение и приложения", desktop.status, (desktop.DESKTOP,),
           (("presets", "read-only"), ("plan", "read-only"), ("apply", "admin"))),
    Module("updates", "Updates", "Обновления", system.updates, ("/usr/bin/pacman",),
           (("check", "read-only"), ("history", "read-only"), ("changelog", "read-only"), ("apply", "admin"),
            ("notifications", "user"), ("repository", "read-only"), ("repository-plan", "read-only"), ("repository-apply", "admin"))),
    Module("performance", "Performance and power", "Производительность и питание", performance.status,
           extra=(("media", "read-only"), ("plan", "read-only"), ("apply", "admin"),
                  ("diagnostics", "read-only"), ("benchmark", "user"), ("session", "user"))),
    Module("storage", "Storage", "Накопители", devices.storage,
           extra=(("install-plan", "admin"), ("install-apply", "admin"), ("install-report", "admin"),
                  ("switch-status", "admin"), ("switch-plan", "admin"), ("switch-apply", "admin"),
                  ("live-plan", "read-only"), ("live-apply", "admin"), ("live-report", "admin"))),
    Module("snapshots", "Snapshots and recovery", "Снимки и восстановление", snapshots.status,
           extra=(("plan", "read-only"), ("create", "admin"), ("apply", "admin"), ("refresh-recovery", "admin"))),
    Module("backup", "External backup", "Внешнее резервирование", backup.status,
           extra=(("profiles", "read-only"), *((name, "admin") for name in
                  ("plan", "destinations", "init", "create", "list", "browse", "verify", "restore-plan",
                   "restore", "protect", "unprotect", "retention-plan", "forget", "prune", "schedule", "history", "configure")))),
    Module("network", "Network and connectivity", "Сеть и подключения", devices.network,
           extra=(("scan", "read-only"), ("plan-bluetooth", "read-only"), ("apply-bluetooth", "root"))),
    Module("wireless", "Wi-Fi & Bluetooth", "Wi-Fi и Bluetooth", wireless.status,
           extra=(("catalog", "read-only"), ("plan", "read-only"), ("apply", "admin"))),
    Module("bootloader", "Bootloader and firmware", "Загрузчик и микропрограммы", devices.bootloader,
           ("/usr/bin/opiarch-boot",), (("plan", "read-only"), ("backup", "admin"),
            ("engineering-plan", "root"), ("engineering-authorize", "root"), ("engineering-execute", "root"),
            ("export-backup", "admin"), ("local-plan", "admin"), ("local-authorize", "root"), ("local-execute", "root"),
            ("register", "root"), ("authorization", "root"), ("transaction-plan", "root"), ("execute", "root"))),
    Module("appearance", "Appearance", "Персонализация", appearance.status,
           extra=(("plan", "read-only"), ("apply", "user"), ("display", "read-only"),
                  ("plan-touch", "read-only"), ("apply-touch", "user"), ("plan-display", "read-only"),
                  ("apply-display", "user"), ("keep-display", "user"), ("revert-display", "user"),
                  ("inspect-edid", "read-only"), ("export-edid", "user"), ("import-edid", "user"), ("plan-boot-edid", "admin"), ("apply-boot-edid", "admin"))),
    Module("diagnostics", "Diagnostics", "Диагностика", diagnostics.report,
           extra=(("report", "read-only"), ("export", "user"))),
    Module("regional", "Language, date and time", "Язык, дата и время", system.regional,
           extra=(("plan", "read-only"), ("apply", "root"), ("sync-rtc", "admin"))),
    Module("about", "About OpiArch", "Об OpiArch", about),
)}


def dispatch(module, action, options):
    if module in {"modules", "capabilities"}:
        if action != "status" or options:
            raise Error("INVALID_ARGUMENT")
        return {"modules": [m.metadata() for m in MODULES.values()]}
    entry = MODULES.get(module)
    if entry is None:
        raise Error("INVALID_ARGUMENT")
    metadata = entry.metadata()
    if action not in metadata["operations"]:
        raise Error("UNSUPPORTED")
    if action == "status" and options:
        raise Error("INVALID_ARGUMENT")
    if not metadata["available"]:
        raise Error("NOT_INSTALLED")
    if action == "status" and not options:
        return entry.collector()
    if module == "desktop" and action == "presets" and not options:
        return desktop.presets()
    if module == "desktop" and action in {"plan", "apply"}:
        return (desktop.plan if action == "plan" else desktop.apply)(**options)
    if module == "updates":
        if action == "notifications":
            return packages.notifications(**options)
        if action == "repository" and not options:
            return repository.status()
        if action == "repository-plan":
            return repository.plan(**options)
        if action == "repository-apply":
            return repository.apply(**options)
        if action in {"check", "history"} and not options:
            return (packages.check if action == "check" else packages.history)()
        if action == "changelog":
            return packages.changelog(**options)
        if action == "apply":
            return packages.apply(**options)
    if module == "backup":
        if "settings" in options:
            options = options.copy()
            options["configuration"] = options.pop("settings")
        return backup.request(action, **options)
    if module == "storage" and action in {"install-plan", "install-apply", "install-report"}:
        return installer.request(action, **options)
    if module == "storage" and action in {"switch-status", "switch-plan", "switch-apply"}:
        from . import boot_manager
        return boot_manager.request(action, **options)
    if module == "storage" and action in {"live-plan", "live-apply", "live-report"}:
        return live_install.request(action, **options)
    if module == "snapshots":
        return snapshots.request(action, **options)
    if module == "bootloader":
        return spi_manager.request(action, **options)
    if module == "wireless":
        return wireless.request(action, **options)
    if module == "performance":
        if action in {"media", "diagnostics"} and not options:
            return (media.status if action == "media" else performance.diagnostics)()
        if action == "benchmark":
            return performance.benchmark(**options)
        if action == "session":
            return performance.session_settings(**options)
        if action in {"plan", "apply"}:
            return performance.request(action, **options)
    if module == "appearance" and action == "display" and not options:
        return display.status()
    if module == "appearance" and action in {"plan-display", "apply-display"}:
        return (monitor_config.plan if action == "plan-display" else monitor_config.apply)(**options)
    if module == "appearance" and action in {"keep-display", "revert-display"}:
        return monitor_config.finish(keep=action == "keep-display", **options)
    if module == "appearance" and action in {"plan-boot-edid", "apply-boot-edid"}:
        return boot_edid.request(action, **options)
    if module == "appearance" and action == "inspect-edid":
        return edid.inspect(**options)
    if module == "appearance" and action == "export-edid":
        return edid.export(**options)
    if module == "appearance" and action == "import-edid":
        return edid.import_profile(**options)
    if module == "appearance" and action == "plan-touch":
        return display.plan(**options)
    if module == "appearance" and action == "apply-touch":
        return display.apply(**options)
    if module == "appearance" and action in {"plan", "apply"}:
        return (appearance.plan if action == "plan" else appearance.apply)(**options)
    if module == "network" and action == "scan" and not options:
        return connectivity.scan()
    if module == "network" and action == "plan-bluetooth":
        return devices.plan_bluetooth(**options)
    if module == "network" and action == "apply-bluetooth":
        return devices.apply_bluetooth(**options)
    if module == "regional" and action == "sync-rtc":
        return rtc.request(**options)
    if module == "regional" and action in {"plan", "apply"}:
        return (regional.plan if action == "plan" else regional.apply)(**options)
    if module == "diagnostics" and action in {"report", "export"}:
        fmt = options.get("format", "json")
        report = diagnostics.report()
        rendered = diagnostics.render(report, fmt)
        if action == "export":
            diagnostics.export(options["output"], rendered)
            return {"written": True, "format": fmt, "redacted": True}
        return report if fmt == "json" else {"report": rendered, "redacted": True}
    raise Error("INVALID_ARGUMENT")
