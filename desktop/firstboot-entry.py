#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Extend the accepted Base account wizard with synchronous desktop selection."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


def module(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    result = importlib.util.module_from_spec(spec)
    loader.exec_module(result)
    return result


def configure(base, desktop, *, local_new_admin=None, wizard=None):
    # Only the same local console invocation that created this administrator
    # may continue without sudo. A resumed or remote session must authenticate.
    name = base.admin_identity() if local_new_admin is None else base.username(local_new_admin)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("interactive terminal required")
    with base.locked():
        if local_new_admin is not None and base.ADMIN.read_text().strip() != name:
            raise ValueError("administrator changed during local setup")
        if base.COMPLETE.exists():
            print("First boot complete. Use opiarch-desktop for profile changes.")
            return
        if wizard is not None:
            wizard.configure(base, desktop, name)
            return
        host = input("Hostname [opiarch]: ").strip() or "opiarch"
        locale = input("Locale [en_US.UTF-8]: ").strip() or "en_US.UTF-8"
        zone = base.normalize_timezone(input("Timezone (IANA or UTC+3) [UTC]: ").strip() or "UTC")
        keymap = input("Console keymap [us]: ").strip() or "us"
        default = desktop.DEFAULT.read_text().strip()
        print("Profiles: cli, phosh, plasma, gnome, xfce.")
        print("Graphical profiles are experimental until physical login is accepted.")
        profile = input(f"Desktop [{default}]: ").strip() or default
        data = desktop.read(desktop.MANIFEST)
        print("Optional groups: " + ", ".join(data["groups"]))
        groups = list(dict.fromkeys(input("Groups (space-separated, empty for none): ").split()))
        result = desktop.plan(profile, groups)
        missing = desktop.missing_packages(result)
        print(f"Host={host}, locale={locale}, timezone={zone}, keymap={keymap}")
        print(f"Profile={profile}, groups={groups}")
        print("Missing packages: " + (", ".join(missing) or "none (offline setup)"))
        if missing:
            print("Network access and full signed system upgrade required.")
        if input("Type APPLY to continue: ").strip() != "APPLY":
            return
        base.settings(host, locale, zone, keymap)
        desktop.apply_locked(result, allow_install=bool(missing))
        # Display managers have an additional ConditionPathExists for this
        # marker. A failed/interrupted transaction can always resume in CLI.
        base.atomic(base.COMPLETE, json.dumps({
            "administrator": name, "profile": profile, "groups": groups,
            "hostname": host, "locale": locale, "timezone": zone, "keymap": keymap
        }) + "\n")
        print("First boot complete. Selected environment starts after reboot.")


def local_wizard():
    # SSH and non-console terminals keep the established text flow.
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return None
    if os.ttyname(sys.stdin.fileno()) != "/dev/tty1" or os.ttyname(sys.stdout.fileno()) != "/dev/tty1":
        return None
    path = Path("/usr/lib/opiarch/setup-tui.py")
    if not path.is_file() or not Path("/usr/bin/dialog").is_file() or os.environ.get("TERM", "") in ("", "dumb"):
        return None
    frontend = module("opiarch_setup_tui", path)
    frontend.prepare_console()
    return frontend.Wizard()


def main():
    if os.geteuid() != 0:
        raise SystemExit("Root privileges required.")
    base = module("opiarch_firstboot_base", "/usr/lib/opiarch/firstboot-core.py")
    if sys.argv[1:] not in (["configure"], ["configure", "--text"], ["console"]):
        # Restricted SSH bootstrap remains a separate authenticated path.
        base.main()
        return
    desktop = module("opiarch_desktop", "/usr/bin/opiarch-desktop")
    try:
        if sys.argv[1:] == ["console"]:
            # Never grant a root continuation from a remote PTY or an existing
            # account. The dedicated local getty owns tty1.
            if not all(stream.isatty() and os.ttyname(stream.fileno()) == "/dev/tty1"
                       for stream in (sys.stdin, sys.stdout)):
                raise ValueError("local tty1 required")
            wizard = local_wizard()
            if wizard is None:
                name = base.create_admin(continue_local=True)
            else:
                name = wizard.create_admin(base)
            if name is not None:
                if wizard is None:
                    configure(base, desktop, local_new_admin=name)
                else:
                    configure(base, desktop, local_new_admin=name, wizard=wizard)
        else:
            wizard = None if sys.argv[1:] == ["configure", "--text"] else local_wizard()
            if wizard is None:
                configure(base, desktop)
            else:
                # Authenticate before displaying the resumed local setup.
                base.admin_identity()
                if not wizard.select_language():
                    return
                configure(base, desktop, wizard=wizard)
    except desktop.Error as exc:
        language = "ru" if os.environ.get("LANG", "").startswith("ru") else "en"
        detail = (exc.detail or {}).get(language, exc.reason or exc.code)
        resume = ("Войдите как администратор и запустите sudo opiarch-firstboot configure."
                  if language == "ru" else
                  "Log in as administrator and run sudo opiarch-firstboot configure.")
        print(f"{detail} {resume}", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError,
            EOFError, KeyboardInterrupt) as exc:
        print(f"Setup stopped: {exc}. Retry or choose the preinstalled profile without extra groups.", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
