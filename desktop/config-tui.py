#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Permanent local/SSH configuration frontend. Never executes arbitrary shell text."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

LIB = Path("/usr/lib/opiarch")
BIN = Path("/usr/bin")
MANAGEMENT = BIN / "opiarchctl"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    result = importlib.util.module_from_spec(spec)
    loader.exec_module(result)
    return result


# Read-only commands are fixed allowlist entries. No arbitrary shell evaluation.
READ = {
    "system": ("localectl", "status"),
    "time": ("timedatectl", "status"),
    "network": ("nmcli", "device", "status"),
    "routes": ("ip", "route"),
    "bluetooth": ("bluetoothctl", "show"),
    "ssh": ("systemctl", "status", "sshd.service", "--no-pager"),
    "mirrors": ("cat", "/etc/pacman.d/mirrorlist"),
    "inventory": ("opiarch-inventory",),
    "desktop": ("opiarch-desktop", "status"),
    "disks": ("lsblk", "-o", "NAME,SIZE,FSTYPE,TYPE,MOUNTPOINTS"),
    "zram": ("zramctl",),
    "boot": ("opiarch-boot", "status"),
    "spi-layout": ("opiarch-boot", "spi-layout"),
    "migration": ("opiarch-install", "plan"),
    "failed": ("systemctl", "--failed", "--no-pager"),
    "journal": ("journalctl", "-b", "-p", "err", "-n", "100", "--no-pager"),
    "packages": ("pacman", "-Qk", "linux-opiarch", "opiarch-kernel-hooks", "uboot-opiarch"),
    "firmware": ("python", "/usr/lib/opiarch/firmware/check-pacman-paths.py"),
}
WRITE = {
    "rank": ("opiarch-mirrors",),
    "upgrade": ("pacman", "-Syu"),
    "cache": ("pacman", "-Sc"),
    "expand": ("opiarch-storage", "expand"),
    "bt_on": ("bluetoothctl", "power", "on"),
    "bt_off": ("bluetoothctl", "power", "off"),
    "reboot": ("systemctl", "reboot"),
    "poweroff": ("systemctl", "poweroff"),
}


def command(args):
    return [str(BIN / args[0]), *args[1:]]


def boot_guard():
    # Keep the existing backend's full-upgrade policy and refuse a missing boot.
    if subprocess.run(command(("findmnt", "--fstab", "--mountpoint", "/boot")),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run(command(("mountpoint", "-q", "/boot")), check=True)


def remote():
    # A sudo environment may drop SSH_CONNECTION; PTYs are conservatively
    # treated as remote for connection/power warnings.
    try:
        return not re.fullmatch(r"/dev/tty[1-9][0-9]*", os.ttyname(sys.stdin.fileno()))
    except OSError:
        return True


def safe_output(value):
    # Do not let journal entries or external SSIDs inject terminal control codes.
    return "".join(c if c.isprintable() or c in "\n\t" else "?" for c in value)


def parallel_config(text, count):
    if not isinstance(count, int) or not 1 <= count <= 10:
        raise ValueError("ParallelDownloads must be 1..10")
    lines = text.splitlines()
    start = lines.index("[options]")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    matches = [i for i in range(start + 1, end) if re.match(r"^\s*#?\s*ParallelDownloads\s*=", lines[i])]
    if matches:
        lines[matches[0]] = f"ParallelDownloads = {count}"
        for i in reversed(matches[1:]):
            del lines[i]
    else:
        lines.insert(start + 1, f"ParallelDownloads = {count}")
    return "\n".join(lines) + "\n"


class Center:
    def __init__(self, frontend, base, desktop):
        self.frontend = frontend
        self.ui = frontend.Wizard("OpiArch Config")
        self.base = base
        self.desktop = desktop
        self.language_path = Path("/var/lib/opiarch/config-language")
        saved = frontend.read_language(self.language_path)
        self.ui.ru = saved == "ru" if saved else os.environ.get("LANG", "").startswith("ru")

    def tr(self, en, ru):
        return self.ui.tr(en, ru)

    def management(self, *args, timeout=30, stages=None):
        argv = [str(MANAGEMENT), "--json", *args]
        if stages is None:
            result = subprocess.run(argv, stdout=subprocess.PIPE, text=True, timeout=timeout)
            output = result.stdout
        else:
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                for line in process.stderr:
                    label = stages.get(line.removeprefix("OPIARCH_PROGRESS ").strip())
                    if label:
                        print(self.tr(*label), file=sys.stderr, flush=True)
                output, _ = process.communicate(timeout=timeout)
        reply = json.loads(output)
        if not reply["ok"]:
            error = reply["error"]
            message = error.get("detail", error["message"])["ru" if self.ui.ru else "en"]
            if args[:2] == ("storage", "live-apply") and reply["data"]:
                message += "\n\n" + json.dumps(reply["data"], ensure_ascii=False, indent=2)
            raise ValueError(message)
        return reply["data"]

    def managed_view(self, module):
        data = self.management("network", "scan") if module == "network-scan" else self.management(module, "status")
        self.view(module, json.dumps(data, ensure_ascii=False, indent=2))

    def performance_menu(self):
        choice = self.ui.choose(self.tr("Performance and power", "Производительность и питание"), [
            (key, self.tr(en, ru)) for key, en, ru in (
                ("power-saver", "Power Saver", "Энергосбережение"), ("balanced", "Balanced", "Сбалансированный"),
                ("performance", "Performance", "Производительный"), ("server", "Server", "Сервер"),
                ("default", "Restore defaults", "Вернуть штатные настройки"), ("custom", "Custom", "Пользовательский"),
                ("diagnostics", "Diagnostics", "Диагностика"), ("media", "Graphics and media", "Графика и медиа"),
                ("benchmark", "Short CPU benchmark", "Короткий тест CPU"))])
        if not choice:
            return
        if choice in {"diagnostics", "media", "benchmark"}:
            if choice == "benchmark" and not self.ui.confirm(self.tr(
                    "Run a three-second CPU test? Stop it if temperature rises.",
                    "Запустить трёхсекундный тест CPU? Отмените его при росте температуры.")):
                return
            result = self.management("performance", choice, *(["--seconds", "3"] if choice == "benchmark" else []))
        else:
            args = ["--preset", choice]
            if choice == "custom":
                settings = self.ui.dialog("--inputbox", self.tr(
                    'Settings JSON, example {"swappiness":60}', 'Настройки JSON, пример {"swappiness":60}'), "0", "0")
                if not settings:
                    return
                args += ["--settings", settings]
            plan = self.management("performance", "plan", *args)
            self.view(self.tr("Performance plan", "План производительности"),
                      json.dumps({k: v for k, v in plan.items() if k != "plan_token"}, ensure_ascii=False, indent=2))
            if not self.ui.confirm(self.tr("Apply the reviewed settings?", "Применить проверенные настройки?")):
                return
            auth = [] if os.geteuid() == 0 else ["--polkit"]
            result = self.management("performance", "apply", *args, "--confirm", plan["plan_token"], *auth)
        self.view(self.tr("Performance and power", "Производительность и питание"),
                  json.dumps(result, ensure_ascii=False, indent=2))

    def live_migration(self, full=False):
        title = self.tr("Migrate installed system to NVMe or eMMC", "Перенести установленную систему на NVMe или eMMC")
        found = self.management("storage", "live-plan", timeout=None)
        choices = [(item["by_id"][0], f'{item["model"] or "NVMe"} · {item["bytes"]} B · {item["by_id"][0]}')
                   for item in found["targets"]]
        choices.append(("report", self.tr("Last NVMe migration report", "Последний отчёт переноса на NVMe")))
        device = self.ui.choose(title, choices)
        if not device:
            return
        auth = [] if os.geteuid() == 0 else ["--polkit"]
        if device == "report":
            result = self.management("storage", "live-report", *auth, timeout=None)
        else:
            plan = self.management("storage", "live-plan", "--device", device, timeout=None)
            self.view(title, json.dumps({k: v for k, v in plan.items() if k != "plan_token"},
                                       ensure_ascii=False, indent=2))
            if full:
                step = plan.get("install_step")
                if step == "update":
                    if self.ui.confirm(self.tr("Back up and install SPI first. Connect OPIARCH_LEDGER. After reboot reopen Full installation. Disk erase requires separate confirmation.", "Подключите OPIARCH_LEDGER для копии и установки SPI. После перезагрузки снова откройте полную установку. Стирание диска подтверждается отдельно.")):
                        self.dispatch("spi-install")
                    return
                if step not in ("installed", "emmc"):
                    self.view(title, {"occupied": self.tr("Target already partitioned. Check Boot Manager and the migration report. No erase.", "На диске уже есть разделы. Проверьте Boot Manager и отчёт переноса. Стирание отменено."), "restart": self.tr("Restart from microSD and reopen Full installation.", "Перезагрузитесь с microSD и повторно откройте полную установку.")}.get(step, self.tr("SPI state or release signature unverified. Separate migration remains available.", "Состояние SPI или подпись выпуска не подтверждены. Доступен отдельный перенос.")))
                    return
                if step == "installed":
                    self.view(title, self.tr("Verified OpiArch SPI. Skip flashing.", "SPI OpiArch проверен. Прошивка пропускается."))
            if not self.ui.confirm(self.tr("Erase this device and migrate the installed system?",
                                           "Удалить данные на этом накопителе и перенести установленную систему?")):
                return
            stages = {
                "source_capture": ("Capturing the microSD source", "Подготовка снимка microSD"),
                "source_verification": ("Comparing source snapshot metadata and checksums",
                                        "Сверка метаданных и контрольных сумм снимков"),
                "target_verification": ("Checking target identity, mounts and capacity",
                                        "Проверка устройства, точек монтирования и ёмкости цели"),
                "partitioning": ("Partitioning the reviewed target", "Разметка проверенного накопителя"),
                "filesystems": ("Creating filesystems", "Создание файловых систем"),
                "copying": ("Copying and comparing files", "Копирование и сверка файлов"),
                "boot_configuration": ("Configuring boot", "Настройка загрузки"),
                "verification": ("Verifying destination", "Проверка результата"),
            }
            result = self.management("storage", "live-apply", "--device", device, "--confirm", plan["plan_token"],
                                     *auth, timeout=None, stages=stages)
        self.view(title, json.dumps(result, ensure_ascii=False, indent=2))

        if full and result.get("state") == "completed":
            self.view(title, self.tr("Shut down, remove microSD and power on.", "Выключите плату, извлеките microSD и включите питание."))
        if device != "report" and result.get("next_boot") and self.ui.confirm(
                self.tr("Prepare NVMe boot?", "Подготовить загрузку с NVMe?")):
            self.switch_boot("nvme")

    def switch_boot(self, medium=None):
        auth = [] if os.geteuid() == 0 else ["--polkit"]
        title = self.tr("Boot Manager", "Управление загрузкой")
        if not medium:
            status = self.management("storage", "switch-status", *auth)
            self.view(title, status["summary"]["ru" if self.ui.ru else "en"])
            medium = self.ui.choose(title, [("sd", "microSD"), ("nvme", "NVMe (microSD)")])
        if medium not in ("sd", "nvme"):
            return
        args = ["--medium", medium, *auth]
        plan = self.management("storage", "switch-plan", *args, timeout=None)
        self.view(title, plan["summary"]["ru" if self.ui.ru else "en"])
        if self.ui.confirm(self.tr("Change microSD boot menu?", "Изменить меню загрузки microSD?")):
            result = self.management("storage", "switch-apply", *args, "--confirm", plan["plan_token"], timeout=None)
            if result.get("requires_reboot"):
                self.write("reboot")

    def prepare_storage_image(self):
        auth = [] if os.geteuid() == 0 else ["--polkit"]
        scenario = self.ui.choose(self.tr("Installation scenario", "Сценарий установки"), [
            ("keep", self.tr("Continue using microSD", "Продолжить работу с microSD")),
            ("configured", self.tr("Copy a configured offline image", "Скопировать настроенный офлайн-образ")),
            ("clean", self.tr("Prepare a clean offline image", "Подготовить чистый офлайн-образ")),
            ("report", self.tr("Last installation report", "Последний отчёт установки"))])
        if not scenario or scenario == "keep":
            return
        if scenario == "report":
            report = self.management("storage", "install-report", *auth, timeout=None)
        else:
            medium = self.ui.choose(self.tr("Boot profile", "Профиль загрузки"),
                                    [("nvme", "NVMe"), ("emmc", "eMMC")])
            if not medium:
                return
            values = {}
            for key, en, ru, default in (
                ("source", "Source .img filename in /var/lib/opiarch/install", "Имя .img в /var/lib/opiarch/install", ""),
                ("output", "New image filename", "Имя нового файла-образа", "opiarch-target.img"),
                ("sha256", "Trusted SHA256 of source image", "Доверенный SHA256 исходного образа", ""),
                ("size", "Destination size in GiB", "Размер результата в ГиБ", "10"),
                ("boot-mib", "Boot partition size in MiB", "Размер загрузочного раздела в МиБ", "1024"),
            ):
                value = self.ui.dialog("--inputbox", self.tr(en, ru), "0", "0", default)
                if not value:
                    return
                values[key] = value
            args = ["--scenario", scenario, "--medium", medium, *[part for key, value in values.items()
                                                                    for part in ("--" + key, value)]]
            plan = self.management("storage", "install-plan", *args, *auth, timeout=None)
            self.view(self.tr("Installation plan", "План установки"), json.dumps(
                {k: v for k, v in plan.items() if k != "plan_token"}, ensure_ascii=False, indent=2))
            if not self.ui.confirm(self.tr("Prepare this private image?", "Подготовить этот частный образ?")):
                return
            report = self.management("storage", "install-apply", *args, "--confirm", plan["plan_token"],
                                     *auth, timeout=None)
        self.view(self.tr("Installation report", "Отчёт установки"), json.dumps(report, ensure_ascii=False, indent=2))

    def recovery_points(self):
        status = self.management("snapshots", "status")
        pending = status.get("pending") or {}
        review = status.get("boot_review") or {}
        actions = [
            ("create", "Create snapshot", "Создать снимок"), ("protect", "Toggle protection", "Изменить защиту"),
            ("delete", "Delete snapshot", "Удалить снимок"), ("restore", "Schedule offline recovery", "Запланировать офлайн-восстановление"),
            ("cancel", "Cancel scheduled recovery", "Отменить восстановление")]
        if pending:
            actions.append(("refresh", "Refresh recovery boot details", "Обновить сведения о загрузке восстановления"))
        if status.get("prepare_review") and status.get("root_volume") == "@":
            actions.append(("prepare-recovery", "Prepare recovery on this device", "Подготовить восстановление на устройстве"))
        actions.extend((key, en, ru) for key, en, ru in (
            ("boot-recovery", "Boot recovery on next restart", "Загрузить восстановленную систему при перезапуске"),
            ("confirm-boot", "Confirm recovered system", "Подтвердить работу восстановленной системы"),
            ("boot-original", "Boot original system on next restart", "Загрузить исходную систему при перезапуске"),
            ("finish-recovery", "Finish recovery", "Завершить восстановление"),
            ("cancel-prepared", "Cancel prepared recovery", "Отменить подготовленное восстановление")) if key in review.get("actions", []))
        action = self.ui.choose(self.tr("Recovery points", "Точки восстановления"),
                                [(key, self.tr(en, ru)) for key, en, ru in actions])
        if not action:
            return
        auth = [] if os.geteuid() == 0 else ["--polkit"]
        if action == "refresh":
            result = self.management("snapshots", "refresh-recovery", *auth, timeout=None)
        elif action == "create":
            title = self.ui.dialog("--inputbox", self.tr("Snapshot name", "Название снимка"), "0", "0")
            if title is None:
                return
            description = self.ui.dialog("--inputbox", self.tr("Description", "Описание"), "0", "0")
            if description is None:
                return
            result = self.management("snapshots", "create", "--title", title, "--description", description, *auth, timeout=None)
        else:
            choices = {row["id"]: row for row in status["snapshots"]}
            if not choices:
                self.ui.message("No recovery points.", "Нет точек восстановления.")
                return
            picked = pending["id"] if action in {"prepare-recovery", *review.get("actions", [])} else self.ui.choose(
                                    self.tr("Select a recovery point", "Выберите точку восстановления"),
                                    [(key, (row["title"] or key) + " · " + row["created_at"]) for key, row in choices.items()])
            if not picked:
                return
            args = ["--action", action, "--snapshot", picked]
            if action == "protect":
                args += ["--value", "off" if choices[picked]["protected"] else "on"]
            plan = self.management("snapshots", "plan", *args)
            self.view(self.tr("Recovery plan", "План восстановления"),
                      json.dumps({key: value for key, value in plan.items() if key != "plan_token"}, ensure_ascii=False, indent=2))
            if not self.ui.confirm(self.tr("Apply the reviewed action?", "Применить проверенное действие?")):
                return
            result = self.management("snapshots", "apply", *args, "--confirm", plan["plan_token"], *auth, timeout=None)
        self.view(self.tr("Recovery points", "Точки восстановления"), json.dumps(result, ensure_ascii=False, indent=2))

    def wireless_manager(self):
        title = self.tr("Wi-Fi & Bluetooth", "Wi-Fi и Bluetooth")
        status = self.management("wireless", "status")
        choices = [("status", self.tr("Diagnostics", "Диагностика")),
                   ("catalog", self.tr("Search configured firmware repositories",
                                       "Искать прошивки в подключённых репозиториях"))]
        if status["local_available"]:
            choices.append(("install", self.tr("Install or reinstall a signed local package",
                                               "Установить или переустановить локальный пакет с подписью")))
        if status["board_compatible"] and status["installed_version"]:
            choices.append(("remove", self.tr("Remove managed firmware", "Удалить управляемую прошивку")))
        action = self.ui.choose(title, choices)
        if not action:
            return
        args = ["--action", action]
        if action in {"status", "catalog"}:
            data = status if action == "status" else self.management("wireless", "catalog")
            self.view(title, json.dumps(data, ensure_ascii=False, indent=2))
            if action == "status" or not status["board_compatible"]:
                return
            choices = [(row["repository"], row["repository"] + " · " + row["version"])
                       for row in data["candidates"] if row["package"] == "opiarch-firmware-ap6256"]
            if not choices:
                return
            repository = self.ui.choose(self.tr("Review signed firmware from repository",
                                                "Проверить подписанный пакет из репозитория"), choices)
            if not repository:
                return
            args = ["--action", "install", "--source", repository]
        if action == "install":
            path = self.ui.dialog("--inputbox", self.tr("Path to .pkg.tar.zst with matching .sig beside it",
                                                       "Путь к .pkg.tar.zst с подписью .sig рядом"), "0", "0")
            if not path:
                return
            args += ["--path", path]
        plan = self.management("wireless", "plan", *args)
        self.view(title, json.dumps({k: v for k, v in plan.items() if k != "plan_token"}, ensure_ascii=False, indent=2))
        if self.ui.confirm(self.tr("Apply the firmware change?", "Применить изменение прошивки?")):
            auth = [] if os.geteuid() == 0 else ["--polkit"]
            result = self.management("wireless", "apply", *args, "--confirm", plan["plan_token"], *auth, timeout=None)
            self.view(title, json.dumps(result, ensure_ascii=False, indent=2))

    def backup_manager(self):
        title = self.tr("External backup", "Внешнее резервирование")
        action = self.ui.choose(title, [
            ("configure", self.tr("Configure backup", "Настроить резервирование")),
            ("destinations", self.tr("Review destination", "Проверить хранилище")),
            ("init", self.tr("Initialize encrypted repository", "Создать зашифрованный репозиторий")),
            ("create", self.tr("Create backup", "Создать копию")),
            ("list", self.tr("List backups", "Список копий")),
            ("browse", self.tr("Browse files", "Просмотреть файлы")),
            ("restore", self.tr("Restore to a new directory", "Восстановить в новый каталог")),
            ("verify", self.tr("Verify repository", "Проверить репозиторий")),
            ("protect", self.tr("Protect snapshot", "Защитить копию")),
            ("forget", self.tr("Review expired backups", "Проверить истёкшие копии")),
            ("schedule", self.tr("Schedule", "Расписание")),
            ("history", self.tr("History", "История")),
        ])
        if not action:
            return

        def ask(en, ru):
            return self.ui.dialog("--inputbox", self.tr(en, ru), "0", "0")

        args = []
        if action in {"browse", "restore", "protect"}:
            ident = ask("Full backup ID", "Полный идентификатор копии")
            if not ident:
                return
            args += ["--snapshot", ident]
            if action == "restore":
                path = ask("Archived file or directory", "Архивный файл или каталог")
                if not path:
                    return
                args += ["--path", path]
        if action == "schedule":
            period = self.ui.choose(title, [(p, self.tr(en, ru)) for p, en, ru in (
                ("off", "Disabled", "Отключено"), ("daily", "Daily", "Ежедневно"),
                ("weekly", "Weekly", "Еженедельно"), ("monthly", "Monthly", "Ежемесячно"))])
            if not period:
                return
            stamp = "00:00" if period == "off" else ask("Time in HH:MM", "Время в формате ЧЧ:ММ")
            if not stamp or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", stamp):
                return
            hours, minutes = map(int, stamp.split(":"))
            args = ["--value", period, "--seconds", str(hours * 3600 + minutes * 60)]
        if action == "configure":
            value = ask("Configuration JSON without passwords", "Конфигурация JSON без паролей")
            if not value:
                return
            args = ["--settings", value]
        plan = {"init": "plan", "create": "plan", "forget": "retention-plan", "restore": "restore-plan"}.get(action, action)
        auth = [] if os.geteuid() == 0 else ["--polkit"]
        result = self.management("backup", plan, *args, *auth, timeout=None)
        token = result.get("plan_token")
        self.view(title, json.dumps({k: v for k, v in result.items() if k != "plan_token"}, ensure_ascii=False, indent=2))
        if token and action != "destinations" and self.ui.confirm(self.tr(
                "Apply the reviewed backup action?", "Применить проверенное действие резервирования?")):
            result = self.management("backup", action, *args, "--confirm", token, *auth, timeout=None)
            self.view(title, json.dumps(result, ensure_ascii=False, indent=2))

    def package_updates(self, action):
        if action == "repository":
            title = self.tr("OpiArch repository", "Репозиторий OpiArch")
            current = self.management("updates", "repository").get("active")
            channel = self.ui.choose(title, [
                ("stable", "stable"), ("testing", "testing"),
                ("disabled", self.tr("Disable", "Отключить")),
                ("status", self.tr("Current configuration", "Текущая конфигурация"))])
            if not channel:
                return
            if channel == "status":
                self.view(title, json.dumps(current, indent=2) if current else
                          self.tr("No managed repository configured", "Управляемый репозиторий не настроен"))
                return
            args = ["--channel", channel]
            plan = self.management("updates", "repository-plan", *args, timeout=160)
            self.view(title, json.dumps(plan["target"], indent=2) if plan["target"] else
                      self.tr("Disable the OpiArch repository", "Отключить репозиторий OpiArch"))
            if self.ui.confirm(self.tr("Apply repository configuration?", "Применить настройки репозитория?")):
                auth = [] if os.geteuid() == 0 else ["--polkit"]
                self.management("updates", "repository-apply", *args, "--confirm", plan["plan_token"],
                                *auth, timeout=180)
            return
        if action == "notifications":
            value = self.ui.choose(self.tr("Update notifications", "Уведомления об обновлениях"), [
                ("daily", self.tr("Daily", "Ежедневно")), ("weekly", self.tr("Weekly", "Еженедельно")),
                ("disabled", self.tr("Disabled", "Отключено"))])
            if value:
                self.management("updates", "notifications", "--value", value, timeout=90)
            return
        if action == "history":
            data = self.management("updates", "history")
            self.view(self.tr("Transaction history", "История транзакций"),
                      json.dumps(data["history"], ensure_ascii=False, indent=2))
            return
        if action == "changelog":
            name = self.ui.dialog("--inputbox", self.tr("Package name", "Имя пакета"), "0", "0")
            if name:
                data = self.management("updates", "changelog", "--package", name)
                self.view(name, data["changelog"] + "\n" + (data["upstream_url"] or ""))
            return
        env = os.environ.copy()
        invoking_user = env.get("SUDO_USER") if os.geteuid() == 0 else None
        command = [str(MANAGEMENT), "--json", "updates", "check"]
        if invoking_user:
            command = ["/usr/bin/sudo", "-u", invoking_user, "-H", "--", *command]
        result = subprocess.run(command, stdout=subprocess.PIPE, text=True, timeout=220)
        envelope = json.loads(result.stdout)
        if not envelope["ok"]:
            error = envelope["error"]
            message = error.get("detail", error["message"])["ru" if self.ui.ru else "en"]
            if args[:2] == ("storage", "live-apply") and reply["data"]:
                message += "\n\n" + json.dumps(reply["data"], ensure_ascii=False, indent=2)
            raise ValueError(message)
        plan = envelope["data"]
        title = self.tr("System updates", "Обновление системы")
        lines = [plan["checked_at"], self.tr("Packages", "Пакеты") + f": {plan['count']}"]
        if plan["download_bytes"] is not None:
            lines.append(f"{plan['download_bytes'] / 1024**2:.1f} MiB")
        lines.extend(f"{row['package']}  {row['installed'] or '-'} → {row['available']}" for row in plan["packages"])
        self.view(title, "\n".join(lines))
        if action == "apply" and plan["count"] and self.ui.confirm(self.tr(
                "Apply this full signed system upgrade?", "Установить это полное обновление с проверкой подписей?")):
            args = ["updates", "apply", "--confirm", plan["plan_token"]]
            if os.geteuid() != 0:
                args.append("--polkit")
            applied = self.management(*args, timeout=None)
            self.ui.message("System updated." + (" Restart to activate updated components." if applied["requires_reboot"] else ""),
                            "Система обновлена." + (" Перезагрузитесь для активации новых компонентов." if applied["requires_reboot"] else ""))

    def view(self, title, output):
        # Private transient file; no persistent diagnostic or secret logs.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8") as file:
            file.write(safe_output(output))
            file.flush()
            cols, rows = self.frontend.terminal_size()
            self.ui.dialog("--title", title, "--textbox", file.name,
                           str(max(8, rows - 2)), str(max(36, min(cols - 4, 100))))

    def read(self, key):
        p = subprocess.run(command(READ[key]), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", timeout=30)
        self.view(key, f"Exit: {p.returncode}\n\n{p.stdout}")

    def execute(self, args, warning, *, guard=False):
        if not self.ui.confirm(warning + "\n\n" + " ".join(args)):
            return
        if guard:
            boot_guard()
        subprocess.run(command(args), check=True)
        self.ui.message("Operation completed.", "Операция завершена.")

    def write(self, key):
        warnings = {
            "rank": self.tr("Rank reachable mirrors and replace the mirrorlist?", "Подобрать зеркала и заменить mirrorlist?"),
            "upgrade": self.tr("Full signed system upgrade; may update stock kernel. Continue?", "Полное подписанное обновление; возможно обновление штатного ядра. Продолжить?"),
            "cache": self.tr("Remove old package cache? This reduces rollback options.", "Удалить старый кэш пакетов? Возможности отката уменьшатся."),
            "expand": self.tr("Expand current SD only using the guarded storage backend? Back up first.", "Расширить только текущую SD штатным механизмом? Сначала сделайте резервную копию."),
            "bt_on": self.tr("Enable Bluetooth radio?", "Включить Bluetooth?"),
            "bt_off": self.tr("Disable Bluetooth radio? Devices will disconnect.", "Выключить Bluetooth? Устройства отключатся."),
            "reboot": self.tr("Reboot? All sessions will disconnect.", "Перезагрузить? Все сеансы будут отключены."),
            "poweroff": self.tr("Power off? Physical access may be required to restart.", "Выключить? Для запуска может потребоваться физический доступ."),
        }
        if key in {"bt_on", "bt_off"} and MANAGEMENT.is_file():
            value = "on" if key == "bt_on" else "off"
            plan = self.management("network", "plan-bluetooth", "--value", value)
            if self.ui.confirm(warnings[key] + "\n" + str(plan["current"]) + " → " + value):
                self.management("network", "apply-bluetooth", "--value", value, "--confirm", plan["plan_token"])
                self.ui.message("Operation completed.", "Операция завершена.")
            return
        self.execute(WRITE[key], warnings[key], guard=key == "upgrade")

    def system(self, key):
        def current(path, prefix, default):
            try:
                for line in Path(path).read_text().splitlines():
                    if line.startswith(prefix):
                        return line[len(prefix):].strip().strip('"')
            except OSError:
                pass
            return default
        host = Path("/etc/hostname").read_text().strip()
        locale = current("/etc/locale.conf", "LANG=", "en_US.UTF-8")
        zone = str(Path("/etc/localtime").resolve().relative_to("/usr/share/zoneinfo"))
        layout = current("/etc/vconsole.conf", "KEYMAP=", "us")
        if key == "hostname":
            host = self.base.hostname(self.ui.dialog("--inputbox", self.tr("Hostname", "Имя устройства"), "0", "0", host).strip())
        elif key == "locale":
            locale = self.ui.search(self.tr("Locale", "Язык системы"), self.frontend.locale_choices(),
                                    ["en_US.UTF-8", "ru_RU.UTF-8"], locale)
        elif key == "zone":
            zone = self.ui.search(self.tr("Time zone", "Часовой пояс"), self.frontend.timezone_choices(),
                                  ["UTC", "Europe/Moscow", "Europe/Berlin"], zone)
        elif key == "keymap":
            layout = self.ui.search(self.tr("Console layout", "Раскладка консоли"), self.frontend.keymap_choices(),
                                    ["us", "ru", "de"], layout)
        args = ("--host", host, "--locale", locale, "--timezone", zone, "--keymap", layout)
        plan = self.management("regional", "plan", *args) if MANAGEMENT.is_file() else None
        if self.ui.confirm(self.tr("Apply system settings?", "Применить системные настройки?") +
                           f"\n{host}\n{locale}\n{zone}\n{layout}"):
            if plan is not None:
                self.management("regional", "apply", *args, "--confirm", plan["plan_token"], timeout=None)
            else:
                with self.base.locked():
                    self.base.settings(host, locale, zone, layout)
            self.ui.message("Applied. A new login may be needed.", "Применено. Может потребоваться повторный вход.")

    def network(self):
        selection = self.ui.network({"kind": "keep"})
        if selection["kind"] == "keep":
            return
        if self.ui.confirm(self.tr("Connect? Existing SSH session may disconnect.", "Подключить? Текущий SSH-сеанс может прерваться.")):
            self.ui.apply_network(selection)

    def firmware(self):
        directory = self.ui.dialog("--inputbox",
            self.tr("Directory with the four confirmed files (mount trusted reference read-only yourself)",
                    "Каталог четырёх подтверждённых файлов (эталон подключите только для чтения самостоятельно)"),
            "0", "0", "/mnt/reference/usr/lib/firmware/brcm").strip()
        path = Path(directory)
        if not path.is_absolute() or not path.is_dir() or any(not c.isprintable() for c in directory):
            raise ValueError("invalid firmware source directory")
        self.execute(("opiarch-install-firmware", str(path.resolve())),
                     self.tr("Verify and install exact firmware? Reboot manually afterward.",
                             "Проверить и установить точные микропрограммы? Затем перезагрузитесь вручную."))

    def desktop_select(self, groups_only=False):
        profiles = self.desktop.read(self.desktop.PROFILES)
        status = self.desktop.read(self.desktop.SELECTED) if self.desktop.SELECTED.is_file() else {"profile": "cli", "groups": []}
        profile = status["profile"] if groups_only else self.ui.choose(
            self.tr("Choose desktop (activation next boot)", "Выберите окружение (активация после перезагрузки)"),
            [(p, p + (" — " + self.tr("download needed", "нужно скачать") if self.desktop.missing_packages(self.desktop.plan(p, [])) else " — " + self.tr("installed", "установлено"))) for p in profiles],
            status["profile"])
        groups_data = self.desktop.read(self.desktop.MANIFEST)["groups"]
        groups = list(groups_data)
        args = ["--checklist", self.tr("Optional packages (Space)", "Дополнительные пакеты (пробел)"), "0", "0", "10"]
        for i, group in enumerate(groups, 1):
            args += [str(i), group + ": " + ", ".join(groups_data[group]), "on" if group in status.get("groups", []) else "off"]
        chosen = self.frontend.checklist_values(groups, self.ui.dialog("--separate-output", *args))
        selection = ["--profile", profile, *[v for group in chosen for v in ("--group", group)]]
        if MANAGEMENT.is_file():
            plan = self.management("desktop", "plan", *selection)
            missing = plan["missing_packages"]
            warning = self.tr("Apply profile? Missing packages require a full signed upgrade.",
                              "Применить профиль? Для недостающих пакетов нужно полное подписанное обновление.")
            current = plan["current"].get("profile", "?")
            if self.ui.confirm(warning + "\n" + current + " → " + profile + "\n" + ", ".join(missing)):
                install = ["--install", "--interactive"] if missing else []
                self.management("desktop", "apply", *selection, "--confirm", plan["plan_token"],
                                *install, timeout=None)
                self.ui.message("Profile applied. Reboot when ready.", "Профиль применён. Перезагрузитесь, когда будете готовы.")
            return
        result = self.desktop.plan(profile, chosen)
        missing = self.desktop.missing_packages(result)
        args = ["opiarch-desktop", "apply", "--profile", profile, "--confirm"]
        for group in chosen:
            args += ["--group", group]
        if missing:
            args += ["--install"]
        self.execute(tuple(args), self.tr("Apply profile? Missing packages require full signed upgrade. No automatic removal.",
                                          "Применить профиль? Недостающие пакеты требуют полного подписанного обновления. Автоматического удаления нет.") +
                     "\n" + (", ".join(missing) or self.tr("No missing packages", "Все пакеты установлены")),
                     guard=bool(missing))

    def parallel(self):
        count = int(self.ui.choose(self.tr("Parallel downloads", "Параллельные загрузки"), [(str(i), str(i)) for i in range(1, 11)], "5"))
        path = Path("/etc/pacman.conf")
        new = parallel_config(path.read_text(), count)
        if self.ui.confirm(self.tr("Apply ParallelDownloads?", "Применить ParallelDownloads?") + f" {count}"):
            with self.base.locked():
                self.base.atomic(path, parallel_config(path.read_text(), count), 0o644)

    def report(self):
        if MANAGEMENT.is_file():
            data = self.management("diagnostics", "report", "--format", "txt")
            self.view(self.tr("Redacted diagnostic report", "Диагностический отчёт без персональных данных"),
                      data["report"])
            return
        parts = []
        for key in ("inventory", "system", "time", "network", "routes", "failed", "packages", "disks", "zram"):
            p = subprocess.run(command(READ[key]), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, errors="replace", timeout=30)
            parts.append(f"=== {key} ({p.returncode}) ===\n{p.stdout}")
        self.view(self.tr("Local report (not uploaded)", "Локальный отчёт (не отправляется)"), "\n".join(parts))

    def menus(self):
        # Stable action IDs, fully translated labels; no arbitrary commands.
        legacy = [
            ("system", self.tr("System", "Система"), [
                ("r:system", self.tr("Current settings", "Текущие параметры")), ("r:time", self.tr("Time and NTP", "Время и NTP")),
                ("s:hostname", self.tr("Hostname", "Имя устройства")), ("s:locale", self.tr("System language", "Язык системы")),
                ("s:zone", self.tr("Time zone", "Часовой пояс")), ("s:keymap", self.tr("Console keyboard", "Раскладка консоли")),
                ("font", self.tr("Local console font size", "Размер шрифта локальной консоли")),
                ("language", self.tr("Interface language", "Язык интерфейса"))]),
            ("network", self.tr("Network", "Сеть"), [
                ("r:network", self.tr("Interfaces", "Интерфейсы")), ("connect", self.tr("Connect Ethernet / Wi-Fi", "Подключить Ethernet / Wi-Fi")),
                ("r:routes", self.tr("Routes", "Маршруты")), ("r:ssh", self.tr("SSH status", "Состояние SSH")),
                ("r:bluetooth", self.tr("Bluetooth status", "Состояние Bluetooth")), ("w:bt_on", self.tr("Bluetooth on", "Включить Bluetooth")), ("w:bt_off", self.tr("Bluetooth off", "Выключить Bluetooth"))]),
            ("packages", self.tr("Pacman and packages", "Pacman и пакеты"), [
                ("r:mirrors", self.tr("Current mirrors", "Текущие зеркала")), ("w:rank", self.tr("Rank mirrors", "Подобрать зеркала")),
                ("parallel", self.tr("Parallel downloads", "Параллельные загрузки")), ("w:upgrade", self.tr("Full system upgrade", "Полное обновление")),
                ("groups", self.tr("Optional apps", "Дополнительные приложения")), ("w:cache", self.tr("Clean old package cache", "Очистить старый кэш"))]),
            ("desktop", self.tr("Desktop", "Рабочее окружение"), [
                ("r:desktop", self.tr("Current profile", "Текущий профиль")), ("profile", self.tr("Select/install environment", "Выбрать/установить окружение"))]),
            ("hardware", self.tr("Hardware and firmware", "Оборудование и микропрограммы"), [
                ("r:inventory", self.tr("Board, kernel, temperatures", "Плата, ядро, температура")),
                ("r:firmware", self.tr("Firmware path/ownership check", "Проверка путей и владельцев микропрограмм")),
                ("hashes", self.tr("Check firmware SHA256", "Проверить SHA256 микропрограмм")), ("firmware", self.tr("Install confirmed firmware", "Установить подтверждённые микропрограммы"))]),
            ("storage", self.tr("Storage", "Накопители"), [
                ("r:disks", self.tr("Disks and partitions", "Диски и разделы")), ("w:expand", self.tr("Guarded SD expansion", "Расширение SD с проверками")),
                ("r:zram", self.tr("ZRAM status", "Состояние ZRAM")), ("r:migration", self.tr("NVMe/eMMC migration plan (read-only)", "План переноса NVMe/eMMC (без записи)")),
                ("r:boot", self.tr("Bootloader status (read-only)", "Состояние загрузчика (без записи)")),
                ("r:spi-layout", self.tr("SPI candidate layout", "Структура SPI-образа")),
                ("spi-audit", self.tr("Compare installed SPI (read-only)", "Сравнить установленную SPI (чтение)")),
                ("spi-backup", self.tr("Create verified SPI backup", "Создать проверенную копию SPI")),
                ("spi-install", self.tr("Install U-Boot in SPI", "Установить U-Boot в SPI")),
                ("spi-restore", self.tr("Restore original SPI", "Восстановить исходный SPI")),
                ("spi-write", self.tr("Check SPI update / recovery", "Проверить обновление / восстановление SPI"))]),
            ("diagnostics", self.tr("Diagnostics", "Диагностика"), [
                ("r:failed", self.tr("Failed services", "Ошибки служб")), ("r:journal", self.tr("Recent errors", "Последние ошибки")),
                ("r:packages", self.tr("Kernel package integrity", "Целостность пакетов ядра")), ("report", self.tr("Local diagnostic report", "Локальный диагностический отчёт"))]),
            ("power", self.tr("Power", "Питание"), [
                ("w:reboot", self.tr("Reboot", "Перезагрузка")), ("w:poweroff", self.tr("Power off", "Выключение"))])]

        if not MANAGEMENT.is_file():
            return legacy
        old = {key: items for key, _, items in legacy}
        entries = (
            ("system", "system", ["power"]),
            ("desktop", "desktop", []),
            ("updates", "packages", []),
            ("performance", None, []),
            ("storage", "storage", []),
            ("snapshots", None, []),
            ("backup", None, []),
            ("network", "network", []),
            ("wireless", None, []),
            ("bootloader", "hardware", []),
            ("appearance", None, []),
            ("diagnostics", "diagnostics", []),
            ("regional", None, []),
            ("about", None, []),
        )
        labels = {item["id"]: item["name"] for item in self.management("modules")["modules"]}
        move = {
            "system": {"s:hostname", "s:locale", "s:zone", "s:keymap", "language", "font"},
            "storage": {"r:boot", "r:spi-layout", "spi-audit", "spi-backup", "spi-write", "spi-install", "spi-restore", "r:zram"},
        }
        def items(actions, keys):
            return [entry for entry in old[actions] if entry[0] in keys]

        lang = "ru" if self.ui.ru else "en"
        result = []
        for module, key, extra in entries:
            actions = [("m:" + module, self.tr("Status", "Текущее состояние"))]
            actions.extend(item for name in extra for item in old[name])
            if key:
                actions.extend(item for item in old[key] if item[0] not in move.get(key, set()))
            if module == "storage":
                actions.append(("boot-manager", self.tr("Boot Manager", "Управление загрузкой")))
                actions.append(("sd-only", self.tr("Use OpiArch from microSD", "Использовать OpiArch с microSD")))
                actions.append(("full-install", self.tr("Full OpiArch installation on NVMe/eMMC", "Полная установка OpiArch на NVMe/eMMC")))
                actions.append(("live-migration", self.tr("Migrate installed system to NVMe or eMMC",
                                                           "Перенести установленную систему на NVMe или eMMC")))
                actions.append(("prepare-storage-image", self.tr("Prepare storage image", "Подготовить образ накопителя")))
            if module == "snapshots":
                actions.append(("recovery-points", self.tr("Manage recovery points", "Управление точками восстановления")))
            if module == "backup":
                actions.append(("backup-manager", self.tr("Manage backups", "Управление резервными копиями")))
            if module == "updates":
                actions.extend((
                    ("u:check", self.tr("Check for updates", "Проверить обновления")),
                    ("u:apply", self.tr("Review and update", "Просмотреть и обновить")),
                    ("u:repository", self.tr("OpiArch repository", "Репозиторий OpiArch")),
                    ("u:notifications", self.tr("Update notifications", "Уведомления об обновлениях")),
                    ("u:history", self.tr("Transaction history", "История транзакций")),
                    ("u:changelog", self.tr("Package changelog", "Список изменений пакета")),
                ))
            if module == "network":
                actions.append(("m:network-scan", self.tr("Cached Wi-Fi networks", "Последний список Wi-Fi")))
            if module == "wireless":
                actions.append(("wireless-manager", self.tr("Manage wireless firmware", "Управление беспроводной прошивкой")))
            if module == "regional":
                actions.append(("sync-rtc", self.tr("Synchronize hardware clock", "Синхронизировать аппаратные часы")))
                actions.extend(items("system", move["system"] - {"font"}))
            elif module == "appearance":
                actions.extend(items("system", {"font"}))
            elif module == "bootloader":
                actions.extend(items("storage", move["storage"] - {"r:zram"}))
            elif module == "performance":
                actions.append(("performance-settings", self.tr("Performance profiles and diagnostics", "Профили и диагностика производительности")))
                actions.extend(items("storage", {"r:zram"}))
            result.append((module, labels[module][lang], actions))
        return result

    def spi_action(self, action):
        result = subprocess.run(command(("opiarch-boot", "status")), capture_output=True,
                                text=True, timeout=30, check=True)
        status = json.loads(result.stdout)
        if not status.get("v2_1_detected"):
            raise ValueError("unsupported board")
        devices = [(d["device"], d["device"] + " — " + d["name"] + " — " + d["size"] + " bytes")
                   for d in status["mtd"] if d.get("type") == "nor" and re.fullmatch(r"mtd[0-9]+", d["device"])]
        dev = self.ui.choose(self.tr("Select explicit NOR device", "Выберите NOR-устройство"), devices)
        if not dev:
            return
        if action == "spi-write":
            self.spi_transaction(status, dev)
            return
        if action == "spi-audit":
            p = subprocess.run(command(("opiarch-boot", "spi-audit", "--device", dev)),
                               capture_output=True, text=True, errors="replace", timeout=60)
            self.view("SPI", f"Exit: {p.returncode}\n{p.stdout}\n{p.stderr}")
            return
        if not self.ui.confirm(self.tr("Read SPI twice and save private backup? No flash writes.",
                                       "Дважды прочитать SPI и сохранить приватную копию? Без записи SPI.")):
            return
        result = self.management("bootloader", "backup", "--device", dev, timeout=None)
        self.view("SPI", json.dumps(result, indent=2))
        if result.get("board_bound") and self.ui.confirm(self.tr(
                "Export original to mounted backup USB?", "Сохранить оригинал на подключённый USB?")):
            saved = self.management("bootloader", "export-backup", "--device", dev,
                                    "--value", result["backup"].split("/")[-1], timeout=None)
            self.view("SPI", json.dumps(saved, indent=2))

    def spi_transaction(self, status, dev):
        if remote():
            self.ui.message("Use the local console or the read-only CLI plan.",
                            "Используйте локальную консоль или проверку через CLI.")
            return
        self.ui.message("SPI updates are optional. Public writes are closed.",
                        "Обновление SPI необязательно. Публичная запись закрыта.")
        operation = self.ui.choose(self.tr("Check SPI", "Проверить SPI"),
                                   [("update", self.tr("Update compatibility", "Совместимость обновления")),
                                    ("restore", self.tr("Recovery readiness", "Готовность к восстановлению"))])
        if operation in ("update", "restore"):
            plan = self.management("bootloader", "local-plan", "--device", dev, "--action", operation, timeout=None)
            self.view("SPI", plan["summary"]["ru" if self.ui.ru else "en"])
            if not plan.get("can_authorize") or not self.ui.confirm(self.tr(
                    "External original verified and plan reviewed?", "Внешний оригинал и план проверены?")):
                return
            args = ["--device", dev, "--action", operation]
            grant = self.management("bootloader", "local-authorize", *args, "--confirm", plan["plan_token"],
                                    "--value", "verified-offboard-backup", timeout=None)
            if self.ui.confirm(self.tr("Write OpiArch now?", "Записать OpiArch сейчас?") if operation == "update"
                               else self.tr("Restore original now?", "Восстановить оригинал сейчас?")):
                result = self.management("bootloader", "local-execute", *args, "--confirm", grant["confirmation"],
                                         "--value", "CONFIRM-" + operation.upper(), timeout=None)
                self.view("SPI", json.dumps(result, indent=2))

    def dispatch(self, action):
        if action in ("spi-install", "spi-restore"):
            if not self.ui.confirm(self.tr(
                    "Connect OPIARCH_LEDGER USB. Review the backup and confirm on the local console?",
                    "Подключите USB OPIARCH_LEDGER. Перейти к копированию и проверке на локальной консоли?")):
                return
            subprocess.run(["/usr/lib/opiarch/manage-spi-sd", "update" if action == "spi-install" else "restore",
                            "ru" if self.ui.ru else "en"], check=True)
            return
        if action in ("spi-audit", "spi-backup", "spi-write"):
            self.spi_action(action)
        elif action == "performance-settings":
            self.performance_menu()
        elif action == "recovery-points":
            self.recovery_points()
        elif action == "boot-manager":
            self.switch_boot()
        elif action == "sd-only":
            self.view(self.tr("Use OpiArch from microSD", "Использовать OpiArch с microSD"), self.tr("No changes to SPI or internal storage.", "SPI и внутренние накопители останутся без изменений."))
        elif action == "full-install":
            self.live_migration(full=True)
        elif action == "live-migration":
            self.live_migration()
        elif action == "prepare-storage-image":
            self.prepare_storage_image()
        elif action == "sync-rtc":
            if self.ui.confirm(self.tr("Save synchronized time to the hardware clock?",
                                       "Записать синхронизированное время в аппаратные часы?")):
                auth = [] if os.geteuid() == 0 else ["--polkit"]
                result = self.management("regional", "sync-rtc", *auth, timeout=None)
                self.view(self.tr("Hardware clock", "Аппаратные часы"), json.dumps(result, indent=2))
        elif action.startswith("m:"):
            self.managed_view(action[2:])
        elif action == "wireless-manager":
            self.wireless_manager()
        elif action == "backup-manager":
            self.backup_manager()
        elif action.startswith("u:"):
            self.package_updates(action[2:])
        elif action.startswith("r:"):
            self.read(action[2:])
        elif action.startswith("w:"):
            self.write(action[2:])
        elif action.startswith("s:"):
            self.system(action[2:])
        elif action == "connect":
            self.network()
        elif action == "firmware":
            self.firmware()
        elif action == "profile":
            self.desktop_select()
        elif action == "groups":
            self.desktop_select(True)
        elif action == "parallel":
            self.parallel()
        elif action == "report":
            self.report()
        elif action == "language":
            if self.ui.select_language():
                self.frontend.save_language(self.language_path, "ru" if self.ui.ru else "en")
        elif action == "font":
            if remote():
                self.ui.message("Local Linux VT only.", "Только локальная Linux-консоль.")
            else:
                font = self.ui.choose(self.tr("Console font", "Шрифт консоли"),
                                      self.base.console_font_choices(), self.base.vconsole_value("FONT"))
                if self.ui.confirm(self.tr("Apply and save console font?", "Применить и сохранить шрифт консоли?")):
                    with self.base.locked():
                        if not self.frontend.prepare_console(font):
                            raise ValueError("unable to load selected console font")
                        self.base.set_console_font(font)
        elif action == "hashes":
            p = subprocess.run(command(("sha256sum", "-c", "/usr/lib/opiarch/firmware/confirmed.sha256")),
                               cwd="/usr/lib/firmware/brcm", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, errors="replace", timeout=15)
            self.view("SHA256", f"Exit: {p.returncode}\n{p.stdout}")
        else:
            raise ValueError("unknown action")

    def run(self):
        if self.frontend.read_language(self.language_path) is None:
            if not self.ui.select_language():
                return
            self.frontend.save_language(self.language_path, "ru" if self.ui.ru else "en")
        while True:
            try:
                menus = self.menus()
                category = self.ui.choose(self.tr("Main menu", "Главное меню"),
                                          [(k, label) for k, label, _ in menus])
            except self.frontend.Back:
                return
            _, title, items = next(m for m in menus if m[0] == category)
            while True:
                try:
                    action = self.ui.choose(title, items)
                except self.frontend.Back:
                    break
                try:
                    self.dispatch(action)
                except self.frontend.Back:
                    continue
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    self.ui.message("Operation stopped: " + safe_output(str(exc)), "Операция остановлена: " + safe_output(str(exc)))


def main():
    if os.geteuid() != 0 or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("root and interactive terminal required")
    if not (Path("/var/lib/opiarch/admin-ready").is_file() and Path("/var/lib/opiarch/setup-complete").is_file()):
        raise ValueError("complete first boot before using the configurator")
    frontend = load("setup_tui", LIB / "setup-tui.py")
    frontend.prepare_console()
    Center(frontend, load("firstboot_core", LIB / "firstboot-core.py"),
           load("desktop_core", BIN / "opiarch-desktop")).run()
