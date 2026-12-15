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
import sys
import tempfile

if Path("/usr/lib/opiarch/management").is_dir():
    sys.path.insert(0, "/usr/lib/opiarch")

try:
    from management import packages as transactions, snapshots
    from management.core import Error
except ImportError:
    # Alpha overlay tests and legacy firstboot run without the management package.
    transactions = None
    class Error(Exception):
        pass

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
LOCAL_SESSIONS = Path("/usr/local/share")
VENDOR_SESSIONS = Path("/usr/share")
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


def mandatory_packages(manifest):
    local = manifest["local"]
    return [name for name in manifest["required"]
            if name != "linux-aarch64" or "linux-opiarch" not in local] + local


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


def refresh_login_sessions(profile=None):
    """Hide only incidental sessions and leave all Pacman-owned files intact."""
    branded = (VENDOR_SESSIONS / "wayland-sessions/opiarch-phosh.desktop").is_file()
    profile = profile or (read(SELECTED)["profile"] if SELECTED.is_file() else (
        DEFAULT.read_text().strip() if DEFAULT.is_file() else None))
    selected = STATE / "gnome-session-selected.json"
    if profile == "gnome" and not selected.exists():
        atomic(selected, True)
    pacman = run("pacman", "-Qe", "gnome-shell", check=False,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    hide = {"phosh": branded, "gnome": branded and profile == "phosh" and
            not selected.exists() and pacman.returncode != 0}
    for namespace in ("wayland-sessions", "xsessions"):
        for stem in ("phosh", "gnome", "gnome-wayland", "gnome-xorg", "gnome-classic", "gnome-classic-wayland"):
            path = LOCAL_SESSIONS / namespace / (stem + ".desktop")
            variant = "phosh" if stem == "phosh" else "gnome"
            upstream = VENDOR_SESSIONS / namespace / path.name
            entry = "# OpiArch profile session mask\n[Desktop Entry]\nName=" + stem + "\nHidden=true\n"
            if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_text() != entry)):
                continue
            if hide[variant] and upstream.is_file():
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    with path.open("x") as stream:
                        stream.write(entry)
            elif path.exists():
                path.unlink()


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
    refresh_login_sessions(result.get("profile"))


def missing_packages(result):
    return [pkg for pkg in result["packages"] if not installed([pkg])]


def apply_locked(result, *, allow_install=False, noninteractive=False):
    if not transactions or os.geteuid() != 0 or not ADMIN.is_file():
        return apply_profile(result, allow_install=allow_install, noninteractive=noninteractive)
    # Firstboot already owns the same lock. A profile already provisioned in the
    # image does not need a pre-change snapshot before firstboot completes.
    previous = read(SELECTED).get("profile") if SELECTED.is_file() else None
    reason = "before_desktop" if COMPLETE.is_file() and previous != result["profile"] else None
    missing = missing_packages(result)
    if allow_install and missing:
        transactions.prepare_transaction(missing)
        if reason is None or not snapshots.policy()["before_desktop"]:
            reason = "before_packages"
    if reason is None:
        return apply_profile(result, allow_install=allow_install, noninteractive=noninteractive)
    from management import backup
    backup.before_change("desktop", already_locked=True)
    with snapshots.checkpoint(reason, already_locked=True) as audit:
        audit["status"] = "started"
        applied = apply_profile(result, allow_install=allow_install, noninteractive=noninteractive)
        audit.update(status="completed", changed=applied.get("changed", []))
        return applied | {"snapshot_id": audit.get("snapshot_id")}


def apply_profile(result, *, allow_install=False, noninteractive=False):
    """Caller owns the shared first-boot lock; not exposed as a CLI operation."""
    if os.geteuid() != 0:
        raise ValueError("root authorization required")
    if not ADMIN.is_file():
        raise transactions.failure("FIRSTBOOT") if transactions else ValueError("administrator marker missing")
    outcome = {"requires_reboot": False}
    missing = missing_packages(result)
    if missing:
        if not allow_install:
            raise transactions.failure("CONFIRM_UPGRADE") if transactions else ValueError("packages missing; explicit network installation required")
        if transactions:
            outcome = transactions.transaction(missing, interactive=not noninteractive)
        else:
            if shutil.disk_usage("/").free < 2 * 1024 ** 3:
                raise ValueError("less than 2 GiB free; defer desktop install")
            if run("findmnt", "--fstab", "--mountpoint", "/boot", check=False).returncode == 0:
                run("mountpoint", "-q", "/boot")
            if not Path("/etc/pacman.d/gnupg/pubring.gpg").exists():
                run("pacman-key", "--init")
                run("pacman-key", "--populate", "archlinuxarm")
            run("pacman", "-Syu", "--needed", *(["--noconfirm"] if noninteractive else []), *missing)
        if not installed(result["packages"]):
            raise transactions.failure("DEPENDENCIES", "OPERATION_FAILED") if transactions else ValueError("incomplete package installation")
    manifest = read(MANIFEST)
    if not installed(mandatory_packages(manifest)):
        raise transactions.failure("SYSTEM_PACKAGES") if transactions else ValueError("mandatory system packages missing")
    saved_profile = read(SELECTED)["profile"] if SELECTED.is_file() else None
    changed = saved_profile != result["profile"]
    try:
        if changed:
            if transactions:
                transactions.progress("configure")
            try:
                set_login(result)
            except ValueError:
                if transactions:
                    raise transactions.failure("SESSION")
                raise
        if changed and result.get("manager") and Path("/usr/lib/opiarch/enable-splash").is_file():
            if result["manager"] == "gdm.service" and Path("/usr/bin/dconf").is_file():
                run("/usr/bin/dconf", "update")
            # An optional splash failure must leave the accepted text menu usable.
            run("/usr/lib/opiarch/enable-splash", check=False)
        atomic(SELECTED, result)
        activation = "next boot" if changed else public_profile().get("activation", "active")
        atomic(PUBLIC, {"profile": result["profile"], "groups": result["groups"],
                        "activation": activation, "session_restart": changed}, 0o644)
    except (OSError, ValueError, subprocess.CalledProcessError, Error):
        if changed:
            run("systemctl", "--root=/", "set-default", "multi-user.target", check=False)
        raise
    return result | outcome | {"session_restart": changed}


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
        raise transactions.failure("FIRSTBOOT") if transactions else ValueError("complete administrator and first-boot settings first")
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
    sub.add_parser("refresh-login-sessions")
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
            if transactions:
                names = transactions.inventory().keys()
                result["installed_groups"] = {
                    group: {"installed": [pkg for pkg in members if pkg in names],
                            "missing": [pkg for pkg in members if pkg not in names]}
                    for group, members in read(MANIFEST)["groups"].items()
                }
        elif args.command == "refresh-login-sessions":
            if os.geteuid() != 0:
                raise ValueError("root authorization required")
            refresh_login_sessions()
            return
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
        print("OPIARCH_RESULT " + json.dumps(result) if args.command == "apply" and args.plan_token else json.dumps(result, indent=2))
    except Error as exc:
        parser.exit(1, transactions.error_marker(exc) + "\n")
    except subprocess.TimeoutExpired:
        parser.exit(1, "OPIARCH_ERROR TIMEOUT\n")
    except (BlockingIOError, PermissionError):
        parser.exit(1, "OPIARCH_ERROR BUSY\n")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        if str(exc) == "OPIARCH_STALE_PLAN":
            parser.exit(1, "OPIARCH_ERROR STALE_PLAN\n")
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
