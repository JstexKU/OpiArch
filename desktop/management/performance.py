# SPDX-License-Identifier: GPL-3.0-only
"""Read Linux telemetry and apply a bounded, reviewed performance policy."""
import hashlib
import json
import os
from pathlib import Path
import re
import time

from . import snapshots
from .core import Error, digest, localized, require_token, text, tool, unavailable

SYS = Path("/sys")
PROC = Path("/proc")
CONFIG = Path("/etc/opiarch/performance.json")
ZRAM = Path("/etc/systemd/zram-generator.conf.d/60-opiarch.conf")
MARK = "# Managed by OpiArch Performance Manager\n"
PRESETS = ("power-saver", "balanced", "performance", "server", "custom", "default")
PREFS = {"power-saver": ("powersave", "conservative"),
         "balanced": ("schedutil", "ondemand", "simple_ondemand"),
         "performance": ("performance",), "server": ("schedutil", "ondemand")}
DETAILS = {
    "PERFORMANCE_OWNER": ("Another power service manages these controls. Use the desktop power settings.",
                          "Этими параметрами управляет другая служба. Используйте настройки питания окружения."),
    "PERFORMANCE_UNAVAILABLE": ("The selected control is unavailable or the hardware changed.",
                                "Выбранная настройка недоступна или оборудование изменилось."),
    "PERFORMANCE_WRITE": ("The setting failed. Earlier changes were reversed where possible.",
                          "Настройка не применена. Предыдущие изменения восстановлены, где это возможно."),
    "PERFORMANCE_ROLLBACK": ("One or more previous settings could not be restored. Check the displayed current values.",
                             "Часть предыдущих параметров не восстановилась. Проверьте текущие значения."),
    "PERFORMANCE_HOT": ("The temperature is above the warning threshold. Let the system cool before retrying.",
                        "Температура выше порога предупреждения. Дайте системе остыть."),
    "PERFORMANCE_ZRAM": ("This zram-generator configuration would replace administrator settings.",
                         "Эта настройка ZRAM заменила бы конфигурацию администратора."),
}


def fail(reason, code="PRECONDITION_FAILED"):
    raise Error(code, reason, localized(*DETAILS[reason]))


def get(path):
    # procfs and sysfs paths come from fixed selectors.
    return text(path)


def number(value):
    return int(value) if value and re.fullmatch(r"-?\d+", value) else None


def ints(value):
    return sorted({int(item) for item in (value or "").split() if item.isdecimal()})


def leaves(path):
    return [p for p in sorted(path.glob("*")) if p.is_dir()]


def enumerate_controls():
    result = {}
    for location, prefix in ((SYS / "devices/system/cpu/cpufreq", "cpu"), (SYS / "class/devfreq", "gpu")):
        for directory in leaves(location):
            if prefix == "cpu" and not re.fullmatch(r"policy[0-9]+", directory.name):
                continue
            if prefix == "gpu" and (directory / "device/driver").resolve().name != "panfrost":
                continue
            if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}", directory.name):
                continue
            resolved = directory.resolve()
            if not resolved.is_relative_to(SYS / "devices"):
                continue
            if prefix == "cpu":
                paths = dict(governor="scaling_governor", minimum="scaling_min_freq", maximum="scaling_max_freq")
                available = "scaling_available_governors"
                rates = "scaling_available_frequencies"
                physical_rates = ("cpuinfo_min_freq", "cpuinfo_max_freq")
                current = "scaling_cur_freq"
            else:
                paths = dict(governor="governor", minimum="min_freq", maximum="max_freq")
                available = "available_governors"
                rates = "available_frequencies"
                physical_rates = (None, None)
                current = "cur_freq"
            values = {key: get(resolved / rel) for key, rel in paths.items()}
            frequencies = ints(get(resolved / rates))
            limits = [number(get(resolved / key)) if key else None for key in physical_rates]
            if frequencies:
                limits = [frequencies[0], frequencies[-1]]
            if limits[0] is not None and limits[1] is not None and limits[0] > limits[1]:
                limits = [None, None]
            result[prefix + ":" + directory.name] = {
                "path": resolved, "fields": paths, "current": values,
                "governors": (get(resolved / available) or "").split(), "frequencies": frequencies,
                "limits": limits, "current_frequency": number(get(resolved / current)),
                "unit": "kHz" if prefix == "cpu" else "Hz",
                "related_cpus": get(resolved / "related_cpus") if prefix == "cpu" else None,
                "driver": get(resolved / "scaling_driver") if prefix == "cpu" else "panfrost",
            }
    for link in leaves(SYS / "class/block"):
        path = link.resolve()
        if (not path.is_relative_to(SYS / "devices") or (path / "partition").exists() or
                not re.fullmatch(r"(?:sd[a-z]+|nvme[0-9]+n[0-9]+|mmcblk[0-9]+)", link.name)):
            continue
        queue = path / "queue"
        schedulers = (get(queue / "scheduler") or "").split()
        active = next((name[1:-1] for name in schedulers if name.startswith("[") and name.endswith("]")), None)
        result["io:" + link.name] = {"path": queue, "fields": {"scheduler": "scheduler"},
                                    "current": {"scheduler": active},
                                    "schedulers": [v.strip("[]") for v in schedulers],
                                    "discard_max_bytes": number(get(queue / "discard_max_bytes")),
                                    "rotational": number(get(queue / "rotational"))}
    for link in leaves(SYS / "class/backlight"):
        path = link.resolve()
        measured = get(path / "brightness")
        maximum = number(get(path / "max_brightness"))
        if (re.fullmatch(r"[a-zA-Z0-9_.:-]{1,80}", link.name) and path.is_relative_to(SYS / "devices")
                and measured is not None and maximum and maximum > 0):
            result["backlight:" + link.name] = {"path": path, "fields": {"brightness": "brightness"},
                "current": {"brightness": measured}, "maximum": maximum}
    return result


def cpu_counters():
    output = {}
    for line in (get(PROC / "stat") or "").splitlines():
        fields = line.split()
        if len(fields) >= 9 and re.fullmatch(r"cpu[0-9]*", fields[0]) and all(x.isdecimal() for x in fields[1:9]):
            values = list(map(int, fields[1:9]))
            output[fields[0]] = (sum(values), sum(values[3:5]))
    return output


def io_counters():
    disk = {row[2]: (int(row[5]) * 512, int(row[9]) * 512)
            for line in (get(PROC / "diskstats") or "").splitlines()
            if len(row := line.split()) >= 10 and re.fullmatch(r"(?:sd[a-z]+|nvme[0-9]+n[0-9]+|mmcblk[0-9]+)", row[2])
            and row[5].isdigit() and row[9].isdigit()}
    network = {}
    for line in (get(PROC / "net/dev") or "").splitlines()[2:]:
        device, _, counters = line.partition(":")
        fields = counters.split()
        if len(fields) == 16 and fields[0].isdigit() and fields[8].isdigit():
            network[device.strip()] = (int(fields[0]), int(fields[8]))
    return disk, network


def rates(before, after, duration, labels):
    return {key: dict(zip(labels, (round(max(0, b - a) / duration, 1)
                                  for a, b in zip(before[key], row))))
            for key, row in after.items() if key in before}


def memory():
    values = {}
    for line in (get(PROC / "meminfo") or "").splitlines():
        key, _, content = line.partition(":")
        value = (content + " ").split()
        if value and value[0].isdecimal():
            values[key] = int(value[0]) * 1024
    return {"total": values.get("MemTotal"), "available": values.get("MemAvailable"),
            "used": values["MemTotal"] - values["MemAvailable"] if {"MemTotal", "MemAvailable"} <= values.keys() else None,
            "cache": values.get("Cached"), "swap_total": values.get("SwapTotal"), "swap_free": values.get("SwapFree")}


def zram():
    priorities = {}
    for line in (get(PROC / "swaps") or "").splitlines()[1:]:
        fields = line.split()
        if len(fields) == 5:
            priorities[Path(fields[0]).name] = number(fields[-1])
    devices = {}
    for path in leaves(SYS / "class/block"):
        if not re.fullmatch(r"zram[0-9]+", path.name):
            continue
        stats = [number(v) for v in (get(path / "mm_stat") or "").split()]
        algorithms = (get(path / "comp_algorithm") or "").split()
        devices[path.name] = {"size_bytes": number(get(path / "disksize")),
                              "algorithms": [a.strip("[]") for a in algorithms],
                              "algorithm": next((a.strip("[]") for a in algorithms if a.startswith("[")), None),
                              "original_bytes": stats[0] if len(stats) > 2 else None,
                              "compressed_bytes": stats[1] if len(stats) > 2 else None,
                              "memory_bytes": stats[2] if len(stats) > 2 else None,
                              "compression_ratio": round(stats[0] / stats[1], 2) if len(stats) > 2 and
                              stats[0] is not None and stats[1] else None,
                              "swap_priority": priorities.get(path.name)}
    return devices


def thermal():
    zones, cooling = [], []
    for path in leaves(SYS / "class/thermal"):
        if re.fullmatch(r"thermal_zone[0-9]+", path.name):
            measured = number(get(path / "temp"))
            if measured is not None and not -40_000 <= measured <= 160_000:
                measured = None
            trips = []
            for trip in sorted(path.glob("trip_point_*_temp")):
                trips.append({"type": get(trip.with_name(trip.name.removesuffix("_temp") + "_type")),
                              "temperature_millic": number(get(trip))})
            zones.append({"sensor": path.name, "type": get(path / "type"),
                          "temperature_millic": measured, "trips": trips})
        elif re.fullmatch(r"cooling_device[0-9]+", path.name):
            cooling.append({"device": path.name, "type": get(path / "type"),
                            "current": number(get(path / "cur_state")), "maximum": number(get(path / "max_state"))})
    return zones, cooling


def config():
    if not os.path.lexists(CONFIG):
        return {"profile": "balanced", "settings": {}, "original": {}, "warning_c": 80}
    snapshots.trusted(CONFIG.parent, directory=True)
    data = snapshots.json_read(CONFIG)
    if not isinstance(data, dict) or data.get("profile") not in PRESETS or not all(
            isinstance(data.get(field), dict) for field in ("settings", "original")):
        fail("PERFORMANCE_UNAVAILABLE")
    return data


def competing():
    services = ("power-profiles-daemon.service", "tuned.service", "auto-cpufreq.service", "tlp.service")
    status = tool("systemctl", "is-active", *services, optional=True, accepted=(0, 3, 4), timeout=2)
    return [service for service, state in zip(services, (status or "").splitlines()) if state == "active"]


def status():
    start = time.monotonic()
    before = cpu_counters()
    disk_before, net_before = io_counters()
    time.sleep(0.10)
    after = cpu_counters()
    disk_after, net_after = io_counters()
    elapsed = max(time.monotonic() - start, 0.01)
    cpu = {key: round(100 * min(1, max(0, 1 - (idle - before[key][1]) / (total - before[key][0]))), 1)
           for key, (total, idle) in after.items() if key in before and total > before[key][0]}
    zones, cooling = thermal()
    known = enumerate_controls()
    saved = config()
    sources = [{"device": path.name, "type": get(path / "type"), "online": number(get(path / "online")),
                "present": number(get(path / "present")), "capacity": number(get(path / "capacity"))}
               for path in leaves(SYS / "class/power_supply")]
    lights = [{"device": path.name, "brightness": number(get(path / "actual_brightness")),
               "maximum": number(get(path / "max_brightness"))} for path in leaves(SYS / "class/backlight")]
    fans, nvme_temperatures = [], []
    for path in leaves(SYS / "class/hwmon"):
        name = get(path / "name")
        if name == "nvme":
            for channel in sorted(path.glob("temp[0-9]*_input")):
                nvme_temperatures.append({"sensor": path.name, "type": get(channel.with_name(
                    channel.name.removesuffix("_input") + "_label")),
                    "temperature_millic": number(get(channel))})
        for channel in sorted(path.glob("fan[0-9]*_input")):
            fans.append({"device": get(path / "name"), "sensor": channel.name,
                         "rpm": number(get(channel))})
    throttle = {path.parent.parent.name: number(get(path))
                for path in (SYS / "devices/system/cpu").glob("cpu*/thermal_throttle/core_throttle_count")}
    space = os.statvfs("/")
    return {"cpu_usage_percent": cpu.pop("cpu", None), "cpu_cores_percent": cpu,
            "load_average": list(os.getloadavg()), "uptime_seconds": float((get(PROC / "uptime") or "0").split()[0]),
            "memory": memory(), "zram": zram(), "swappiness": number(get(PROC / "sys/vm/swappiness")),
            "pressure": {kind: get(PROC / "pressure" / kind) for kind in ("cpu", "io", "memory")},
            "controls": {key: {k: v for k, v in row.items() if k not in {"path", "fields"}}
                         for key, row in known.items()},
            "gpu_drivers": sorted({(p / "device/driver").resolve().name for p in leaves(SYS / "class/drm")
                                   if (p / "device/driver").exists()}),
            "thermal": zones, "cooling": cooling, "fans": fans, "throttle_counters": throttle or None, "profile": saved["profile"], "warning_c": saved.get("warning_c", 80),
            "storage_activity": rates(disk_before, disk_after, elapsed, ("read_bps", "write_bps")),
            "network_activity": rates(net_before, net_after, elapsed, ("rx_bps", "tx_bps")),
            "root_free_bytes": space.f_bavail * space.f_frsize, "nvme_temperatures": nvme_temperatures,
            "power_supplies": sources, "process_count": number((get(PROC / "loadavg") or "0 0 0 0/0").split()[3].partition("/")[2]),
            "sleep_modes": get(SYS / "power/state"),
            "memory_sleep_modes": get(SYS / "power/mem_sleep"), "backlights": lights,
            "capabilities": {"cooling_curve": unavailable("A controllable fan has not been qualified.",
                                                            "Управляемый вентилятор не квалифицирован."),
                             "gpu_load": unavailable("No confirmed utilization counter is used.",
                                                     "Подтверждённый счётчик загрузки GPU отсутствует.")}}


def update_values(row, requested):
    if not isinstance(requested, dict) or not requested or requested.keys() - row["fields"].keys():
        raise Error("INVALID_ARGUMENT")
    for key, value in requested.items():
        if key == "governor" and value not in row["governors"]:
            fail("PERFORMANCE_UNAVAILABLE")
        if key == "scheduler" and value not in row["schedulers"]:
            fail("PERFORMANCE_UNAVAILABLE")
        if key == "brightness" and (type(value) is not int or not 1 <= value <= row["maximum"]):
            raise Error("INVALID_ARGUMENT")
        if key in {"minimum", "maximum"}:
            low, high = row["limits"]
            if type(value) is not int or low is None or high is None or not low <= value <= high or (
                    row["frequencies"] and value not in row["frequencies"]):
                raise Error("INVALID_ARGUMENT")
    merged = row["current"] | requested
    if "minimum" in requested or "maximum" in requested:
        low, high = [number(str(merged[key])) for key in ("minimum", "maximum")]
        if low is None or high is None or low > high:
            raise Error("INVALID_ARGUMENT")
    return {key: str(value) for key, value in requested.items()
            if str(value) != row["current"].get(key)}


def zram_policy(value):
    if not isinstance(value, dict) or value.keys() - {"mode", "size_mib", "algorithm", "priority"}:
        raise Error("INVALID_ARGUMENT")
    mode = value.get("mode")
    if mode not in {"automatic", "minimal", "balanced", "custom"}:
        raise Error("INVALID_ARGUMENT")
    if mode == "automatic":
        return {"mode": mode}
    available = zram().get("zram0")
    if not available or not Path("/usr/lib/systemd/system-generators/zram-generator").is_file():
        fail("PERFORMANCE_UNAVAILABLE")
    algorithm = value.get("algorithm")
    if algorithm is not None and (not isinstance(algorithm, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+", algorithm)
                                  or algorithm not in available["algorithms"]):
        raise Error("INVALID_ARGUMENT")
    limit = (memory()["total"] or 0) // 1024**2
    size = {"minimal": limit // 8, "balanced": limit // 2, "custom": value.get("size_mib")}[mode]
    priority = value.get("priority", 100)
    if type(size) is not int or not 1 <= size <= limit or type(priority) is not int or not 0 <= priority <= 32767:
        raise Error("INVALID_ARGUMENT")
    return {"mode": mode, "size_mib": size, "algorithm": algorithm, "priority": priority}


def plan(preset, settings=None):
    if preset not in PRESETS:
        raise Error("INVALID_ARGUMENT")
    settings = settings if settings is not None else {}
    if not isinstance(settings, dict) or settings.keys() - {"devices", "zram", "swappiness", "warning_c"}:
        raise Error("INVALID_ARGUMENT")
    if preset != "custom" and settings:
        raise Error("INVALID_ARGUMENT")
    known = enumerate_controls()
    saved = config()
    requested = settings.get("devices", {})
    if not isinstance(requested, dict) or len(requested) > 32:
        raise Error("INVALID_ARGUMENT")
    skipped = []
    owners = competing()
    if preset == "default":
        for key, values in saved["original"].items():
            if key in known:
                requested[key] = {field: int(v) if field in {"minimum", "maximum", "brightness"} else v
                                  for field, v in values.items()}
            else:
                skipped.append(key)
    elif preset in PREFS:
        for key, row in known.items():
            if "governor" not in row["fields"]:
                continue
            choice = next((g for g in PREFS[preset] if g in row["governors"]), None)
            if choice and not owners:
                requested[key] = {"governor": choice}
            else:
                skipped.append(key)
    changes, before = {}, {}
    for key, values in requested.items():
        row = known.get(key)
        if row is None:
            fail("PERFORMANCE_UNAVAILABLE")
        if owners and key.startswith(("cpu:", "gpu:")):
            fail("PERFORMANCE_OWNER")
        prepared = update_values(row, values)
        if prepared:
            changes[key] = prepared
            before[key] = {name: row["current"][name] for name in prepared}
    next_zram = zram_policy(settings["zram"]) if "zram" in settings else {"mode": "automatic"} if preset == "default" else None
    if next_zram and next_zram["mode"] == "automatic" and not os.path.lexists(ZRAM):
        next_zram = None
    native = None
    native_profile = preset if preset in {"power-saver", "balanced", "performance"} else "balanced" if preset == "default" else None
    if owners == ["power-profiles-daemon.service"] and native_profile:
        native_now = tool("powerprofilesctl", "get", optional=True)
        profiles = tool("powerprofilesctl", "list", optional=True)
        if native_now and re.search(rf"^\s*\*?\s*{native_profile}:", profiles or "", re.M):
            native = {"current": native_now, "proposed": native_profile}
    swappiness = settings.get("swappiness")
    if swappiness is not None and (type(swappiness) is not int or not 10 <= swappiness <= 100):
        raise Error("INVALID_ARGUMENT")
    if preset == "default" and saved.get("original_swappiness") is not None:
        swappiness = saved["original_swappiness"]
    warning = settings.get("warning_c", saved.get("warning_c", 80))
    if type(warning) is not int or not 50 <= warning <= 95:
        raise Error("INVALID_ARGUMENT")
    result = {"profile": preset, "before": before, "proposed": changes, "zram": next_zram,
              "swappiness": swappiness, "current_swappiness": number(get(PROC / "sys/vm/swappiness")),
              "warning_c": warning, "delegated_profile": native, "skipped": skipped, "conflicting_services": owners,
              "requires_reboot": next_zram is not None}
    return result | {"plan_token": digest(result)}


def verify_write(path, value, scheduler=False):
    if path.is_symlink() or not path.is_file():
        fail("PERFORMANCE_UNAVAILABLE")
    fd = os.open(path, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
    with os.fdopen(fd, "w") as stream:
        stream.write(value + "\n")
    actual = get(path)
    if (f"[{value}]" not in (actual or "").split() if scheduler else actual != value):
        fail("PERFORMANCE_WRITE", "OPERATION_FAILED")


def set_device(row, changes):
    fields = row["fields"]
    path = row["path"]
    old_min = number(get(path / fields["minimum"])) if "minimum" in fields else None
    order = ["minimum", "maximum"] if old_min is not None and "maximum" in changes and int(changes["maximum"]) < old_min else ["maximum", "minimum"]
    for field in ("governor", "scheduler", "brightness", *order):
        if field in changes:
            verify_write(path / fields[field], changes[field], scheduler=field == "scheduler")


def write_zram(value):
    original = None
    if os.path.lexists(ZRAM):
        original = snapshots.trusted(ZRAM).read_text()
        if not original.startswith(MARK):
            fail("PERFORMANCE_ZRAM")
    if value["mode"] == "automatic":
        ZRAM.unlink(missing_ok=True)
        return original
    ZRAM.parent.mkdir(exist_ok=True, parents=True)
    snapshots.trusted(ZRAM.parent, directory=True)
    payload = MARK + "[zram0]\nzram-size = " + str(value["size_mib"]) + "\nswap-priority = " + str(value["priority"]) + "\n"
    if value["algorithm"]:
        payload += "compression-algorithm = " + value["algorithm"] + "\n"
    snapshots.atomic(ZRAM, payload, 0o644)
    return original


def apply(preset, token, settings=None):
    require_token(token)
    with snapshots.lock():
        reviewed = plan(preset, settings)
        if reviewed["plan_token"] != token:
            raise Error("STALE_PLAN")
        saved = config()
        known = enumerate_controls()
        if any(key not in known or any(known[key]["current"].get(field) != value
                                      for field, value in previous.items())
               for key, previous in reviewed["before"].items()):
            raise Error("STALE_PLAN")
        if competing() and any(key.startswith(("cpu:", "gpu:")) for key in reviewed["proposed"]):
            fail("PERFORMANCE_OWNER")
        undo = []
        native = reviewed["delegated_profile"]
        delegated = False
        zram_previous = False
        vm = PROC / "sys/vm/swappiness"
        try:
            if native and native["current"] != native["proposed"]:
                if tool("powerprofilesctl", "get", optional=True) != native["current"]:
                    raise Error("STALE_PLAN")
                delegated = True
                tool("powerprofilesctl", "set", native["proposed"])
                if tool("powerprofilesctl", "get") != native["proposed"]:
                    fail("PERFORMANCE_WRITE", "OPERATION_FAILED")
            if reviewed["zram"]:
                zram_previous = write_zram(reviewed["zram"])
            for key, values in reviewed["proposed"].items():
                row = known[key]
                if not fields_valid(row, values):
                    raise Error("STALE_PLAN")
                undo.append((row, reviewed["before"][key]))
                set_device(row, values)
            if reviewed["swappiness"] is not None:
                if reviewed["current_swappiness"] is None:
                    fail("PERFORMANCE_UNAVAILABLE")
                verify_write(vm, str(reviewed["swappiness"]))
            originals = {key: values.copy() for key, values in saved["original"].items()}
            persisted = {key: values.copy() for key, values in saved["settings"].items()}
            for key, values in reviewed["before"].items():
                originals[key] = values | originals.get(key, {})
                persisted[key] = persisted.get(key, {}) | reviewed["proposed"][key]
            CONFIG.parent.mkdir(exist_ok=True, parents=True)
            snapshots.trusted(CONFIG.parent, directory=True)
            write = {"profile": preset, "original": originals if preset != "default" else {},
                     "settings": persisted if preset != "default" else {}, "warning_c": reviewed["warning_c"]}
            for field in ("swappiness", "original_swappiness"):
                if field in saved:
                    write[field] = saved[field]
            if reviewed["swappiness"] is not None:
                write["swappiness"] = reviewed["swappiness"]
                write.setdefault("original_swappiness", reviewed["current_swappiness"])
            if preset == "default":
                write.pop("original_swappiness", None)
                write.pop("swappiness", None)
            snapshots.save(CONFIG, write, 0o644)
        except (Error, OSError):
            rollback_ok = True
            if delegated:
                try:
                    tool("powerprofilesctl", "set", native["current"])
                    rollback_ok = tool("powerprofilesctl", "get") == native["current"]
                except Error:
                    rollback_ok = False
            for row, values in reversed(undo):
                try:
                    set_device(row, values)
                except (Error, OSError, TypeError):
                    rollback_ok = False
            if reviewed["swappiness"] is not None and reviewed["current_swappiness"] is not None:
                try:
                    verify_write(vm, str(reviewed["current_swappiness"]))
                except (Error, OSError):
                    rollback_ok = False
            if zram_previous is not False:
                try:
                    if zram_previous is None:
                        ZRAM.unlink(missing_ok=True)
                    else:
                        snapshots.atomic(ZRAM, zram_previous, 0o644)
                except OSError:
                    rollback_ok = False
            if not rollback_ok:
                fail("PERFORMANCE_ROLLBACK", "OPERATION_FAILED")
            raise
        return reviewed | {"verified": True}


def fields_valid(row, values):
    converted = {key: int(value) if key in {"minimum", "maximum", "brightness"} else value for key, value in values.items()}
    update_values(row, converted)
    return True


def boot_apply():
    with snapshots.lock():
        saved, known = config(), enumerate_controls()
        owners = competing()
        failed = []
        for key, values in saved["settings"].items():
            if owners and key.startswith(("cpu:", "gpu:")):
                failed.append(key)
                continue
            previous = None
            try:
                row = known[key]
                fields_valid(row, values)
                previous = {field: row["current"][field] for field in values}
                set_device(row, values)
            except (OSError, ValueError, KeyError, Error):
                if previous:
                    try:
                        set_device(row, previous)
                    except (OSError, TypeError, Error):
                        failed.append(key + ":rollback")
                failed.append(key)
        if type(saved.get("swappiness")) is int and 10 <= saved["swappiness"] <= 100:
            try:
                verify_write(PROC / "sys/vm/swappiness", str(saved["swappiness"]))
            except (OSError, Error):
                failed.append("swappiness")
        return {"profile": saved["profile"], "skipped": failed}


def request(action, preset="balanced", settings=None, token=None, polkit=False):
    if action == "plan":
        return plan(preset, settings)
    if action == "apply":
        require_token(token)
        if polkit:
            from .packages import authorize
            return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/apply-performance", preset,
                              token, json.dumps(settings or {}, separators=(",", ":"))])
        return apply(preset, token, settings)
    raise Error("INVALID_ARGUMENT")


def process_counters():
    readings = {}
    for directory in PROC.glob("[0-9]*"):
        value = get(directory / "stat") or ""
        prefix, sep, values = value.rpartition(")")
        fields = values.split()
        name = prefix.partition("(")[2]
        if sep and len(fields) > 21 and all(fields[i].isdigit() for i in (11, 12, 19, 21)):
            readings[(directory.name, fields[19])] = {
                "process": name, "ticks": int(fields[11]) + int(fields[12]),
                "memory_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE")}
    return readings


def diagnostics():
    before = process_counters()
    begin = time.monotonic()
    time.sleep(0.10)
    latest = process_counters()
    period = max(time.monotonic() - begin, 0.01) * os.sysconf("SC_CLK_TCK")
    cpu = [{"process": row["process"], "cpu_usage_percent": round(
            100 * max(0, row["ticks"] - before[key]["ticks"]) / period, 1)}
           for key, row in latest.items() if key in before]
    memory_rows = [{k: row[k] for k in ("process", "memory_bytes")} for row in latest.values()]
    mounts = tool("findmnt", "-n", "-o", "FSTYPE,OPTIONS", "--mountpoint", "/", optional=True)
    return {"top_memory_processes": sorted(memory_rows, key=lambda row: row["memory_bytes"], reverse=True)[:8],
            "top_cpu_processes": sorted(cpu, key=lambda row: row["cpu_usage_percent"], reverse=True)[:8],
            "root_mount_options": mounts,
            "btrfs_state": tool("btrfs", "filesystem", "usage", "-b", "/", optional=True)}


def benchmark(seconds=3):
    if type(seconds) is not int or not 1 <= seconds <= 10 or os.geteuid() == 0:
        raise Error("INVALID_ARGUMENT")
    payload = b"OpiArch benchmark" * 8192
    started = time.monotonic()
    count = 0
    next_sample = started
    threshold = config().get("warning_c", 80) * 1000
    while (current := time.monotonic()) - started < seconds:
        if current >= next_sample:
            zones, _ = thermal()
            if any(zone["temperature_millic"] is not None and zone["temperature_millic"] >= threshold
                   for zone in zones):
                fail("PERFORMANCE_HOT")
            next_sample = current + 0.25
        hashlib.sha256(payload).digest()
        count += len(payload)
    return {"algorithm": "SHA-256", "duration_seconds": seconds, "bytes_processed": count}


SESSION_SETTINGS = {
    "idle-delay": ("org.gnome.desktop.session", "idle-delay", 60, 3600),
    "lock-delay": ("org.gnome.desktop.screensaver", "lock-delay", 0, 900),
    "power-button": ("org.gnome.settings-daemon.plugins.power", "power-button-action", 0, 0),
}


def session_settings(setting=None, value=None, token=None):
    if os.geteuid() == 0:
        raise Error("NOT_AUTHORIZED")
    session = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower().split(":")
    if not {"gnome", "phosh"} & set(session) or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        fail("PERFORMANCE_UNAVAILABLE")
    available = {}
    for key, (schema, name, low, high) in SESSION_SETTINGS.items():
        current = tool("gsettings", "get", schema, name, optional=True)
        writable = tool("gsettings", "writable", schema, name, optional=True)
        if current is not None and writable == "true":
            available[key] = {"current": current, "range": [low, high] if high else None}
    if setting is None and value is None and token is None:
        return {"session_settings": available}
    if setting not in available or value is None:
        fail("PERFORMANCE_UNAVAILABLE")
    schema, name, low, high = SESSION_SETTINGS[setting]
    if high:
        value = number(value)
        if value is None or not low <= value <= high:
            raise Error("INVALID_ARGUMENT")
        target = f"uint32 {value}"
    else:
        if value not in {"nothing", "interactive"}:
            raise Error("INVALID_ARGUMENT")
        choices = tool("gsettings", "range", schema, name, optional=True)
        target = f"'{value}'"
        if target not in (choices or "").split():
            fail("PERFORMANCE_UNAVAILABLE")
    result = {"setting": setting, "current": available[setting]["current"], "proposed": target}
    plan_token = digest(result)
    if token is not None:
        require_token(token)
        if token != plan_token:
            raise Error("STALE_PLAN")
        tool("gsettings", "set", schema, name, target)
        if tool("gsettings", "get", schema, name) != target:
            fail("PERFORMANCE_WRITE", "OPERATION_FAILED")
        result["verified"] = True
    return result | {"plan_token": plan_token}
