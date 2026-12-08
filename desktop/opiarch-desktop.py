#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Shared desktop profile planner and explicit privileged backend."""
import argparse
import contextlib
import fcntl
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
MANAGERS = ("gdm.service", "sddm.service", "lightdm.service")
GUI_PACKAGES = ("python-gobject", "gtk4", "libadwaita", "polkit")


def run(*args, check=True, **kwargs):
    return subprocess.run(args, check=check, **kwargs)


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
    return profile_plan(read(PROFILES), read(MANIFEST), profile, groups)


def installed(packages):
    return not packages or run("pacman", "-Q", *packages, check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def verify_session(result):
    manager = result["manager"]
    if manager is None:
        return
    if not (Path("/usr/lib/systemd/system") / manager).is_file():
        raise ValueError("display manager unit missing")
    if not any(Path(path).is_file() for path in result["sessions"]):
        raise ValueError("package session descriptor missing")


def set_login(result):
    # No live stop/start: preserve running desktop and SSH. Only change next boot.
    verify_session(result)
    for manager in MANAGERS:
        if (Path("/usr/lib/systemd/system") / manager).is_file():
            run("systemctl", "disable", manager)
    alias = Path("/etc/systemd/system/display-manager.service")
    if alias.exists() or alias.is_symlink():
        raise ValueError("unknown existing display-manager alias; inspect manually")
    if result["manager"]:
        run("systemctl", "enable", result["manager"])
        run("systemctl", "set-default", "graphical.target")
    else:
        run("systemctl", "set-default", "multi-user.target")


def apply(profile, groups=(), *, allow_install=False):
    if os.geteuid() != 0:
        raise ValueError("root authorization required")
    if not ADMIN.is_file() or not COMPLETE.is_file():
        raise ValueError("complete administrator and first-boot settings first")
    result = plan(profile, groups)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
            run("pacman", "-Syu", "--needed", *result["packages"])
            if not installed(result["packages"]):
                raise ValueError("incomplete package installation")
        verify_session(result)
        # Keep a known console fallback if activation fails. Never remove packages.
        try:
            set_login(result)
        except (OSError, ValueError, subprocess.CalledProcessError):
            run("systemctl", "set-default", "multi-user.target", check=False)
            raise
        atomic(SELECTED, result)
        atomic(PUBLIC, {"profile": profile, "groups": result["groups"],
                        "activation": "next boot"}, 0o644)
    return result


def firstboot():
    if SELECTED.exists():
        return
    profile = DEFAULT.read_text().strip() if DEFAULT.is_file() else "cli"
    apply(profile, allow_install=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("firstboot")
    for command in ("plan", "apply"):
        p = sub.add_parser(command)
        p.add_argument("--profile", choices=["cli", "phosh", "plasma", "gnome", "xfce"], required=True)
        p.add_argument("--group", action="append", default=[])
        if command == "apply":
            p.add_argument("--confirm", action="store_true", required=True)
            p.add_argument("--install", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = read(PUBLIC) if PUBLIC.is_file() else {
                "profile": "cli", "activation": "first-boot settings pending"}
        elif args.command == "firstboot":
            firstboot()
            return
        elif args.command == "plan":
            result = plan(args.profile, args.group)
        else:
            result = apply(args.profile, args.group, allow_install=args.install)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
