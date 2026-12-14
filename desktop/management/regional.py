# SPDX-License-Identifier: GPL-3.0-only
"""Plan and apply the existing first-boot regional validation and settings."""
import os
from pathlib import Path
import runpy
import stat
import subprocess

from .core import Error, digest, localized, require_token
from .system import regional

STATE = Path("/var/lib/opiarch")
VENDOR = Path("/usr/lib/opiarch/firstboot-core.py")


def vendor():
    try:
        meta = VENDOR.lstat()
    except OSError:
        raise Error("NOT_INSTALLED") from None
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
        raise Error("PRECONDITION_FAILED")
    return runpy.run_path(str(VENDOR), init_globals={"_COMMAND_STDOUT": subprocess.DEVNULL})


def state():
    data = regional()
    return {"hostname": data["hostname"], "locale": data["locale"].get("LANG"),
            "timezone": data["timezone"], "keymap": data["console"].get("KEYMAP")}


def plan(host, locale, timezone, keymap, backend=None):
    if not all(isinstance(value, str) and 0 < len(value) <= 128 for value in (host, locale, timezone, keymap)):
        raise Error("INVALID_ARGUMENT")
    core = backend or vendor()
    validate = core.get("validate_settings")
    if validate is None:
        raise Error("NOT_INSTALLED")
    try:
        host, locale, timezone, keymap, *_ = validate(host, locale, timezone, keymap)
    except ValueError:
        raise Error("INVALID_ARGUMENT") from None
    record = {"current": state(), "proposed": dict(zip(("hostname", "locale", "timezone", "keymap"),
                                                       (host, locale, timezone, keymap)))}
    return record | {
        "plan_token": digest(record), "authorization": "root",
        "affected": ["hostname", "locale", "timezone", "console-keymap"], "requires_reboot": False,
        "rollback": {"available": False},
        "warnings": [localized("The new locale applies at the next login.",
                               "Новая локаль применяется при следующем входе.")],
    }


def apply(host, locale, timezone, keymap, token):
    require_token(token)
    if os.geteuid() != 0:
        raise Error("NOT_AUTHORIZED")
    if not (STATE / "setup-complete").is_file() or not (STATE / "admin-ready").is_file():
        raise Error("PRECONDITION_FAILED")
    core = vendor()
    try:
        with core["locked"]():
            reviewed = plan(host, locale, timezone, keymap, core)
            if reviewed["plan_token"] != token:
                raise Error("STALE_PLAN")
            proposed = reviewed["proposed"]
            core["settings"](proposed["hostname"], proposed["locale"], proposed["timezone"], proposed["keymap"])
            observed = state()
            if observed != proposed:
                raise Error("OPERATION_FAILED")
    except BlockingIOError:
        raise Error("BUSY") from None
    return {"state": observed, "verified": True, "requires_reboot": False}
