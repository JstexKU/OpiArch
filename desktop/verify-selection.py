#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Offline native-container test of actual profile boot links and firstboot state."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    obj = importlib.util.module_from_spec(spec)
    loader.exec_module(obj)
    return obj


def run(*args):
    return subprocess.check_output(args, text=True).strip()


assert os.geteuid() == 0
native_image = os.environ.get("OPIARCH_TEST_ALPHA_LOOP") == "1"
if native_image:
    assert subprocess.check_output(
        ["findmnt", "-n", "-o", "FSTYPE,FSROOT", "-M", "/"], text=True
    ).split() == ["btrfs", "/@"]
    assert subprocess.check_output(
        ["findmnt", "-n", "-o", "FSROOT", "-M", "/.snapshots"], text=True
    ).strip() == "/@snapshots"
else:
    assert Path("/.dockerenv").exists()
d = load("desktop", "/usr/bin/opiarch-desktop")
from management.core import Error
profile = d.DEFAULT.read_text().strip()
assert profile in {"cli", "phosh"}
try:
    d.apply(profile)
except Error as error:
    assert error.reason == "FIRSTBOOT"
else:
    raise AssertionError("unconfigured image allowed desktop apply")
# Synthetic marker only inside a disposable test container, never exported.
d.ADMIN.write_text("testadmin\n")
result = d.plan(profile)
assert not d.missing_packages(result)
d.apply_locked(result)
assert not d.COMPLETE.exists()
assert json.loads(d.SELECTED.read_text())["profile"] == profile
for manager in d.MANAGERS:
    assert "ConditionPathExists=/var/lib/opiarch/setup-complete" in (
        Path("/etc/systemd/system") / (manager + ".d") / "opiarch-firstboot.conf").read_text()
assert run("systemctl", "--root=/", "is-enabled", "sshd.service") == "enabled"
expected = "graphical.target" if profile == "phosh" else "multi-user.target"
assert run("systemctl", "--root=/", "get-default") == expected
if profile == "phosh":
    assert d.ALIAS.resolve() == (d.UNIT_DIR / "gdm.service").resolve()
    if hasattr(d, "ACCOUNTS"):
        session = "opiarch-phosh" if Path(
            "/usr/share/wayland-sessions/opiarch-phosh.desktop").is_file() else "phosh"
        assert f"Session={session}" in (d.ACCOUNTS / "testadmin").read_text()
d.COMPLETE.write_text("{}\n")
d.apply("cli")
assert run("systemctl", "--root=/", "get-default") == "multi-user.target"
assert not d.ALIAS.is_symlink()
if profile == "phosh":
    d.apply("phosh")
    assert d.ALIAS.resolve() == (d.UNIT_DIR / "gdm.service").resolve()
    assert run("systemctl", "--root=/", "get-default") == "graphical.target"
print("PASS: actual offline systemd links, CLI/Phosh switching, firstboot gate and SSH preservation")
