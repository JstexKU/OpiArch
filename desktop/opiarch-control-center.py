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
from gi.repository import Adw, Gtk, Gio, GLib, GObject, Pango

PROFILES = ["cli", "phosh", "plasma", "gnome", "xfce"]
BACKEND = "/usr/bin/opiarch-desktop"
MANAGEMENT = "/usr/bin/opiarchctl"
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
    "Sections": "Разделы", "Search settings": "Поиск настроек", "Capabilities": "Возможности",
    "Unavailable": "Недоступно", "Available": "Доступно", "Cpu usage percent": "Загрузка CPU, %",
    "Preview redacted report": "Предпросмотр отчёта без персональных данных",
    "Save report as JSON": "Сохранить отчёт в JSON", "Save report as text": "Сохранить отчёт в TXT",
    "Report saved.": "Отчёт сохранён.", "Select a local file": "Выберите локальный файл",
    "Select wallpaper": "Выберите обои", "Custom wallpaper…": "Пользовательские обои…",
    "Set wallpaper": "Установить обои", "Enable login greeting": "Включить приветствие",
    "Disable login greeting": "Отключить приветствие", "Apply appearance setting?": "Применить настройку оформления?",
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
            def done(p, result):
                try:
                    _, out, err = p.communicate_utf8_finish(result)
                    if self.has_management and out:
                        reply = json.loads(out)
                        if not reply["ok"]:
                            err = reply["error"]["message"][self.language()]
                            raise ValueError(err)
                        data = reply["data"]
                    else:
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
        while (child := page.get_first_child()) is not None:
            page.remove(child)
        if data is None:
            page.append(self.label(error))
            return
        tr = self.tr
        if name != "performance":
            button = Gtk.Button(label=tr("Refresh"))
            button.connect("clicked", lambda *_: self.refresh_module(name))
            page.append(button)
        group = Adw.PreferencesGroup(title=tr("State"))
        page.append(group)
        capabilities = data.get("capabilities", {})
        for key, value in data.items():
            if key in {"capabilities", "warnings", "logo", "wallpapers"}:
                continue
            title = tr(key.replace("_", " ").capitalize())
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
                self.row(group, title, tr("Unknown") if value is None else tr(str(value)))
        for warning in data.get("warnings", []):
            page.append(self.label(warning.get(self.language(), "")))
        if capabilities:
            blocked = Adw.PreferencesGroup(title=tr("Capabilities"))
            page.append(blocked)
            for capability, state in capabilities.items():
                reason = state.get("reason", {}).get(self.language())
                title = tr(capability.replace("_", " ").capitalize())
                self.row(blocked, title, reason or tr("Available" if state["available"] else "Unavailable"))
        if name == "appearance":
            self.appearance_controls(page, data, capabilities)
        elif name == "diagnostics":
            self.diagnostic_controls(page, data)

    def format_data(self, value):
        if isinstance(value, dict):
            return "\n".join(f"{self.tr(key.replace('_', ' ').capitalize())}  {self.format_data(item)}"
                             for key, item in value.items())
        if isinstance(value, list):
            return "\n".join(self.format_data(item) for item in value) or self.tr("None")
        return self.tr("Unknown") if value is None else self.tr(str(value))

    def select_file(self, save, callback):
        tr = self.tr
        chooser = Gtk.FileChooserNative(title=tr("Select a local file"), transient_for=self.window,
                                        action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
        def selected(dialog, response):
            file = dialog.get_file() if response == Gtk.ResponseType.ACCEPT else None
            if file and file.get_path():
                callback(file.get_path())
            dialog.destroy()
        chooser.connect("response", selected)
        chooser.show()

    def diagnostic_controls(self, page, data):
        tr = self.tr
        preview = Gtk.Expander(label=tr("Preview redacted report"))
        preview.set_child(self.label(json.dumps(data, ensure_ascii=False, indent=2)))
        page.append(preview)
        for fmt, title in (("json", "Save report as JSON"), ("txt", "Save report as text")):
            button = Gtk.Button(label=tr(title))
            def export(_, fmt=fmt):
                self.select_file(True, lambda path: self.query(
                    ["diagnostics", "export", "--format", fmt, "--output", path],
                    lambda result, err: page.append(self.label(tr("Report saved.") if result else err))))
            button.connect("clicked", export)
            page.append(button)

    def appearance_controls(self, page, data, capabilities):
        tr = self.tr
        available = capabilities.get("wallpaper", {}).get("available")
        assets = data["wallpapers"]
        if assets:
            names = list(assets)
            model = Gtk.StringList.new([tr(name.replace("-", " ").title()) for name in names])
            select = Gtk.DropDown(model=model)
            preview = Gtk.Picture.new_for_filename(assets[names[0]])
            preview.set_can_shrink(True)
            preview.set_size_request(-1, 150)
            select.connect("notify::selected", lambda *_: preview.set_filename(assets[names[select.get_selected()]]))
            page.append(select)
            page.append(preview)
            if available:
                button = Gtk.Button(label=tr("Set wallpaper"))
                button.connect("clicked", lambda *_: self.change_appearance("wallpaper", names[select.get_selected()]))
                page.append(button)
        if available:
            button = Gtk.Button(label=tr("Custom wallpaper…"))
            button.connect("clicked", lambda *_: self.select_file(False,
                           lambda path: self.change_appearance("wallpaper", path)))
            page.append(button)
        if capabilities.get("greeting", {}).get("available"):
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
            dialog = Adw.MessageDialog(transient_for=self.window, heading=tr("Apply appearance setting?"),
                                       body=self.format_data(plan["current"]) + "\n→ " + self.format_data(plan["proposed"]))
            dialog.add_response("cancel", tr("Cancel"))
            dialog.add_response("apply", tr("Apply"))
            dialog.set_close_response("cancel")
            dialog.set_default_response("cancel")
            def respond(_, answer):
                if answer != "apply":
                    return
                def applied(result, error):
                    if result:
                        self.refresh_module("appearance")
                    else:
                        page.append(self.label(error))
                self.query(["appearance", "apply", *args, "--confirm", plan["plan_token"]], applied)
            dialog.connect("response", respond)
            dialog.present()
        self.query(["appearance", "plan", *args], planned)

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
        self.plan_token = data.get("plan_token")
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
        if self.has_management:
            if not self.plan_token:
                self.summary.set_text(tr("Could not load configuration."))
                self.set_busy(False)
                return
            def completed(data, error):
                self.set_busy(False)
                if data:
                    self.current_profile = data["profile"]
                    self.summary.set_text(tr("Profile applied. Reboot when ready."))
                    self.refresh_inventory()
                else:
                    self.summary.set_text(error)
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
            self.row(status, tr("Uptime, seconds"), value(data.get("uptime_seconds")))
            self.row(status, tr("Git commit"), value(data.get("image_commit")))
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
