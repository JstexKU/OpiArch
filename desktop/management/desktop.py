# SPDX-License-Identifier: GPL-3.0-only
"""Desktop planning and delegation to the existing authorization paths."""
import json
import os
from pathlib import Path
import re
import subprocess

from .core import Error, json_tool, localized, require_token, text

PROFILES = ("cli", "phosh", "plasma", "gnome", "xfce")
HELPERS = Path("/usr/lib/opiarch")
DESKTOP = "/usr/bin/opiarch-desktop"
STATE = Path("/var/lib/opiarch")


def status():
    return json_tool("opiarch-desktop", "status")


def presets():
    return json_tool("opiarch-desktop", "presets")


def arguments(profile, groups):
    if profile not in PROFILES or len(groups) > 32 or len(set(groups)) != len(groups):
        raise Error("INVALID_ARGUMENT")
    if any(not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", group) for group in groups):
        raise Error("INVALID_ARGUMENT")
    raw = text("/usr/share/opiarch/packages.json")
    if raw is None:
        raise Error("NOT_INSTALLED")
    allowed = json.loads(raw)["groups"]
    if not set(groups) <= allowed.keys():
        raise Error("INVALID_ARGUMENT")
    return ["--profile", profile, *[part for group in groups for part in ("--group", group)]]


def plan(profile, groups):
    args = arguments(profile, groups)
    result = json_tool("opiarch-desktop", "plan", *args)
    result["current"] = result.pop("current_profile")
    result["proposed"] = {"profile": profile, "groups": groups}
    result["affected"] = ["desktop-profile", "display-manager", "pacman"] if result["missing_packages"] else [
        "desktop-profile", "display-manager"]
    result["authorization"] = "admin"
    result["requires_reboot"] = True
    result["rollback"] = {"available": False, "description": localized(
        "An installed profile can be selected again. Packages are retained.",
        "Установленный профиль можно выбрать снова. Пакеты сохраняются.")}
    result["warnings"] = [localized(
        "Missing packages require a full signed system upgrade.",
        "Для установки недостающих пакетов требуется полное обновление с проверкой подписей.")
    ] if result["missing_packages"] else []
    return result


def apply(profile, groups, token, install=False, polkit=False, interactive=False):
    args = arguments(profile, groups)
    require_token(token)
    if (polkit and interactive) or (interactive and not os.isatty(0)):
        raise Error("INVALID_ARGUMENT")
    planned = plan(profile, groups)
    if planned["plan_token"] != token:
        raise Error("STALE_PLAN")
    if bool(planned["missing_packages"]) != install:
        raise Error("PRECONDITION_FAILED")
    if not (STATE / "setup-complete").is_file() or not (STATE / "admin-ready").is_file():
        raise Error("PRECONDITION_FAILED")
    args = [*args, "--plan-token", token]
    if polkit:
        helper = HELPERS / ("install-desktop" if install else "apply-desktop")
        argv = ["/usr/bin/pkexec", str(helper), *args]
    elif os.geteuid() == 0:
        argv = [DESKTOP, "apply", "--confirm", *args]
        if install:
            argv += ["--install"]
            if not interactive:
                argv += ["--noninteractive"]
    else:
        raise Error("NOT_AUTHORIZED")
    try:
        proc = subprocess.run(argv, stdin=None if interactive else subprocess.DEVNULL,
                              stdout=2 if interactive else subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, errors="replace")
    except FileNotFoundError:
        raise Error("NOT_INSTALLED") from None
    except KeyboardInterrupt:
        raise Error("CANCELLED") from None
    if proc.returncode:
        # Legacy tool output is used only to map known errors to stable codes.
        code = {126: "CANCELLED", 127: "NOT_AUTHORIZED"}.get(proc.returncode, "OPERATION_FAILED")
        details = (proc.stderr or "") + (proc.stdout or "")
        if "OPIARCH_STALE_PLAN" in details:
            code = "STALE_PLAN"
        elif "temporarily unavailable" in details or "unable to lock database" in details:
            code = "BUSY"
        raise Error(code)
    observed = status()
    if observed.get("profile") != profile or observed.get("groups", []) != groups:
        raise Error("OPERATION_FAILED")
    return {"profile": profile, "groups": groups, "activation": observed.get("activation"),
            "requires_reboot": True, "verified": True}
