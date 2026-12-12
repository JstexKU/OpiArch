# SPDX-License-Identifier: GPL-3.0-only
"""System, software, performance and regional status."""
from pathlib import Path
import os
import re
import time

from .core import json_tool, text, tool, unavailable


def inventory(optional=False):
    return json_tool("opiarch-inventory", optional=optional)


def mount(target):
    result = json_tool("findmnt", "-J", "-b", "-o", "SOURCE,FSTYPE,TARGET,AVAIL",
                       "--mountpoint", target, optional=True)
    return next(iter(result.get("filesystems", [])), None) if result else None


def compatible():
    try:
        return Path("/sys/firmware/devicetree/base/compatible").read_bytes().decode(errors="replace").split("\0")[:-1]
    except OSError:
        return None


def uptime():
    values = (text("/proc/uptime") or "").split()
    return float(values[0]) if values else None


def clock_status():
    queried = tool("timedatectl", "show", "-p", "NTP", "-p", "NTPSynchronized",
                   "-p", "LocalRTC", "-p", "RTCTimeUSec", optional=True)
    values = dict(line.split("=", 1) for line in (queried or "").splitlines() if "=" in line)
    clock = Path("/var/lib/systemd/timesync/clock")
    try:
        last_known = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(clock.stat().st_mtime))
    except OSError:
        last_known = None
    boolean = {"yes": True, "no": False}
    return {"rtc_detected": any(Path("/sys/class/rtc").glob("rtc*")),
            "rtc_time": values.get("RTCTimeUSec") or None, "rtc_local": boolean.get(values.get("LocalRTC")),
            "ntp_enabled": boolean.get(values.get("NTP")), "ntp_synchronized": boolean.get(values.get("NTPSynchronized")),
            "saved_clock": last_known}


def system():
    status = inventory()
    cpu = json_tool("lscpu", "-J", optional=True)
    return status | {
        "cpu": cpu.get("lscpu") if cpu else None, "dt_compatible": compatible(),
        "uptime_seconds": uptime(), "root_mount": mount("/"), "boot_mount": mount("/boot"),
        "image_commit": image_commit(),
        "clock": clock_status(),
        "profile": (json_tool("opiarch-desktop", "status", optional=True) or {}).get("profile"),
    }


def image_commit():
    value = text("/usr/share/opiarch/engineering-validation.txt")
    return value if value and re.fullmatch(r"[a-f0-9]{40,64}", value) else None


def pacman_packages():
    names = ("opiarch-management", "opiarch-control-center", "opiarch-branding",
             "linux-opiarch", "linux-aarch64", "uboot-opiarch", "pacman")
    result = tool("pacman", "-Q", *names, optional=True, accepted=(0, 1))
    found = dict(line.split(maxsplit=1) for line in (result or "").splitlines() if " " in line)
    return {name: found.get(name) for name in names}


def last_upgrade(path=Path("/var/log/pacman.log")):
    try:
        with path.open("rb") as logfile:
            length = logfile.seek(0, 2)
            logfile.seek(max(length - 512 * 1024, 0))
            recent = logfile.read().decode(errors="replace")
    except OSError:
        return None
    pending = False
    last = None
    for line in recent.splitlines():
        if "[PACMAN] starting full system upgrade" in line:
            pending = True
        elif pending and "[ALPM] transaction completed" in line:
            last = line.partition("]")[0].removeprefix("[")
            pending = False
        elif "[PACMAN] Running " in line:
            pending = False
    return last


def updates():
    from . import packages
    previous = packages.latest()
    repos = tool("pacman-conf", "--repo-list", optional=True)
    sig = tool("pacman-conf", "SigLevel", optional=True)
    keys = Path("/etc/pacman.d/gnupg")
    return {
        "packages": pacman_packages(), "running_kernel": os.uname().release,
        "repositories": repos.splitlines() if repos is not None else None,
        "default_siglevel": sig.split() if sig else None,
        "repo_signature_levels": {repo: tool("pacman-conf", "--repo", repo, "SigLevel", optional=True)
                                  for repo in (repos or "").splitlines() if re.fullmatch(r"[\w.+-]+", repo)},
        "keyring_present": (keys / "pubring.gpg").is_file() or (keys / "pubring.kbx").is_file(),
        "key_trust_verified": None,
        "transaction_pending": Path("/var/lib/pacman/db.lck").exists(),
        "checked_at": previous.get("checked_at"), "pending_packages": previous.get("count"),
        "download_bytes": previous.get("download_bytes"),
        "last_review": previous if previous.get("checked_at") else None,
        "last_full_upgrade_in_log": last_upgrade(),
        "channels": {name: {"configured": any(repo == name or repo == "opiarch-" + name
                                             for repo in (repos or "").splitlines())}
                     for name in ("stable", "testing")},
        "capabilities": {"check_updates": unavailable(
            "Package database freshness is unknown. A safe updates service is planned for OPI-012.",
            "Актуальность баз неизвестна. Безопасная проверка запланирована в OPI-012.")},
    }


def cpu_ticks():
    fields = (text("/proc/stat") or "").splitlines()
    if not fields or not fields[0].startswith("cpu "):
        return None
    values = list(map(int, fields[0].split()[1:9]))
    return sum(values), sum(values[3:5])


def cpu_usage():
    first = cpu_ticks()
    if first is None:
        return None
    time.sleep(0.15)
    second = cpu_ticks()
    if second is None or second[0] <= first[0]:
        return None
    busy = 1 - (second[1] - first[1]) / (second[0] - first[0])
    return round(max(0, min(busy, 1)) * 100, 1)


def performance():
    info = inventory(optional=True) or {}
    frequencies = {f.parent.name: int(value) for f in Path("/sys/devices/system/cpu/cpufreq").glob("policy*/scaling_cur_freq")
                   if (value := text(f)) and value.isdecimal()}
    gpu = sorted({str(item.resolve().name) for item in Path("/sys/class/drm").glob("card*/device/driver") if item.exists()})
    power = {path.parent.name: int(value) / 1_000_000 for path in Path("/sys/class/power_supply").glob("*/power_now")
             if (value := text(path)) and value.lstrip("-").isdecimal()}
    return {"cpu_usage_percent": cpu_usage(), "cpu_frequency_khz": frequencies,
            "load_average": list(os.getloadavg()), "gpu_drivers": gpu, "power_watts": power or None,
            **{key: info.get(key) for key in ("governors", "thermal", "memory_bytes", "zram")},
            "presets": ["Power Saver", "Balanced", "Performance", "Custom"],
            "capabilities": {"set_preset": unavailable(
                "Power presets and voltage control are not qualified.", "Профили питания и управление напряжением не проверены.")}}


def parse_config(path, allowed):
    values = {}
    for line in (text(path) or "").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in allowed:
            values[key] = value.strip().strip('"')
    return values


def regional():
    timezone = Path("/etc/localtime").resolve()
    zoneinfo = Path("/usr/share/zoneinfo")
    return {"hostname": os.uname().nodename,
            "locale": parse_config("/etc/locale.conf", {"LANG", "LC_MESSAGES"}),
            "console": parse_config("/etc/vconsole.conf", {"KEYMAP", "FONT"}),
            "timezone": str(timezone.relative_to(zoneinfo)) if timezone.is_relative_to(zoneinfo) else None,
            "locale_change": "new-login", "keyboard_change": "new-console-or-reboot",
            "capabilities": {"apply": {"available": Path("/usr/lib/opiarch/firstboot-core.py").is_file(),
                                       "authorization": "root"}}}
