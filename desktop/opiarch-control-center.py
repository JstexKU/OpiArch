#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Unprivileged, bilingual GTK4/Libadwaita control center."""
import json
import os
import locale
from pathlib import Path
import sys
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Gio, GLib, Pango

PROFILES = ["cli", "phosh", "plasma", "gnome", "xfce"]
BACKEND = "/usr/bin/opiarch-desktop"
# Complete EN/RU catalog; technical names and package identifiers stay intact.
RU = {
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
    "OpiArch": "OpiArch", "About OpiArch": "Об OpiArch",
    "Operating system": "Операционная система", "System version": "Версия системы",
    "Branding package": "Пакет оформления", "Installed U-Boot package": "Установленный пакет U-Boot",
    "Running U-Boot": "Загрузчик при запуске", "SPI write access": "Доступ на запись SPI",
    "Allowed": "Разрешён", "Blocked": "Заблокирован",
}
GROUPS = {"sound":"Sound", "console":"Console tools", "development":"Development",
          "browser":"Web browser", "multimedia":"Multimedia", "office":"Office", "touch":"Touch input"}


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
        try:
            proc = Gio.Subprocess.new([BACKEND, *arguments],
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
            def done(p, result):
                try:
                    _, out, err = p.communicate_utf8_finish(result)
                    if not p.get_successful():
                        raise ValueError(err or out or "Backend failed")
                    data = json.loads(out)
                except (GLib.Error, ValueError) as exc:
                    callback(None, str(exc))
                    return
                callback(data, "")
            proc.communicate_utf8_async(None, None, done)
        except GLib.Error as exc:
            callback(None, str(exc))

    def activate_window(self, app):
        if self.get_active_window():
            self.get_active_window().present()
            return
        tr = self.tr
        self.window = Adw.ApplicationWindow(application=self, title=tr("OpiArch Control Center"))
        self.window.set_default_size(420, 650)
        self.window.connect("close-request", lambda *_: self.busy)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        title = Adw.WindowTitle(title="OpiArch", subtitle=tr("OpiArch Control Center"))
        header.set_title_widget(title)
        layout.append(header)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        switcher = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER,
                                     margin_top=6, margin_bottom=6)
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
        env.append(self.label(tr("Changes take effect on next reboot.")))
        details = Gtk.Expander(label=tr("Details"))
        self.details = self.label("")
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

    def set_busy(self, busy):
        self.busy = busy
        self.spinner.set_spinning(busy)
        for widget in (self.choice, self.preset_group, *self.groups.values(),
                       self.preview_button, self.apply_button):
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
        for name, row in self.groups.items():
            row.set_active(name in data.get("groups", []))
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

    def select_preset(self, button, preset):
        self.choice.set_selected(PROFILES.index(preset["profile"]))
        for name, row in self.groups.items():
            row.set_active(name in preset["groups"])

    def selection(self):
        return ["--profile", PROFILES[self.choice.get_selected()],
                *[v for name, row in self.groups.items() if row.get_active() for v in ("--group", name)]]

    def plan(self, apply):
        if self.busy:
            return
        selection = self.selection()
        self.set_busy(True)
        self.summary.set_text(self.tr("Checking…"))
        self.details.set_text("")
        self.query(["plan", *selection], lambda data, error: self.planned(data, error, selection, apply))

    def planned(self, data, error, selection, apply):
        tr = self.tr
        if data is None:
            self.summary.set_text(error_message(error, tr))
            self.details.set_text(error)
            self.set_busy(False)
            return
        missing = data.get("missing_packages", [])
        summary = "\n".join((tr("Profile: {profile}").format(profile=data["profile"]),
                    tr("Packages: {packages}").format(packages=", ".join(data["packages"]) or tr("None")),
                    tr("Missing packages: {packages}").format(packages=", ".join(missing) or tr("None"))))
        self.summary.set_text(summary)
        if not apply:
            self.set_busy(False)
            return
        install = bool(missing)
        heading = tr("Install missing packages?" if install else "Apply installed profile?")
        body = (tr("Missing packages: {packages}").format(packages=", ".join(missing)) + "\n\n" +
                tr("This requires Internet access and a full signed system upgrade. Pacman may update or replace existing packages, including the stock kernel. Default transaction answers will be used. No signature bypass. Proceed only on an approved test system.")) if install else tr("Only installed packages will be used. Administrator authentication is required.")
        body += "\n\n" + tr("The current session and SSH are not deliberately stopped. Save your work first.")
        dialog = Adw.MessageDialog(transient_for=self.window, heading=heading, body=body)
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
