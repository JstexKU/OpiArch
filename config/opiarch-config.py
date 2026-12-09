#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""OpiArch configuration core: inventory and declarative package plans."""
import argparse
import importlib.machinery
import importlib.util
import os
import sys
import json
import platform
from pathlib import Path
import re
import subprocess

INSTALLED = Path("/usr/share/opiarch/packages.json")
SOURCE = Path(__file__).resolve().parents[1] / "profiles/base/packages.json"


def load(path):
    data = json.loads(path.read_text())
    if data["schema"] != 1:
        raise ValueError("unsupported manifest schema")
    lists = [data["required"], data["local"], *data["groups"].values(),
             *(p["packages"] for p in data["profiles"].values())]
    for items in lists:
        if not isinstance(items, list) or any(
                not isinstance(p, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+_.-]*", p)
                for p in items):
            raise ValueError("invalid package name")
    if set(data["required"]) & set(data["local"]):
        raise ValueError("local packages must not be resolved from upstream")
    return data


def plan(data, profile="cli", groups=()):
    if profile not in data["profiles"] or not set(groups) <= data["groups"].keys():
        raise ValueError("unknown profile or group")
    profile_data = data["profiles"][profile]
    packages = list(dict.fromkeys(data["required"] + profile_data["packages"] +
                                 [p for g in groups for p in data["groups"][g]]))
    return {"profile": profile, "profile_state": profile_data["state"],
            "groups": list(dict.fromkeys(groups)), "repository_packages": packages,
            "local_packages": data["local"], "apply_available": False}


def menu(data):
    def dialog(args):
        p = subprocess.run(["dialog", "--stdout", *args], text=True, stdout=subprocess.PIPE)
        return p.stdout if p.returncode == 0 else None
    profiles = [v for k, p in data["profiles"].items() for v in (k, p["state"])]
    profile = dialog(["--menu", "Choose environment (preview only)", "18", "65", "8", *profiles])
    if profile is None:
        return None
    groups = [v for k in data["groups"] for v in (k, " ".join(data["groups"][k]), "off")]
    chosen = dialog(["--separate-output", "--checklist", "Optional packages (preview only)",
                     "20", "76", "8", *groups])
    if chosen is None:
        return None
    result = plan(data, profile.strip(), chosen.splitlines())
    subprocess.run(["dialog", "--msgbox", "Plan only; no packages or services changed.\n" +
                    "\n".join(result["repository_packages"]), "22", "76"], check=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=INSTALLED if INSTALLED.is_file() else SOURCE)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("interactive", help="full interactive configurator (root)")
    sub.add_parser("status")
    sub.add_parser("profiles")
    sub.add_parser("menu")
    sub.add_parser("required")
    p = sub.add_parser("plan")
    p.add_argument("--profile", default="cli")
    p.add_argument("--group", action="append", default=[])
    args = parser.parse_args()
    try:
        if args.command in (None, "interactive"):
            if args.manifest != INSTALLED or os.geteuid() != 0:
                raise ValueError("run sudo opiarch-config on the installed system")
            path = "/usr/lib/opiarch/config-tui.py"
            loader = importlib.machinery.SourceFileLoader("opiarch_config_tui", path)
            spec = importlib.util.spec_from_loader(loader.name, loader)
            frontend = importlib.util.module_from_spec(spec)
            loader.exec_module(frontend)
            frontend.main()
            return
        data = load(args.manifest)
        if args.command == "required":
            print("\n".join(data["required"]))
            return
        if args.command == "profiles":
            result = {"profiles": data["profiles"], "groups": data["groups"]}
        elif args.command == "plan":
            result = plan(data, args.profile, args.group)
        elif args.command == "menu":
            result = menu(data)
            if result is None:
                return
        else:
            result = {"kernel": platform.release(), "architecture": platform.machine(),
                      "profile_apply_available": False, "first_boot_complete": False
                      if not Path("/var/lib/opiarch/setup-complete").exists() else True}
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
