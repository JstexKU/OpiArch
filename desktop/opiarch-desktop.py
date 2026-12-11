#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Shared desktop profile planner and explicit privileged backend."""
import argparse
import configparser
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

PROFILES = Path("/usr/share/opiarch/desktop-profiles.json")
MANIFEST = Path("/usr/share/opiarch/packages.json")
STATE = Path("/var/lib/opiarch")
ADMIN = STATE / "admin-ready"
COMPLETE = STATE / "setup-complete"
SELECTED = STATE / "desktop.json"
PUBLIC = Path("/var/lib/opiarch-desktop/status.json")
DEFAULT = Path("/usr/share/opiarch/default-desktop")
UNIT_DIR = Path("/usr/lib/systemd/system")
ALIAS = Path("/etc/systemd/system/display-manager.service")
ACCOUNTS = Path("/var/lib/AccountsService/users")
MANAGERS = ("gdm.service", "sddm.service", "lightdm.service")
GUI_PACKAGES = ("python-gobject", "gtk4", "libadwaita", "polkit")
PRESETS = {"server": ("cli", ["console"]), "tablet": ("phosh", ["sound", "touch"]),
           "desktop": ("xfce", ["sound", "console", "browser"])}


def run(*args, check=True, **kwargs):
    program, *arguments = args
    if not Path(program).is_absolute():
        program = "/usr/bin/" + program
    return subprocess.run([program, *arguments], check=check, **kwargs)


def read(path):
    return json.loads(path.read_text())


def atomic(path, value, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".opiarch-")
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), mode)
            json.dump(value, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def profile_plan(profiles, manifest, profile, groups):
    if profile not in profiles or not set(groups) <= manifest["groups"].keys():
        raise ValueError("unknown profile or package group")
    p = profiles[profile]
    if p["manager"] not in (None, *MANAGERS):
        raise ValueError("unapproved display manager")
    requested = list(dict.fromkeys(p["packages"] +
                     (list(GUI_PACKAGES) if profile != "cli" else []) +
                     [pkg for g in groups for pkg in manifest["groups"][g]]))
    if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+_.-]*", pkg) for pkg in requested):
        raise ValueError("invalid package name")
    if set(requested) & set(manifest["local"]):
        raise ValueError("local packages cannot be upgraded by profile installer")
    return {"profile": profile, "groups": list(dict.fromkeys(groups)),
            "packages": requested, "manager": p["manager"], "sessions": p["sessions"],
            "experimental": profile != "cli", "activation": "next boot"}


def plan(profile, groups=()):
    result = profile_plan(read(PROFILES), read(MANIFEST), profile, groups)
    if result.get("manager") and Path("/usr/lib/opiarch/enable-splash").is_file():
        result["packages"].append("plymouth")
    return result


def installed(packages):
    return not packages or run("pacman", "-Q", *packages, check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def verify_session(result):
    manager = result["manager"]
    if manager is None:
        return
    if not (UNIT_DIR / manager).is_file():
        raise ValueError("display manager unit missing")
    if not any(Path(path).is_file() for path in result["sessions"]):
        raise ValueError("package session descriptor missing")


def seed_gdm_session(result):
    # Seed only on a profile transition; retain later manual GDM selections.
    if result["manager"] != "gdm.service":
        return
    if SELECTED.is_file() and read(SELECTED)["profile"] == result["profile"]:
        return
    name = ADMIN.read_text().strip()
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", name):
        raise ValueError("invalid administrator marker")
    session = next(Path(path).stem for path in result["sessions"] if Path(path).is_file())
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", session):
        raise ValueError("invalid session name")
    ACCOUNTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = ACCOUNTS / name
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    if path.exists():
        config.read(path)
    if not config.has_section("User"):
        config.add_section("User")
    config["User"]["Session"] = session
    config["User"]["XSession"] = session
    config["User"]["SessionType"] = "wayland"
    fd, temp = tempfile.mkstemp(dir=ACCOUNTS, prefix=".opiarch-")
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            config.write(stream, space_around_delimiters=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def set_login(result):
    # Reject foreign managers before changing any existing boot configuration.
    verify_session(result)
    if ALIAS.exists() or ALIAS.is_symlink():
        if not ALIAS.is_symlink() or ALIAS.resolve() not in {
                (UNIT_DIR / manager).resolve() for manager in MANAGERS}:
            raise ValueError("unknown existing display-manager alias; inspect manually")
    # Console is the default even if power is lost midway through switching.
    run("systemctl", "--root=/", "set-default", "multi-user.target")
    for manager in MANAGERS:
        if (UNIT_DIR / manager).is_file():
            run("systemctl", "--root=/", "disable", manager)
    if ALIAS.exists() or ALIAS.is_symlink():
        raise ValueError("display-manager alias remains after disable")
    if result["manager"]:
        seed_gdm_session(result)
        run("systemctl", "--root=/", "enable", result["manager"])
        if not ALIAS.is_symlink() or ALIAS.resolve() != (UNIT_DIR / result["manager"]).resolve():
            raise ValueError("unexpected display-manager alias after enable")
        run("systemctl", "--root=/", "set-default", "graphical.target")


def missing_packages(result):
    return [pkg for pkg in result["packages"] if not installed([pkg])]


def apply_locked(result, *, allow_install=False, noninteractive=False):
    """Caller owns the shared first-boot lock; not exposed as a CLI operation."""
    if os.geteuid() != 0 or not ADMIN.is_file():
        raise ValueError("administrator and root authorization required")
    if not installed(result["packages"]):
        if not allow_install:
            raise ValueError("packages missing; explicit network installation required")
        if shutil.disk_usage("/").free < 2 * 1024 ** 3:
            raise ValueError("less than 2 GiB free; defer desktop install")
        if run("findmnt", "--fstab", "--mountpoint", "/boot", check=False).returncode == 0:
            run("mountpoint", "-q", "/boot")
        if not Path("/etc/pacman.d/gnupg/pubring.gpg").exists():
            run("pacman-key", "--init")
            run("pacman-key", "--populate", "archlinuxarm")
        run("pacman", "-Syu", "--needed", *(["--noconfirm"] if noninteractive else []), *result["packages"])
        if not installed(result["packages"]):
            raise ValueError("incomplete package installation")
    manifest = read(MANIFEST)
    if not installed(manifest["required"] + manifest["local"]):
        raise ValueError("mandatory system packages missing")
    verify_session(result)
    try:
        set_login(result)
        if result.get("manager") and Path("/usr/lib/opiarch/enable-splash").is_file():
            if result["manager"] == "gdm.service" and Path("/usr/bin/dconf").is_file():
                run("/usr/bin/dconf", "update")
            # An optional splash failure must leave the accepted text menu usable.
            run("/usr/lib/opiarch/enable-splash", check=False)
        atomic(SELECTED, result)
        atomic(PUBLIC, {"profile": result["profile"], "groups": result["groups"],
                        "activation": "next boot"}, 0o644)
    except (OSError, ValueError, subprocess.CalledProcessError):
        run("systemctl", "--root=/", "set-default", "multi-user.target", check=False)
        raise
    return result


def public_profile():
    return read(PUBLIC) if PUBLIC.is_file() else {"profile": "cli", "activation": "first-boot settings pending"}


def reviewed_plan(result):
    fields = {"current_profile": public_profile(), "missing_packages": missing_packages(result)}
    encoded = json.dumps(result | fields, sort_keys=True, separators=(",", ":")).encode()
    return result | fields | {"plan_token": hashlib.sha256(encoded).hexdigest()}


def apply(profile, groups=(), *, allow_install=False, noninteractive=False, plan_token=None):
    if os.geteuid() != 0:
        raise ValueError("root authorization required")
    if not ADMIN.is_file() or not COMPLETE.is_file():
        raise ValueError("complete administrator and first-boot settings first")
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = plan(profile, groups)
        if plan_token is not None:
            current_plan = reviewed_plan(result)
            if current_plan["plan_token"] != plan_token or bool(current_plan["missing_packages"]) != allow_install:
                raise ValueError("OPIARCH_STALE_PLAN")
            if Path("/var/lib/pacman/db.lck").exists():
                raise BlockingIOError("resource temporarily unavailable")
        return apply_locked(result, allow_install=allow_install, noninteractive=noninteractive)


def firstboot():
    # Compatibility recovery for older layered images only.
    if SELECTED.exists():
        return
    profile = DEFAULT.read_text().strip() if DEFAULT.is_file() else "cli"
    apply(profile, allow_install=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("presets")
    sub.add_parser("inventory")
    sub.add_parser("firstboot")
    for command in ("plan", "apply"):
        p = sub.add_parser(command)
        p.add_argument("--profile", choices=["cli", "phosh", "plasma", "gnome", "xfce"], required=True)
        p.add_argument("--group", action="append", default=[])
        if command == "apply":
            p.add_argument("--confirm", action="store_true", required=True)
            p.add_argument("--install", action="store_true")
            p.add_argument("--plan-token")
            p.add_argument("--noninteractive", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "presets":
            result = {name: {"profile": profile, "groups": groups} for name, (profile, groups) in PRESETS.items()}
        elif args.command == "inventory":
            run("/usr/bin/opiarch-inventory")
            return
        elif args.command == "status":
            result = public_profile()
        elif args.command == "firstboot":
            firstboot()
            return
        elif args.command == "plan":
            result = reviewed_plan(plan(args.profile, args.group))
        else:
            if args.noninteractive and not args.install:
                raise ValueError("noninteractive requires explicit network installation")
            result = apply(args.profile, args.group, allow_install=args.install,
                           noninteractive=args.noninteractive, plan_token=args.plan_token)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
