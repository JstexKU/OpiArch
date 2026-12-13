# SPDX-License-Identifier: GPL-3.0-only
"""Gate RK808 RTC writes on a synchronized, non-regressing UTC clock."""
from datetime import datetime, timezone
import os
from pathlib import Path
import time

from .core import Error, localized, text, tool

CLOCK = Path("/var/lib/systemd/timesync/clock")
RTC = Path("/sys/class/rtc/rtc0")
DEVICE = Path("/dev/rtc0")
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


def reading():
    value = text(RTC / "since_epoch")
    return int(value) if value and value.isascii() and value.isdecimal() else None


def saved_epoch():
    try:
        return CLOCK.stat().st_mtime
    except OSError:
        return None


def clock_source():
    result = tool("timedatectl", "show", "-p", "NTPSynchronized", "-p", "LocalRTC", optional=True)
    return dict(line.split("=", 1) for line in (result or "").splitlines() if "=" in line)


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")


def status():
    value = reading()
    epoch = saved_epoch()
    return {"rtc_utc": iso(value) if 0 < (value or 0) < 253402300800 else None,
            "rtc_drift_seconds": int(time.time()) - value if value is not None else None,
            "last_network_clock": iso(epoch) if epoch is not None else None}


def sync(*, automatic=False):
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    from . import snapshots
    with snapshots.lock():
        try:
            if text(RTC / "name") != "rk808-rtc" or not DEVICE.is_char_device():
                fail("RTC_UNAVAILABLE")
            value = reading()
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
            changed = abs(current - value) > TOLERANCE
            if changed:
                tool("hwclock", "--systohc", "--utc", "--rtc", str(DEVICE))
                observed = reading()
                if observed is None or abs(time.time() - observed) > TOLERANCE:
                    fail("RTC_VERIFY", "OPERATION_FAILED")
            return status() | {"verified": True, "changed": changed}
        except Error as error:
            if automatic and error.reason in {"RTC_UNAVAILABLE", "RTC_UNSYNCED", "RTC_TIME"}:
                return {"verified": False, "reason": error.reason}
            raise


def request(polkit=False):
    if polkit:
        from .packages import authorize
        return authorize(["/usr/bin/pkexec", "/usr/lib/opiarch/sync-rtc"])
    return sync()
