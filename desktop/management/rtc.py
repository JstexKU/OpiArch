# SPDX-License-Identifier: GPL-3.0-only
"""Gate RK808 RTC writes on a synchronized, non-regressing UTC clock."""
from contextlib import ExitStack
from datetime import datetime, timezone
import os
import re
import stat
import subprocess
from pathlib import Path
import time

from .core import Error, localized, text, tool

CLOCK = Path("/var/lib/systemd/timesync/clock")
SYNC_MARKER = Path("/run/systemd/timesync/synchronized")
TRUSTED_CLOCK = Path("/var/lib/opiarch/last-ntp-clock.json")
MAX_SYNC_AGE = 120
RTC_CLASS = Path("/sys/class/rtc")
DEVICE_DIR = Path("/dev")
DRIVER = Path("/sys/bus/platform/drivers/rk808-rtc")
RK808_NAME = re.compile(r"rk808-rtc(?: rk808-rtc(?:\.[0-9]+\.auto)?)?")
EARLIEST = 1735689600  # 2025-01-01 UTC, older than every OpiArch build.
TOLERANCE = 10
DETAILS = {
    "RTC_UNAVAILABLE": ("The RK808 hardware clock is not available.", "Аппаратные часы RK808 недоступны."),
    "RTC_UNSYNCED": ("Wait for network time synchronization and use the hardware clock in UTC.",
                     "Дождитесь синхронизации времени по сети и используйте RTC в UTC."),
    "RTC_TIME": ("The current time is too old or changed while checking.",
                 "Текущее время слишком старое или изменилось во время проверки."),
    "RTC_VERIFY": ("The hardware clock did not match system time after writing.",
                   "После записи время аппаратных часов расходится с системным."),
}


def fail(reason, code="PRECONDITION_FAILED"):
    raise Error(code, reason, localized(*DETAILS[reason]))


def find_rtc():
    candidates = []
    for path in RTC_CLASS.glob("rtc*"):
        if not re.fullmatch(r"rtc[0-9]+", path.name) or not RK808_NAME.fullmatch(text(path / "name") or ""):
            continue
        device = DEVICE_DIR / path.name
        try:
            if (path / "device/driver").resolve(strict=True) != DRIVER:
                continue
            node = device.lstat()
            if stat.S_ISCHR(node.st_mode) and text(path / "dev") == f"{os.major(node.st_rdev)}:{os.minor(node.st_rdev)}":
                candidates.append((path, device))
        except OSError:
            continue
    return candidates[0] if len(candidates) == 1 else None


def reading(path):
    value = text(path / "since_epoch")
    return int(value) if value and value.isascii() and value.isdecimal() else None


def saved_epoch():
    from . import snapshots
    try:
        snapshots.trusted(TRUSTED_CLOCK, mode_mask=0o077)
        data = snapshots.json_read(TRUSTED_CLOCK)
        epoch = data.get("epoch") if isinstance(data, dict) else None
        return epoch if type(epoch) is int and EARLIEST <= epoch < 4102444800 else None
    except (OSError, Error):
        return None


def fresh_ntp_epoch(now):
    try:
        marker = SYNC_MARKER.lstat()
    except OSError:
        return None
    epoch = int(marker.st_mtime)
    if stat.S_ISREG(marker.st_mode) and EARLIEST <= epoch < 4102444800 and -2 <= now - epoch <= MAX_SYNC_AGE:
        return epoch
    return None


def restore_floor():
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    epoch = saved_epoch()
    if epoch is not None and time.time() < epoch:
        time.clock_settime(time.CLOCK_REALTIME, epoch)
        return True
    return False


def clock_source():
    result = tool("timedatectl", "show", "-p", "NTPSynchronized", "-p", "LocalRTC", optional=True)
    return dict(line.split("=", 1) for line in (result or "").splitlines() if "=" in line)


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")


def status(hardware=None):
    hardware = hardware or find_rtc()
    value = reading(hardware[0]) if hardware else None
    epoch = saved_epoch()
    return {"rtc_utc": iso(value) if 0 < (value or 0) < 253402300800 else None,
            "rtc_drift_seconds": int(time.time()) - value if value is not None else None,
            "last_network_clock": iso(epoch) if epoch is not None else None}


def sync(*, automatic=False):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    from . import snapshots
    with ExitStack() as locks:
        try:
            locks.enter_context(snapshots.lock())
        except Error as error:
            if automatic and error.code == "BUSY":
                return {"verified": False, "reason": error.code}
            raise
        try:
            hardware = find_rtc()
            if hardware is None:
                fail("RTC_UNAVAILABLE")
            path, device = hardware
            value = reading(path)
            if value is None:
                fail("RTC_UNAVAILABLE")
            monotonic = time.monotonic()
            timestamp = time.time()
            state = clock_source()
            if state.get("NTPSynchronized") != "yes" or state.get("LocalRTC") != "no":
                fail("RTC_UNSYNCED")
            current = time.time()
            if abs(current - timestamp - (time.monotonic() - monotonic)) > 2:
                fail("RTC_TIME")
            if current < max(EARLIEST, (saved_epoch() or 0) - 2):
                fail("RTC_TIME")
            epoch = fresh_ntp_epoch(current)
            if epoch is None:
                fail("RTC_UNSYNCED")
            previous = saved_epoch()
            if previous is not None and epoch < previous:
                fail("RTC_TIME")
            if epoch != previous:
                snapshots.save(TRUSTED_CLOCK, {"epoch": epoch})
            changed = abs(current - value) > TOLERANCE
            if changed:
                if find_rtc() != hardware:
                    fail("RTC_UNAVAILABLE")
                tool("hwclock", "--systohc", "--utc", "--noadjfile", "--rtc", str(device))
                observed = reading(path) if find_rtc() == hardware else None
                if observed is None or abs(time.time() - observed) > TOLERANCE:
                    fail("RTC_VERIFY", "OPERATION_FAILED")
            return status(hardware) | {"verified": True, "changed": changed}
        except Error as error:
            if automatic and error.reason in {"RTC_UNAVAILABLE", "RTC_UNSYNCED", "RTC_TIME"}:
                return {"verified": False, "reason": error.reason}
            raise


def enable_timer():
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    units = ("opiarch-rtc-sync.timer", "opiarch-rtc-sync.path", "opiarch-clock-floor.service")
    tool("systemctl", "--root=/", "enable", *units)
    # Package installation in a chroot enables the unit without contacting the host.
    if Path("/run/systemd/system").is_dir() and subprocess.run(
            ["/usr/bin/systemd-detect-virt", "--chroot"], timeout=5).returncode == 1:
        tool("systemctl", "daemon-reload")
        tool("systemctl", "start", *units[:2])


def request(polkit=False):
    if polkit:
        from .packages import authorize
        return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/sync-rtc"])
    return sync()
