#!/usr/bin/python -I
# SPDX-License-Identifier: GPL-3.0-only
"""OpiArch greeting. Only local observations and existing caches are read."""
from concurrent.futures import ThreadPoolExecutor
import curses
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata

SYSTEM = Path("/etc/opiarch-greeting")
MODES = ("compact", "expanded", "fastfetch", "off")
LOGO = (
    r"  ___        _   _             _",
    r" / _ \ _ __ (_) / \   _ __ ___| |__",
    r"| | | | '_ \| |/ _ \ | '__/ __| '_ \ |",
    r"| |_| | |_) | / ___ \| | | (__| | | |",
    r" \___/| .__/|_/_/   \_\_|  \___|_| |_|",
    r"      |_|",
)


def config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opiarch"


def read(path, limit=65536):
    try:
        with Path(path).open("rb") as stream:
            value = stream.read(limit + 1)
        return value.decode("utf-8", errors="replace").strip() if len(value) <= limit else ""
    except OSError:
        return ""


def settings(folder=None):
    folder = folder if folder is not None else config()
    default = read(SYSTEM, 64)
    override = read(folder / "greeting", 64)
    return {
        "system": default if default in MODES else "compact",
        "user": override if override in (*MODES, "inherit") else "off" if (folder / "quiet-login").exists() else "inherit",
    }


def session():
    if os.geteuid() == 0 or not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    if os.environ.get("SSH_ORIGINAL_COMMAND"):
        return False
    terminal = os.ttyname(sys.stdin.fileno())
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_CLIENT"):
        return os.environ.get("SSH_TTY") == terminal
    return bool(re.fullmatch(r"/dev/(?:tty[0-9]+|ttyS[0-9]+|ttyAMA[0-9]+|hvc[0-9]+|console)", terminal))


def local(*args):
    try:
        result = subprocess.run(["/usr/bin/" + args[0], *args[1:]], capture_output=True,
                                stdin=subprocess.DEVNULL, text=True, errors="replace", timeout=0.4,
                                env={"LC_ALL": "C", "PATH": "/usr/bin"})
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def mapping(raw):
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def updates(now):
    folder = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "opiarch"
    cached = mapping(read(folder / "update-check.json", 1024**2))
    error = mapping(read(folder / "update-check-error.json", 16384))
    try:
        checked = datetime.fromisoformat(cached["checked_at"])
        age = (now - checked).total_seconds()
        count = cached["count"]
        if type(count) is int and count >= 0 and age >= 0:
            failed_at = error.get("checked_at")
            failed = isinstance(failed_at, str) and datetime.fromisoformat(failed_at) >= checked
            return count, age >= 86400 or failed
    except (KeyError, ValueError, TypeError):
        pass
    return None, False


def medium(source):
    if not source or not source.startswith("/dev/"):
        return None
    name = Path(source.split("[", 1)[0]).resolve().name
    path = Path("/sys/class/block") / name
    if re.fullmatch(r"nvme[0-9]+n[0-9]+(?:p[0-9]+)?", name):
        return "NVMe"
    match = re.fullmatch(r"(mmcblk[0-9]+)(?:p[0-9]+)?", name)
    if match:
        kind = read(Path("/sys/class/block") / match[1] / "device/type")
        return {"SD": "microSD", "MMC": "eMMC"}.get(kind)
    if any(re.fullmatch(r"usb[0-9]+", piece) for piece in path.resolve().parts):
        return "USB"
    return None


def addresses(raw):
    try:
        rows = json.loads(raw) if raw is not None else None
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    result = []
    for row in rows:
        name = row.get("ifname", "")
        if not re.fullmatch(r"[A-Za-z0-9_.:@-]{1,32}", name) or name == "lo":
            continue
        for address in row.get("addr_info", []):
            try:
                ip = ipaddress.ip_address(address["local"])
            except (KeyError, ValueError, TypeError):
                continue
            if address.get("scope") == "global" and not ip.is_loopback and not ip.is_unspecified:
                result.append((name, str(ip)))
    return result


def percentage(used, total):
    return round(100 * used / total) if total and 0 <= used <= total else None


def collect():
    with ThreadPoolExecutor(max_workers=6) as pool:
        future = {
            "ip": pool.submit(local, "ip", "-j", "address", "show", "up", "scope", "global"),
            "units": pool.submit(local, "systemctl", "--failed", "--no-legend", "--plain", "--no-pager"),
            "radios": pool.submit(local, "rfkill", "--json"),
            "clock": pool.submit(local, "timedatectl", "show", "-p", "NTPSynchronized"),
            "root": pool.submit(local, "findmnt", "-n", "-o", "SOURCE", "--mountpoint", "/"),
            "boot": pool.submit(local, "findmnt", "-n", "-o", "SOURCE", "--mountpoint", "/boot"),
        }
        local_data = {key: item.result() for key, item in future.items()}
    release = dict(line.split("=", 1) for line in read("/etc/os-release").splitlines() if "=" in line)
    dt = Path("/sys/firmware/devicetree/base")
    memory = {line.split(":")[0]: int(line.split()[1]) for line in read("/proc/meminfo").splitlines()
              if re.fullmatch(r"Mem(?:Total|Available):\s+[0-9]+ kB", line)}
    total, available = memory.get("MemTotal", 0), memory.get("MemAvailable")
    temperatures = []
    for sensor in Path("/sys/class/thermal").glob("thermal_zone*"):
        if re.search(r"cpu|soc", read(sensor / "type", 80), re.I):
            value = read(sensor / "temp", 16)
            if re.fullmatch(r"-?\d{1,6}", value) and -40000 <= int(value) <= 160000:
                temperatures.append(int(value) / 1000)
    try:
        disk = shutil.disk_usage("/")
        usage = percentage(disk.used, disk.total)
    except OSError:
        usage = None
    unit_rows = local_data["units"]
    snapshots = mapping(read("/.snapshots/opiarch-index.json", 1024**2)).get("points")
    wireless = Path("/sys/class/ieee80211")
    bluetooth = Path("/sys/class/bluetooth")
    radios = mapping(local_data.get("radios")).get("rfkilldevices", [])
    blocked = {}
    for kind in ("wlan", "bluetooth"):
        found = [row for row in radios if row.get("type") == kind]
        blocked[kind] = all(any(row.get(key) == "blocked" for key in ("soft", "hard"))
                            for row in found) if found else None
    rtc = list(Path("/sys/class/rtc").glob("rtc*"))
    up = read("/proc/uptime").split()
    try:
        uptime = int(float(up[0]))
    except (ValueError, IndexError, OverflowError):
        uptime = None
    kernel = os.uname().release
    reboot = None
    if Path("/run/reboot-required").exists():
        reboot = True
    elif Path("/usr/lib/modules").is_dir():
        running = Path("/usr/lib/modules") / kernel / "pkgbase"
        opiarch = any(read(path, 64) == "linux-opiarch" for path in Path("/usr/lib/modules").glob("*/pkgbase"))
        if running.is_file():
            reboot = False
        elif opiarch and "opiarch" in kernel:
            reboot = True
    now = datetime.now(timezone.utc)
    return {
        "version": read("/usr/share/opiarch/branding/release-version", 80) or release.get("VERSION_ID", "").strip('"'), "stage": release.get("VARIANT", "").strip('"'),
        "board": read(dt / "model", 256), "arch": os.uname().machine, "kernel": kernel,
        "uboot": read(dt / "chosen/u-boot,version", 256), "uptime": uptime, "load": os.getloadavg(),
        "temp": max(temperatures, default=None), "mem": percentage(total - available, total) if available is not None else None,
        "disk": usage, "media": (medium(local_data["boot"]), medium(local_data["root"])),
        "addresses": addresses(local_data["ip"]), "blocked": blocked,
        "memory_mib": (round((total - available) / 1024), round(total / 1024)) if available is not None else None,
        "wifi": any(wireless.glob("phy*")) if wireless.is_dir() else None,
        "bluetooth": any(bluetooth.glob("hci*")) if bluetooth.is_dir() else None,
        "rtc": any(read(path / "since_epoch", 32).isdigit() for path in rtc) if rtc else None,
        "ntp": {"NTPSynchronized=yes": True, "NTPSynchronized=no": False}.get(local_data["clock"]),
        "failed": len(unit_rows.splitlines()) if unit_rows is not None else None,
        "snapshots": len(snapshots) if isinstance(snapshots, list) else None,
        "updates": updates(now), "reboot": reboot,
    }


def clean(value, limit=82):
    return "".join(char for char in str(value or "") if not unicodedata.category(char).startswith("C"))[:limit]


def render(data, *, expanded=False, ru=False, color=False, width=80):
    def tr(en, russian):
        return russian if ru else en

    def colored(value, level=0):
        violet = "38;5;183" if "256color" in os.environ.get("TERM", "") else "35"
        val = {"normal": "32", "warning": "33", "error": "31", "brand": violet}.get(level)
        return f"\033[{val}m{value}\033[0m" if val and color else value

    unknown = tr("unavailable", "недоступно")
    def labeled(en, russian, value, level=0):
        line = f"{tr(en, russian)}  {value}"
        return colored(line, level)

    def shown(value):
        return str(value) if value is not None and value != "" else unknown

    def flag(value, positive=None, negative=None):
        return positive if value is True else negative if value is False else unknown

    def reading(value, suffix, warning, error):
        level = "warning" if value is None or value >= warning else "normal"
        if value is not None and value >= error:
            level = "error"
        return (f"{shown(value)}{suffix}" if value is not None else unknown, level)

    lines = [colored(item, "brand") for item in (LOGO if width >= 42 else ("OpiArch",))]
    version = " · ".join(shown(clean(data[key])) for key in ("version", "stage", "board", "arch"))
    lines.append(version)
    lines.append(labeled("Kernel", "Ядро", shown(clean(data["kernel"])) + " · U-Boot " + shown(clean(data["uboot"]))))
    up = data["uptime"]
    elapsed = (f"{up // 86400}d {up // 3600 % 24:02}:{up // 60 % 60:02}"
               if up is not None else unknown)
    numbers = data["load"] if expanded else data["load"][:1]
    temp, level = reading(data["temp"], "°C", 80, 90)
    lines.append(labeled("Uptime / load / CPU", "Работа / нагрузка / ЦП",
                         f"{elapsed} · {' / '.join(f'{n:.2f}' for n in numbers)} · {temp}", level))
    for labels, key in ((("Memory", "Память"), "mem"), (("Root usage", "Корневой раздел"), "disk")):
        value, level = reading(data[key], "%", 80, 95)
        if expanded and key == "mem" and data.get("memory_mib"):
            used, total = data["memory_mib"]
            value += f" ({used}/{total} MiB)"
        lines.append(labeled(*labels, value, level))
    lines.append(labeled("Boot / root", "Загрузка / корень", " / ".join(map(shown, data["media"]))))
    pairs = data["addresses"]
    if pairs is None:
        network = unknown
    elif not pairs:
        network = tr("no global addresses", "нет глобальных адресов")
    else:
        selected = pairs[:8] if expanded else pairs[:3]
        network = ", ".join(f"{name} {address}" for name, address in selected)
        if len(pairs) > len(selected):
            network += f" (+{len(pairs) - len(selected)})"
    lines.append(labeled("IP", "IP", network))
    detected, absent = tr("detected", "обнаружен"), tr("no device", "нет устройства")
    blocked = data.get("blocked", {})
    states = []
    for key, kind in (("wifi", "wlan"), ("bluetooth", "bluetooth")):
        states.append(tr("blocked (rfkill)", "заблокирован (rfkill)") if blocked.get(kind)
                      else flag(data[key], detected, absent))
    lines.append(labeled("Wi-Fi / Bluetooth", "Wi-Fi / Bluetooth", " / ".join(states),
                         "warning" if any(blocked.values()) else 0))
    sync = tr("synchronized", "синхронизирован")
    waiting = tr("not synchronized", "нет синхронизации")
    lines.append(labeled("RTC / NTP", "RTC / NTP", flag(data["rtc"], tr("readable", "читается"),
                         tr("read error", "ошибка чтения")) + " / " + flag(data["ntp"], sync, waiting),
                         "normal" if data["rtc"] and data["ntp"] else "warning"))
    lines.append(labeled("Failed services", "Сбойные службы", shown(data["failed"]),
                         "error" if data["failed"] else "warning" if data["failed"] is None else "normal"))
    count, stale = data["updates"]
    age = tr(" (stale)", " (устарело)") if stale else ""
    lines.append(labeled("Snapshots / updates", "Снимки / обновления",
                         f"{shown(data['snapshots'])} / {shown(count)}{age}", "warning" if stale or count is None else 0))
    reboot = flag(data["reboot"], tr("required", "нужна"),
                  tr("no kernel change detected", "смена ядра не обнаружена"))
    lines.append(labeled("Reboot", "Перезагрузка", reboot, "warning" if data["reboot"] is not False else "normal"))
    lines.append(tr("Manage  opiarch-config · opiarchctl modules", "Управление  opiarch-config · opiarchctl modules"))
    return "\n".join(lines)


def supports_color():
    terminal = os.environ.get("TERM", "")
    if terminal in {"", "dumb"} or "NO_COLOR" in os.environ:
        return False
    try:
        curses.setupterm(terminal, sys.stdout.fileno())
        return curses.tigetnum("colors") > 0
    except (OSError, curses.error):
        return False


def main():
    if sys.argv[1:] != ["--login"] or not session():
        return
    selected = settings()
    mode = selected["system"] if selected["user"] == "inherit" else selected["user"]
    if mode == "off":
        return
    color = supports_color()
    if mode == "fastfetch" and color and Path("/usr/bin/opiarch-fastfetch").is_file():
        try:
            subprocess.run(["/usr/bin/opiarch-fastfetch"], timeout=2, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return
    lang = next((os.environ.get(key) for key in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG")
                 if os.environ.get(key)), "")
    print(render(collect(), expanded=mode == "expanded", ru=lang.lower().startswith("ru"),
                 color=color, width=shutil.get_terminal_size((80, 24)).columns))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        # The greeting must never prevent access to the login shell.
        pass
