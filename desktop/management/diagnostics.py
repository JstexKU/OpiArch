# SPDX-License-Identifier: GPL-3.0-only
"""Explicit export schema. Raw inventories, logs and network data stay out."""
import json
import os
from pathlib import Path
import re

from .core import Error, SCHEMA_VERSION
from .system import inventory, pacman_packages, uptime

SECURE_VERSION = re.compile(r"[0-9][0-9.+:~-]{0,80}(?:-opiarch-pciefix|-ARCH)?")
SERVICES = ("NetworkManager.service", "sshd.service", "systemd-timesyncd.service")
SERVICE_STATES = {"active", "inactive", "failed", "enabled", "disabled", "masked"}


def number(source, name):
    value = source.get(name)
    return value if type(value) is int else None


def safe_version(value):
    return value if isinstance(value, str) and SECURE_VERSION.fullmatch(value) else None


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
        "packages": {name: safe_version(value) for name, value in pacman_packages().items()},
        "memory_bytes": {name: number(mem, name) for name in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")},
        "root_free_bytes": number(root, "free_bytes"), "root_total_bytes": number(root, "total_bytes"),
        "services": running,
    }


def render(data, format="json"):
    if format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if format == "txt":
        return "OpiArch diagnostics (redacted)\n" + "\n".join(
            f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in data.items()) + "\n"
    raise Error("INVALID_ARGUMENT")


def export(path, content):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    # Exclusive creation prevents overwrites and follows no final symlink.
    fd = os.open(Path(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(content)
