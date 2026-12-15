# SPDX-License-Identifier: GPL-3.0-only
"""Read-only network, storage and bootloader adapters."""
import hashlib
from pathlib import Path
import re

from .core import json_tool, text, tool, unavailable
from .system import mount, pacman_packages


def describe_disk(node):
    name = node["name"]
    sysfs = Path("/sys/class/block") / name
    native = text(sysfs / "device/type")
    media = {"SD": "microsd", "MMC": "emmc"}.get(native)
    children = [describe_disk(child) for child in node.get("children", [])]
    mounts = set(point for point in (node.get("mountpoints") or []) if point)
    roles = [role for point, role in (("/", "system"), ("/boot", "boot"), ("/.snapshots", "recovery"))
             if point in mounts or any(role in child["roles"] for child in children)]
    holders = sorted(entry.name for entry in (sysfs / "holders").glob("*"))
    busy = bool(mounts or holders or
                node.get("type") not in {"disk", "part"} or any(child["busy"] for child in children))
    temperature = None
    for sensor in (sysfs / "device/hwmon").glob("hwmon*/temp1_input"):
        value = text(sensor)
        if value and re.fullmatch(r"-?\d{1,6}", value):
            temperature = int(value) / 1000
            break
    return node | {"medium": media or node.get("tran"), "children": children, "roles": roles,
                   "holders": holders, "busy": busy, "temperature_c": temperature,
                   "device_state": text(sysfs / "device/state")}


def storage():
    data = json_tool("lsblk", "-J", "-b", "-o",
                     "NAME,PATH,TYPE,MODEL,VENDOR,SERIAL,SIZE,FSTYPE,MOUNTPOINTS,FSAVAIL,FSUSED,TRAN,PKNAME,RO", optional=True)
    root = mount("/")
    mounted_subvolumes = None
    if root and root["fstype"] == "btrfs":
        mounts = json_tool("findmnt", "-J", "-l", "-t", "btrfs", "-o", "TARGET,UUID,FSROOT", optional=True)
        if mounts:
            entries = mounts.get("filesystems", [])
            uuid = next((row["uuid"] for row in entries if row["target"] == "/"), None)
            mounted_subvolumes = [{"target": row["target"], "subvolume": row["fsroot"]}
                                  for row in entries if uuid and row["uuid"] == uuid]
    return {
        "devices": [describe_disk(disk) for disk in data["blockdevices"]] if data else None,
        "root_mount": root, "boot_mount": mount("/boot"),
        "mounted_subvolumes": mounted_subvolumes,
        "btrfs_subvolumes": tool("btrfs", "subvolume", "list", "/", optional=True),
        "migration": json_tool("opiarch-install", "plan", optional=True),
        "capabilities": {"migrate": unavailable(
            "Physical installation awaits NVMe/eMMC boot and recovery qualification.",
            "Для записи на NVMe/eMMC нужна физическая проверка загрузки и восстановления.")},
    }


def snapshots():
    root = mount("/")
    snapshots_mount = mount("/.snapshots")
    btrfs = root.get("fstype") == "btrfs" if root else None
    return {
        "btrfs": btrfs, "root_mount": root, "snapshot_mount": snapshots_mount,
        "subvolumes": tool("btrfs", "subvolume", "list", "/", optional=True) if btrfs else None,
        "snapshots": tool("btrfs", "subvolume", "list", "-s", "/", optional=True) if btrfs else None,
        "tools": {name: Path("/usr/bin", name).is_file() for name in ("btrfs", "snapper", "borg", "restic")},
        "recovery": bootloader_recovery(json_tool("opiarch-boot", "status", optional=True)),
        "capabilities": {action: unavailable(
            "Snapshot lifecycle and rollback are deferred to OPI-013.",
            "Управление снимками и откат запланированы в OPI-013.")
            for action in ("create", "before_update", "retention", "rollback")},
    }


def service(name):
    result = tool("systemctl", "show", "--no-pager", "-p", "LoadState", "-p",
                  "ActiveState", "-p", "UnitFileState", name, optional=True)
    return dict(line.split("=", 1) for line in result.splitlines() if "=" in line) if result else None


def ap6256_firmware(root=Path("/usr/lib/firmware/brcm")):
    manifest = (text("/usr/lib/opiarch/firmware/ap6256-manifest.sha256") or
                text("/usr/lib/opiarch/firmware/confirmed.sha256"))
    if manifest is None:
        return None
    status = {}
    for checksum, name in (line.split() for line in manifest.splitlines()):
        path = root / name
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024**2:
                status[name] = "missing" if not path.exists() else "damaged"
            else:
                status[name] = "verified" if hashlib.sha256(path.read_bytes()).hexdigest() == checksum else "damaged"
        except OSError:
            status[name] = None
    return status


def network():
    paths = sorted(Path("/sys/class/net").glob("*"))
    addresses = json_tool("ip", "-j", "address", optional=True)
    nm = tool("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status", optional=True)
    nic = [{"interface": p.name, "wireless": (p / "wireless").is_dir() or (p / "phy80211").exists(),
            "state": text(p / "operstate"), "speed_mbps": text(p / "speed")} for p in paths]
    bluetooth = list(Path("/sys/class/bluetooth").glob("hci*"))
    wireless = any(item["wireless"] for item in nic) or bool(list(Path("/sys/class/ieee80211").glob("phy*")))
    return {
        "ap6256_firmware": ap6256_firmware(),
        "interfaces": nic, "addresses": addresses,
        "routes_v4": json_tool("ip", "-j", "-4", "route", optional=True),
        "routes_v6": json_tool("ip", "-j", "-6", "route", optional=True),
        "nameservers": tool("resolvectl", "dns", optional=True),
        "network_manager_devices": nm.splitlines() if nm is not None else None,
        "rfkill": json_tool("rfkill", "--json", optional=True),
        "wifi": {"kernel_device_detected": wireless, "firmware_health": None},
        "bluetooth": {"kernel_controller_detected": bool(bluetooth), "firmware_health": None,
                      "powered": bluetooth_current()},
        "services": {name: service(name) for name in
                     ("NetworkManager.service", "systemd-resolved.service", "sshd.service", "bluetooth.service")},
        "capabilities": {"connection_editor": {"available": Path("/usr/bin/nm-connection-editor").is_file()},
                         "nm_session_authorization": {"available": nm is not None}},
    }


def bootloader_recovery(data):
    return {"reference_recovery_access_qualified": data.get("reference_recovery_access_qualified")
            if data else None, "running_in_recovery": None}


def bootloader():
    state = json_tool("opiarch-boot", "status")
    check = json_tool("opiarch-boot", "check", "--medium", "spi", optional=True)
    backups = Path("/var/lib/opiarch/spi-backups")
    try:
        # Count entries only. Never open backup files or expose their paths.
        entries = sum(1 for path in backups.iterdir() if path.is_dir() and not path.is_symlink())
    except OSError:
        entries = None
    return {
        "board": state.get("model"), "board_compatible": state.get("compatible"),
        "installed_uboot_package": pacman_packages().get("uboot-opiarch"),
        "running_uboot": state.get("bootloader_version"), "mtd": state.get("mtd"),
        "local_spi_image": check, "backup_directory_count": entries,
        "recovery": bootloader_recovery(state),
        "spi_gates": {key: state.get(key) for key in ("writes_enabled", "physical_write_qualified",
            "write_policy_configured", "first_write_qualification_enabled", "first_write_policy_configured")},
        "capabilities": {"write_spi": unavailable(
            "Public SPI writes are closed. Keep a working compatible bootloader. SPI update is optional.",
            "Публичная запись закрыта. Можно оставить рабочий совместимый загрузчик. Обновлять SPI необязательно.")},
    }


def bluetooth_current():
    details = tool("bluetoothctl", "show", optional=True)
    if details:
        for line in details.splitlines():
            if line.strip() in {"Powered: yes", "Powered: no"}:
                return "on" if line.strip().endswith("yes") else "off"
    return None


def plan_bluetooth(value):
    from .core import Error, digest, localized
    if value not in {"on", "off"}:
        raise Error("INVALID_ARGUMENT")
    current = bluetooth_current()
    if current is None:
        raise Error("PRECONDITION_FAILED")
    change = {"current": current, "proposed": value}
    return change | {"plan_token": digest(change), "authorization": "root",
                     "affected": ["bluetooth-controller"], "requires_reboot": False,
                     "rollback": {"available": True},
                     "warnings": [localized("Connected Bluetooth devices may disconnect.",
                                            "Подключённые устройства Bluetooth могут отключиться.")]}


def apply_bluetooth(value, token):
    import os
    from .core import Error, require_token
    from .regional import STATE, vendor
    require_token(token)
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    if not (STATE / "setup-complete").is_file() or not (STATE / "admin-ready").is_file():
        raise Error("PRECONDITION_FAILED")
    try:
        with vendor()["locked"]():
            change = plan_bluetooth(value)
            if change["plan_token"] != token:
                raise Error("STALE_PLAN")
            if change["current"] != value:
                tool("bluetoothctl", "power", value)
            if bluetooth_current() != value:
                raise Error("OPERATION_FAILED")
    except BlockingIOError:
        raise Error("BUSY") from None
    return {"powered": value, "verified": True, "requires_reboot": False}
