# SPDX-License-Identifier: GPL-3.0-only
"""System, software, performance and regional status."""
from pathlib import Path
import os
import re
import time

from .core import Error, json_tool, text, tool, unavailable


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
    from . import rtc
    queried = tool("timedatectl", "show", "-p", "NTP", "-p", "NTPSynchronized",
                   "-p", "LocalRTC", "-p", "RTCTimeUSec", optional=True)
    values = dict(line.split("=", 1) for line in (queried or "").splitlines() if "=" in line)
    clock = Path("/var/lib/systemd/timesync/clock")
    try:
        last_known = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(clock.stat().st_mtime))
    except OSError:
        last_known = None
    boolean = {"yes": True, "no": False}
    now = time.time()
    return {"system_time": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
            "utc_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "rtc_detected": any(Path("/sys/class/rtc").glob("rtc*")),
            "rtc_time": values.get("RTCTimeUSec") or None, "rtc_local": boolean.get(values.get("LocalRTC")),
            "ntp_enabled": boolean.get(values.get("NTP")), "ntp_synchronized": boolean.get(values.get("NTPSynchronized")),
            "saved_clock": last_known} | rtc.status()


def system():
    status = inventory()
    cpu = json_tool("lscpu", "-J", optional=True)
    management_version = pacman_packages()["opiarch-management"]
    return status | {
        "cpu": cpu.get("lscpu") if cpu else None, "dt_compatible": compatible(),
        "uptime_seconds": uptime(), "root_mount": mount("/"), "boot_mount": mount("/boot"),
        "image_commit": image_commit(),
        "update_commit": update_commit(management_version),
        "management_package_version": management_version,
        "clock": clock_status(),
        "profile": (json_tool("opiarch-desktop", "status", optional=True) or {}).get("profile"),
    }


def image_commit():
    value = text("/usr/share/opiarch/engineering-validation.txt")
    return value if value and re.fullmatch(r"[a-f0-9]{40,64}", value) else None


def update_commit(version):
    if not version:
        return None
    path = "/usr/share/opiarch/management-build"
    value = text(path)
    fields = value.split() if value else []
    if len(fields) != 2 or fields[0] != version or not re.fullmatch(r"[a-f0-9]{40}", fields[1]):
        return None
    if tool("pacman", "-Qqo", "--", path, optional=True) != "opiarch-management":
        return None
    return fields[1]


def pacman_packages():
    names = ("opiarch-management", "opiarch-control-center", "opiarch-branding",
             "linux-opiarch", "linux-aarch64", "uboot-opiarch", "pacman")
    result = tool("pacman", "-Q", *names, optional=True, accepted=(0, 1))
    found = dict(line.split(maxsplit=1) for line in (result or "").splitlines() if " " in line)
    if "pacman" not in found:
        banner = tool("pacman", "--version", optional=True) or ""
        version = re.search(r"\bPacman v([0-9][0-9.]+)", banner)
        if version:
            found["pacman"] = version[1]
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
    from . import packages, repository
    try:
        managed = repository.status()
    except (Error, OSError):
        managed = None
    previous = packages.latest()
    repos = tool("pacman-conf", "--repo-list", optional=True)
    sig = tool("pacman-conf", "SigLevel", optional=True)
    effective = {}
    for repo in (repos or "").splitlines():
        if re.fullmatch(r"[\w.+-]+", repo):
            levels = tool("pacman-conf", "--repo", repo, "SigLevel", optional=True)
            effective[repo] = None if levels is None else levels.split() or (sig or "").split()
    keys = Path("/etc/pacman.d/gnupg")
    return {
        "packages": pacman_packages(), "running_kernel": os.uname().release,
        "managed_repository": managed,
        "repositories": repos.splitlines() if repos is not None else None,
        "default_siglevel": sig.split() if sig else None,
        "repo_signature_levels": effective,
        "keyring_present": (keys / "pubring.gpg").is_file() or (keys / "pubring.kbx").is_file(),
        "key_trust_verified": None,
        "transaction_pending": Path("/var/lib/pacman/db.lck").exists(),
        "checked_at": previous.get("checked_at"), "pending_packages": previous.get("count"),
        "download_bytes": previous.get("download_bytes"),
        "last_review": previous if previous.get("checked_at") and previous.get("plan_token") else None,
        "last_failed_check": packages.last_failed_check() or None,
        "last_full_upgrade_in_log": last_upgrade(),
        "channels": {name: {"configured": any(repo == name or repo == "opiarch-" + name
                                             for repo in (repos or "").splitlines())}
                     for name in ("stable", "testing")},
        "capabilities": {"check_updates": {"available": True} if Path("/usr/bin/checkupdates").is_file() else unavailable(
            "Install pacman-contrib to check for updates.",
            "Для проверки обновлений установите pacman-contrib.")},
    }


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
            "clock": clock_status(),
            "locale_change": "new-login", "keyboard_change": "new-console-or-reboot",
            "capabilities": {"apply": {"available": Path("/usr/lib/opiarch/firstboot-core.py").is_file(),
                                       "authorization": "root"}}}
