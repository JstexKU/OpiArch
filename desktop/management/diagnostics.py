# SPDX-License-Identifier: GPL-3.0-only
"""Explicit export schema. Raw inventories, logs and network data stay out."""
import json
import os
from pathlib import Path
import re

from .core import Error, SCHEMA_VERSION
from .system import inventory, pacman_packages, uptime

SECURE_VERSION = re.compile(r"[0-9][0-9.+:~-]{0,80}(?:-opiarch-pciefix|-ARCH)?")
PACMAN_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}\.r[0-9]{1,6}\.g[0-9a-f]{7,40}-[0-9]+(?:\.[0-9]+)?")
SERVICES = ("NetworkManager.service", "sshd.service", "systemd-timesyncd.service")
SERVICE_STATES = {"active", "inactive", "failed", "enabled", "disabled", "masked"}


def number(source, name):
    value = source.get(name)
    return value if type(value) is int else None


def safe_version(value, package=None):
    if not isinstance(value, str):
        return None
    if SECURE_VERSION.fullmatch(value) or package == "pacman" and PACMAN_VERSION.fullmatch(value):
        return value
    return None


def boot_failure():
    from .boot_manager import LAST_ERROR
    from .installer import DETAILS
    try:
        record = json.loads(LAST_ERROR.read_text())
        if (isinstance(record, dict) and record.get("operation") in ("switch-status", "switch-plan", "switch-apply")
                and isinstance(record.get("stage"), str) and record["stage"].startswith("BOOT_")
                and record["stage"] in DETAILS and type(record.get("time")) is int):
            return {k: record[k] for k in ("operation", "stage", "time")} | {
                "cause": record.get("cause") if record.get("cause") in (
                    "unknown_parameter", "fsconfig", "modules", "initramfs", "kernel") else None,
                "filesystem": record.get("filesystem") if record.get("filesystem") in ("vfat", "btrfs") else None,
                "status": record.get("status") if type(record.get("status")) is int else None}
    except (OSError, ValueError):
        pass
    return None


def report():
    info = inventory(optional=True) or {}
    root = info.get("root", {})
    mem = info.get("memory_bytes", {})
    running = {name: value if value in SERVICE_STATES else None
               for name in SERVICES if (value := info.get("services_active", {}).get(name)) is not None}
    return {
        "schema_version": SCHEMA_VERSION, "redacted": True,
        "architecture": os.uname().machine if os.uname().machine in {"aarch64", "x86_64", "armv7l"} else None,
        "kernel": safe_version(info.get("kernel")), "uptime_seconds": uptime(),
        "packages": {name: safe_version(value, name) for name, value in pacman_packages().items()},
        "memory_bytes": {name: number(mem, name) for name in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")},
        "root_free_bytes": number(root, "free_bytes"), "root_total_bytes": number(root, "total_bytes"),
        "services": running, "last_boot_failure": boot_failure(),
    }


def render(data, format="json"):
    if format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if format == "txt":
        def lines(values, indentation=""):
            for key, value in values.items():
                heading = key.replace("_", " ")
                if isinstance(value, dict):
                    yield f"{indentation}{heading}"
                    yield from lines(value, indentation + "  ")
                else:
                    if type(value) is int and (key.endswith("_bytes") or indentation and
                            key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}):
                        value = f"{value / 1024**2:.1f} MiB"
                    yield f'{indentation}{heading}: {value if value is not None else "Unknown"}'
        return "OpiArch diagnostics (redacted)\n" + "\n".join(lines(data)) + "\n"
    raise Error("INVALID_ARGUMENT")


def export(path, content):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    # Exclusive creation prevents overwrites and follows no final symlink.
    fd = os.open(Path(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(content)
