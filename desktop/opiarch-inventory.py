#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Unprivileged, local-only system inventory for CLI and Control Center."""
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess


def text(path):
    try:
        return Path(path).read_text().replace("\0", "").strip()
    except OSError:
        return None


def number(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def query(*args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=3)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def package_version(name):
    result = query("/usr/bin/pacman", "-Q", name)
    return result.partition(" ")[2] if result else None


def bootloader_status():
    status = query("/usr/bin/opiarch-boot", "status")
    if status:
        try:
            return json.loads(status)
        except ValueError:
            pass
    return {}


def directories(pattern):
    return sorted(Path("/").glob(pattern))


def inventory():
    u = os.uname()
    root = shutil.disk_usage("/")
    memory = {}
    for line in (text("/proc/meminfo") or "").splitlines():
        key, _, value = line.partition(":")
        if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            n = number(value.split()[0]) if value.split() else None
            memory[key] = n * 1024 if n is not None else None
    net = []
    for p in directories("sys/class/net/*"):
        if p.name != "lo":
            net.append({"interface": p.name, "state": text(p / "operstate")})
    governors = []
    for p in directories("sys/devices/system/cpu/cpufreq/policy*"):
        governors.append({"policy": p.name, "current": text(p / "scaling_governor"),
                          "available": (text(p / "scaling_available_governors") or "").split()})
    thermal = []
    for p in directories("sys/class/thermal/thermal_zone*"):
        n = number(text(p / "temp"))
        if n is not None and -40000 <= n <= 200000:
            thermal.append({"zone": text(p / "type") or p.name, "celsius": n / 1000})
    zram = [{"device": p.name, "bytes": number(text(p / "disksize")),
             "compression": text(p / "comp_algorithm")} for p in directories("sys/block/zram*")]
    services = {name: query("systemctl", "is-enabled", name)
                for name in ("NetworkManager.service", "sshd.service", "systemd-timesyncd.service")}
    # is-active exits nonzero for inactive/failed; preserve unknown rather
    # than invent a live state when no systemd bus is available.
    active = {name: query("systemctl", "is-active", name) for name in services}
    boot = bootloader_status()
    os_release = {}
    try:
        os_release = platform.freedesktop_os_release()
    except OSError:
        pass
    image_commit = text("/usr/share/opiarch/engineering-validation.txt")
    return {"os_name": os_release.get("PRETTY_NAME"),
            "os_version": os_release.get("VERSION_ID") or
                          (image_commit[:12] if image_commit else os_release.get("BUILD_ID")),
            "os_variant": os_release.get("VARIANT"),
            "branding_version": package_version("opiarch-branding"),
            "bootloader_package_version": package_version("uboot-opiarch"),
            "bootloader_running_version": boot.get("bootloader_version"),
            "spi_writes_enabled": boot.get("writes_enabled"),
            "board": text("/sys/firmware/devicetree/base/model"), "hostname": u.nodename,
            "kernel": u.release, "architecture": u.machine, "memory_bytes": memory,
            "root": {"filesystem": query("findmnt", "-n", "-o", "FSTYPE", "--target", "/"),
                     "total_bytes": root.total, "free_bytes": root.free},
            "network": net, "services_enabled": services, "services_active": active,
            "governors": governors, "thermal": thermal, "zram": zram,
            "boot_target": query("systemctl", "get-default"),
            "note": "Local read-only inventory; absent hardware or unavailable services are unknown."}


def main():
    print(json.dumps(inventory(), indent=2))


if __name__ == "__main__":
    main()
