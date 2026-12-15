#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Local dialog frontend; the existing firstboot backend remains authoritative."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import textwrap
import functools

DIALOG = "/usr/bin/dialog"
DIALOGRC = "/usr/share/opiarch/dialogrc"

# Shared frontend for local first boot and the persistent configurator.


class Back(Exception):
    pass


def clean(text):
    return "".join(c if c.isprintable() and c not in "\\\t" else "?" for c in text)


def locale_choices(path=Path("/etc/locale.gen")):
    return sorted({m.group(1) for line in path.read_text().splitlines()
                   if (m := re.fullmatch(r"#?\s*([a-z]{2,3}_[A-Z]{2}\.UTF-8)\s+UTF-8\s*", line))})


def timezone_choices(root=Path("/usr/share/zoneinfo")):
    return sorted({"UTC", *(str(p.relative_to(root)) for p in root.rglob("*")
                    if p.is_file() and p.resolve().is_relative_to(root)
                    and re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", str(p.relative_to(root)))
                    and "/" in str(p.relative_to(root))
                    and str(p.relative_to(root)).split("/")[0] not in ("posix", "right"))})


def keymap_choices(root=Path("/usr/share/kbd/keymaps")):
    return sorted({m.group(1) for p in root.rglob("*") if p.is_file()
                   if (m := re.fullmatch(r"([A-Za-z0-9_-]{1,40})\.map(?:\.gz|\.zst)?", p.name))})


def split_nmcli(line):
    fields, field, escaped = [], "", False
    for char in line:
        if escaped:
            field += char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append(field)
            field = ""
        else:
            field += char
    return fields + [field]


def nmcli_rows(*args):
    try:
        result = subprocess.run(["/usr/bin/nmcli", "-t", "--escape", "yes", *args],
                                capture_output=True, text=True, errors="replace", timeout=30,
                                env={**os.environ, "LC_ALL": "C"})
        if result.returncode == 0:
            return [split_nmcli(line) for line in result.stdout.splitlines()]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return []


def terminal_size():
    for fd in (2, 0, 1):
        try:
            return os.get_terminal_size(fd)
        except OSError:
            continue
    return os.terminal_size((80, 24))


def columns(text):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def sized_args(args, size):
    """Fit short menus to their contents, scroll longer ones, keep text viewers large."""
    args = list(args)
    for widget in ("--menu", "--checklist", "--inputbox", "--passwordbox", "--msgbox", "--yesno"):
        if widget not in args:
            continue
        i = args.index(widget)
        cols, rows = size
        if cols < 40 or rows < 12:
            raise ValueError("terminal too small (minimum 40 columns x 12 rows)")
        if widget in ("--menu", "--checklist"):
            stride = 2 if widget == "--menu" else 3
            entries = args[i + 5:]
            count = len(entries) // stride
            labels = entries[1::stride]
            width = min(cols - 4, 100, max(36, columns(args[i + 1]) + 6,
                        max((columns(label) + 12 for label in labels), default=0)))
            prompt_rows = len(textwrap.wrap(args[i + 1], width=max(10, width - 6))) or 1
            visible = max(1, min(count or 1, 16, rows - prompt_rows - 9))
            height = min(rows - 2, max(10, visible + prompt_rows + 8))
            args[i + 2:i + 5] = [str(height), str(width), str(visible)]
        else:
            width = min(cols - 4, 100, max(36, max((columns(line) for line in args[i + 1].splitlines()), default=0) + 8))
            if widget == "--yesno":
                text_rows = sum(max(1, len(textwrap.wrap(line, width=max(10, width - 8))))
                                for line in args[i + 1].splitlines())
                height = max(8, text_rows + 5)
                if height > rows - 2:
                    raise ValueError("confirmation text exceeds terminal capacity")
                args[i + 2:i + 4] = [str(height), str(width)]
            else:
                args[i + 2:i + 4] = ["0", str(width)]
        break
    return args


def local_vt():
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            return None
        tty = os.ttyname(sys.stdin.fileno())
        if re.fullmatch(r"/dev/tty[1-9][0-9]*", tty) and os.ttyname(sys.stderr.fileno()) == tty:
            return tty
    except OSError:
        pass
    return None


@functools.lru_cache(maxsize=16)
def compatible_term(requested, physical=False):
    """Probe installed terminfo, never change the caller's environment."""
    candidates = ("linux",) if physical else (requested, "xterm-256color", "xterm", "vt100")
    for term in dict.fromkeys(candidates):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}", term or "") or term == "dumb":
            continue
        try:
            result = subprocess.run(["/usr/bin/infocmp", term], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=3, check=False)
            if result.returncode == 0:
                return term
        except (OSError, subprocess.TimeoutExpired):
            continue
    raise ValueError("no compatible terminfo; use authenticated text setup")


def read_language(path):
    try:
        value = path.read_text().strip()
        return value if value in ("en", "ru") else None
    except OSError:
        return None


def save_language(path, language):
    if language not in ("en", "ru"):
        raise ValueError("unsupported language")
    # Only a fixed non-secret preference in the existing root-owned state dir.
    fd, tmp = tempfile.mkstemp(prefix=".language-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(language + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def prepare_console(font=None):
    """Only on the real Linux VT, never alter a remote terminal or PTY."""
    tty = local_vt()
    if tty is None:
        return
    # Switch keyboard and display to Unicode before curses initializes.
    subprocess.run(["/usr/bin/kbd_mode", "-u", "-C", tty], check=False)
    sys.stderr.write("\x1b%G")
    sys.stderr.flush()
    # Use installed kbd fonts only. Prefer 32/24 px if provided, fall back
    # to the standard Cyrillic-capable 16 px font. No fonts downloaded.
    directory = Path("/usr/share/kbd/consolefonts")
    # Only known Cyrillic-capable families. Do not select arbitrary Latin fonts.
    names = ("latarcyrheb-sun32", "ter-v32n", "ter-v28n", "ter-v24n",
             "latarcyrheb-sun16", "UniCyr_8x16", "LatArCyrHeb-16", "cyr-sun16")
    if font is not None:
        if font not in names:
            return False
        names = (font,)
    else:
        try:
            configured = next((line.partition("=")[2].strip().strip('"').strip("'")
                               for line in Path("/etc/vconsole.conf").read_text().splitlines()
                               if line.partition("=")[0].strip() == "FONT"), "")
        except OSError:
            configured = ""
        if configured in names:
            names = (configured,) + tuple(name for name in names if name != configured)
    for name in names:
        for path in sorted(directory.glob(name + ".psf*")):
            if subprocess.run(["/usr/bin/setfont", "-C", tty, str(path)], check=False).returncode == 0:
                return True
    return False


def checklist_values(values, answer):
    indices = [int(i) for i in answer.splitlines() if i.strip()]
    if any(not 1 <= i <= len(values) for i in indices):
        raise ValueError("invalid checklist selection")
    return [values[i - 1] for i in dict.fromkeys(indices)]


def apply_violet_for_administrator(name):
    command = ["/usr/bin/runuser", "-u", name, "--", "/usr/bin/env", "-i",
               "HOME=/home/" + name, "PATH=/usr/bin:/bin", "/usr/bin/opiarchctl", "--json", "appearance"]
    for component in ("foot", "starship"):
        args = ["--setting", "violet", "--value", "install-" + component]
        planned = subprocess.run([*command, "plan", *args], capture_output=True, text=True, timeout=15)
        plan = json.loads(planned.stdout)
        if planned.returncode or not plan["ok"]:
            return False
        applied = subprocess.run([*command, "apply", *args, "--confirm", plan["data"]["plan_token"]],
                                 capture_output=True, text=True, timeout=15)
        if applied.returncode:
            return False
    return True



class Wizard:
    def __init__(self, title='OpiArch Setup'):
        self.ru = False
        self.title = title

    def tr(self, en, ru):
        return ru if self.ru else en

    def dialog(self, *args, yesno=False):
        args = sized_args(args, terminal_size())
        env = {**os.environ, "LC_ALL": "C.UTF-8", "DIALOGRC": DIALOGRC,
               "NCURSES_NO_UTF8_ACS": "1"}
        env.pop("DIALOGOPTS", None)
        env.pop("TERMINFO", None)
        env.pop("TERMINFO_DIRS", None)
        env["TERM"] = compatible_term(os.environ.get("TERM", ""), bool(local_vt()))
        result = subprocess.run(
            [DIALOG, "--stdout", "--clear", "--no-collapse", "--ascii-lines",
             "--no-shadow", "--backtitle", self.title, "--ok-label", self.tr("Next", "Далее"),
             "--cancel-label", self.tr("Back", "Назад"), *args],
            stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env)
        if result.returncode == 0:
            return result.stdout
        if result.returncode in (1, 255):
            if yesno:
                return None
            raise Back()
        raise ValueError("dialog failed; use authenticated text setup")

    def message(self, en, ru=None):
        self.dialog("--msgbox", self.tr(en, ru if ru is not None else en), "0", "0")

    def confirm(self, prompt):
        cols, rows = terminal_size()
        args = ("--yesno", prompt, "0", "0")
        try:
            sized_args(args, (cols, rows))
        except ValueError:
            if cols < 40 or rows < 12:
                raise
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8") as summary:
                for line in prompt.splitlines():
                    summary.write("\n".join(textwrap.wrap(line, width=cols - 10) or [""]) + "\n")
                summary.flush()
                try:
                    self.dialog("--title", self.tr("Review settings", "Проверьте настройки"),
                                "--textbox", summary.name, str(rows - 2), str(cols - 4))
                except Back:
                    return False
            args = ("--yesno", self.tr("Apply reviewed settings?", "Применить настройки?"), "0", "0")
        return self.dialog("--defaultno", "--yes-label", self.tr("Yes", "Да"),
                           "--no-label", self.tr("No", "Нет"), *args, yesno=True) is not None

    def choose(self, prompt, choices, current=None):
        if not choices:
            raise ValueError("no selectable options")
        values = [value for value, _ in choices]
        initial = str(values.index(current) + 1) if current in values else "1"
        args = ["--default-item", initial, "--menu", prompt, "0", "0", "12"]
        # Dialog centers the tag/description block. Pad descriptions to a
        # shared width so the block starts near the left edge, not the middle.
        labels = [clean(label) for _, label in choices]
        cols, _ = terminal_size()
        target = min(max(24, max(columns(label) for label in labels)), max(10, min(cols - 16, 88)))
        for i, label in enumerate(labels, 1):
            args += [str(i), label + " " * max(0, target - columns(label))]
        index = int(self.dialog(*args))
        if not 1 <= index <= len(values):
            raise ValueError("invalid menu selection")
        return values[index - 1]

    def search(self, prompt, values, preferred, current):
        # Numeric dialog tags cannot be interpreted as switches, even for
        # externally sourced data. Filter all installed choices, not a hardcoded subset.
        values = list(dict.fromkeys(values))
        common = list(dict.fromkeys([v for v in [current, *preferred] if v in values]))
        while True:
            choice = self.choose(prompt, [(v, v) for v in common] +
                                 [(None, self.tr("Search all options...", "Поиск по всем вариантам…"))], current)
            if choice is not None:
                return choice
            query = self.dialog("--inputbox", self.tr("Search (empty = all)", "Поиск (пусто = все)"),
                                "0", "0", "").casefold()
            matches = [v for v in values if query in v.casefold()]
            if not matches:
                self.message("No matches. Try another search.", "Ничего не найдено. Измените запрос.")
                continue
            try:
                return self.choose(prompt, [(v, v) for v in matches], current)
            except Back:
                continue

    def language(self):
        choice = self.choose(self.tr("Welcome to OpiArch — interface language", "Добро пожаловать в OpiArch — язык интерфейса"), [("en", "English"), ("ru", "Русский")],
                             "ru" if self.ru else "en")
        self.ru = choice == "ru"

    def select_language(self):
        try:
            self.language()
            return True
        except Back:
            return False

    def ask_name(self, base):
        while True:
            name = self.dialog("--inputbox", self.tr("Administrator login (Latin letters, digits, _ or -)",
                               "Имя администратора (латиница, цифры, _ или -)"), "0", "0", "").strip()
            try:
                return base.username(name)
            except ValueError:
                self.message("Invalid or reserved login.", "Недопустимое или зарезервированное имя.")

    def ask_password(self, base, confirmation):
        while True:
            value = self.dialog("--passwordbox", self.tr(
                "Confirm password" if confirmation else "Administrator password (4+ characters; 12+ recommended)",
                "Повторите пароль" if confirmation else "Пароль администратора (от 4 символов, рекомендуется 12+)"),
                "0", "0")
            if confirmation:
                return value
            try:
                base.validate_password(value)
                return value
            except ValueError:
                self.message("Password rejected.", "Пароль не прошёл проверку.")

    def create_admin(self, base):
        try:
            self.language()
            # Credential values are captured from dialog output, not argv, and
            # never written to draft state. Existing backend locks root SSH.
            return base.create_admin(continue_local=True,
                                     ask_name=lambda: self.ask_name(base),
                                     ask_password=lambda confirm: self.ask_password(base, confirm))
        except Back:
            return None

    def network(self, current):
        rows = nmcli_rows("-f", "DEVICE,TYPE,STATE", "device", "status")
        ethernet = [r[0] for r in rows if len(r) == 3 and r[1] == "ethernet"]
        wifi = [r[0] for r in rows if len(r) == 3 and r[1] == "wifi"]
        options = [("keep", self.tr("Keep current connection / offline", "Оставить текущую сеть / офлайн"))]
        options += [("eth:" + dev, self.tr("Ethernet: ", "Проводная сеть: ") + dev) for dev in ethernet]
        options += [("wifi:" + dev, "Wi-Fi: " + dev) for dev in wifi]
        if not wifi:
            prompt = self.tr("No Wi-Fi interface. Firmware may be missing; Ethernet/offline is available.",
                             "Wi-Fi не обнаружен. Возможно, нет микропрограммы; доступен Ethernet или офлайн.")
        else:
            prompt = self.tr("Network connection (applied after confirmation)", "Сеть (применяется после подтверждения)")
        selection = self.choose(prompt, options, current.get("kind") if current else "keep")
        if not selection.startswith("wifi:"):
            return {"kind": selection}
        dev = selection[5:]
        records = nmcli_rows("-f", "SSID,SECURITY,SIGNAL", "device", "wifi", "list", "ifname", dev, "--rescan", "yes")
        found = {}
        for r in records:
            if len(r) == 3 and r[0] and r[0].isprintable() and not r[0].startswith("-"):
                found.setdefault(r[0], r[0] + " | " + r[1] + " | " + r[2] + "%")
        if not found:
            self.message("No networks found. Retry or use Ethernet.", "Сети не найдены. Повторите поиск или выберите Ethernet.")
            raise Back()
        ssid = self.choose(self.tr("Select Wi-Fi network", "Выберите сеть Wi-Fi"), list(found.items()),
                           current.get("ssid") if current else None)
        return {"kind": selection, "ssid": ssid}

    def apply_network(self, network):
        kind = network["kind"]
        if kind == "keep":
            return
        mode, dev = kind.split(":", 1)
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", dev) or dev.startswith("-"):
            raise ValueError("invalid interface")
        rows = nmcli_rows("-f", "DEVICE,TYPE", "device", "status")
        if [dev, "wifi" if mode == "wifi" else "ethernet"] not in rows:
            raise ValueError("selected network interface disappeared")
        # nmcli prompts on the actual local terminal; PSK is never in the
        # process arguments, wizard state, or summary.
        if mode == "wifi":
            ssid = network["ssid"]
            if not ssid or not ssid.isprintable() or ssid.startswith("-"):
                raise ValueError("invalid SSID")
            command = ["nmcli", "--ask", "device", "wifi", "connect", ssid, "ifname", dev]
        elif mode == "eth":
            command = ["nmcli", "--ask", "device", "connect", dev]
        else:
            raise ValueError("invalid network selection")
        subprocess.run(["/usr/bin/" + command[0], *command[1:]], check=True)

    def configure(self, base, desktop, name):
        # Called inside the same authenticated backend lock. Only non-secret
        # configuration is staged in memory. An interruption leaves CLI recovery.
        locales = locale_choices()
        zones = timezone_choices()
        keys = keymap_choices()
        default = desktop.DEFAULT.read_text().strip()
        data = desktop.read(desktop.MANIFEST)
        profiles = desktop.read(desktop.PROFILES)
        state = {"host": "opiarch", "locale": "ru_RU.UTF-8" if self.ru else "en_US.UTF-8",
                 "zone": "Europe/Moscow" if self.ru else "UTC", "keymap": "us",
                 "profile": default, "groups": [], "network": {"kind": "keep"}}
        profile_labels = {"cli": self.tr("Command line, no desktop", "Консоль, без графики"),
                          "phosh": self.tr("Touch / mobile", "Сенсорный интерфейс"),
                          "plasma": "KDE Plasma", "gnome": "GNOME", "xfce": "XFCE"}
        group_labels = {"console": self.tr("Console tools", "Консольные утилиты"),
                        "sound": self.tr("Sound", "Звук"), "browser": self.tr("Web browser", "Браузер"),
                        "development": self.tr("Development", "Разработка"),
                        "multimedia": self.tr("Multimedia", "Мультимедиа"),
                        "office": self.tr("Office", "Офис"), "touch": self.tr("Touch input", "Сенсорный ввод"),
                        "hardware": self.tr("GPU and video diagnostics", "Диагностика GPU и видео")}
        step = 0
        while step < 8:
            try:
                if step == 0:
                    value = self.dialog("--inputbox", self.tr("1/8 Device hostname", "1/8 Имя устройства"),
                                        "0", "0", state["host"])
                    state["host"] = base.hostname(value.strip())
                elif step == 1:
                    state["locale"] = self.search(self.tr("2/8 System language", "2/8 Язык системы"),
                        locales, ["en_US.UTF-8", "ru_RU.UTF-8", "de_DE.UTF-8", "uk_UA.UTF-8"], state["locale"])
                elif step == 2:
                    state["zone"] = self.search(self.tr("3/8 Time zone", "3/8 Часовой пояс"),
                        zones, ["UTC", "Europe/Moscow", "Europe/Berlin", "Asia/Yekaterinburg"], state["zone"])
                elif step == 3:
                    state["keymap"] = self.search(self.tr("4/8 Console keyboard layout", "4/8 Раскладка консоли"),
                        keys, ["us", "ru", "de", "uk"], state["keymap"])
                elif step == 4:
                    state["network"] = self.network(state["network"])
                elif step == 5:
                    choices = []
                    for profile in profiles:
                        missing = desktop.missing_packages(desktop.plan(profile, []))
                        status = self.tr("download needed", "нужно скачать") if missing else self.tr("installed", "установлено")
                        choices.append((profile, profile + " — " + profile_labels.get(profile, profile) + " (" + status + ")"))
                    state["profile"] = self.choose(self.tr("6/8 Desktop", "6/8 Рабочее окружение"), choices, state["profile"])
                elif step == 6:
                    args = ["--checklist", self.tr("7/8 Optional apps (Space selects)", "7/8 Приложения (пробел — выбор)"),
                            "0", "0", "10"]
                    groups = list(data["groups"])
                    for i, group in enumerate(groups, 1):
                        args += [str(i), group_labels.get(group, group),
                                 "on" if group in state["groups"] else "off"]
                    answer = self.dialog("--separate-output", *args)
                    state["groups"] = checklist_values(groups, answer)
                else:
                    result = desktop.plan(state["profile"], state["groups"])
                    missing = desktop.missing_packages(result)
                    text = "\n".join([self.tr("8/8 Apply settings?", "8/8 Применить настройки?"),
                        self.tr("Administrator: ", "Администратор: ") + name,
                        self.tr("Hostname: ", "Имя устройства: ") + state["host"],
                        self.tr("Language: ", "Язык: ") + state["locale"],
                        self.tr("Time zone: ", "Часовой пояс: ") + state["zone"],
                        self.tr("Console layout: ", "Раскладка консоли: ") + state["keymap"],
                        self.tr("Network: ", "Сеть: ") + clean(state["network"]["kind"] + " " + state["network"].get("ssid", "")),
                        self.tr("Desktop: ", "Окружение: ") + state["profile"],
                        self.tr("Groups: ", "Группы: ") + ", ".join(state["groups"]),
                        *[group_labels.get(group, group) + " — " + ", ".join(data["groups"][group])
                          for group in state["groups"]],
                        self.tr("Missing packages: ", "Недостающие пакеты: ") + (", ".join(missing) or self.tr("none", "нет")),
                        self.tr("Missing packages require a full signed upgrade and network access.",
                                "Недостающие пакеты требуют полного подписанного обновления и доступа к сети.") if missing else
                        self.tr("Offline configuration available.", "Доступна настройка без интернета.")])
                    if not self.confirm(text):
                        raise Back()
                    self.apply_network(state["network"])
                    print(self.tr("Applying settings...", "Применяем настройки..."), flush=True)
                    base.settings(state["host"], state["locale"], state["zone"], state["keymap"])
                    desktop.apply_locked(result, allow_install=bool(missing))
                    base.atomic(base.COMPLETE, json.dumps({"administrator": name, "profile": state["profile"],
                        "groups": state["groups"], "hostname": state["host"], "locale": state["locale"],
                        "timezone": state["zone"], "keymap": state["keymap"]}) + "\n")
                    if Path("/usr/share/opiarch/violet/foot.ini").is_file() and self.confirm(self.tr(
                            "Apply the optional OpiArch Violet Foot and Starship profiles?",
                            "Применить необязательные профили OpiArch Violet для Foot и Starship?")):
                        try:
                            styled = apply_violet_for_administrator(name)
                        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                            styled = False
                        if not styled:
                            print(self.tr("Review OpiArch Violet in Control Center after login.",
                                          "Проверьте OpiArch Violet в Центре управления после входа."), flush=True)
                    if self.confirm(self.tr("OpiArch is ready. Reboot now?", "OpiArch готова. Перезагрузить сейчас?")):
                        subprocess.run(["/usr/bin/systemctl", "reboot"], check=True)
                    return
                step += 1
            except Back:
                if step == 0:
                    if self.confirm(self.tr("Exit? Login as administrator to resume setup.",
                                            "Выйти? Для продолжения войдите как администратор.")):
                        return
                else:
                    step -= 1
            except ValueError as exc:
                if step == 7:
                    raise
                self.message("Invalid value: " + str(exc), "Недопустимое значение: " + str(exc))
