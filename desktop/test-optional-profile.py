#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Install one optional desktop in a disposable ARM64 CI container only."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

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
profile = sys.argv[1]
assert profile in {"plasma", "gnome", "xfce"}
loader = importlib.machinery.SourceFileLoader("desktop", "/usr/bin/opiarch-desktop")
spec = importlib.util.spec_from_loader(loader.name, loader)
d = importlib.util.module_from_spec(spec)
loader.exec_module(d)


def run(*args):
    return subprocess.check_output(args, text=True).strip()


assert not d.ADMIN.exists()
assert not d.COMPLETE.exists()
result = d.plan(profile)
# CI-only setup workaround, not a production profile installation option.
for cmd in (["pacman-key", "--init"], ["pacman-key", "--populate", "archlinuxarm"],
            ["pacman", "-Syu", "--disable-sandbox-filesystem", "--noconfirm", "--needed", *result["packages"]]):
    subprocess.run(cmd, check=True)
assert d.installed(result["packages"])
d.verify_session(result)
sessions = [Path(p) for p in result["sessions"] if Path(p).is_file()]
assert sessions
for session in sessions:
    owner = run("pacman", "-Qqo", str(session))
    command = next(line[5:] for line in session.read_text().splitlines() if line.startswith("Exec="))
    argv = shlex.split(command)
    assert argv and shutil.which(argv[0]), (session, command)
    print(f"PASS: session {session} owned by {owner}, Exec={command}", flush=True)
# Test-only markers; this container is destroyed, never exported or published.
d.ADMIN.write_text("testadmin\n")
d.COMPLETE.write_text("{}\n")
changed = d.apply(profile)
if native_image:
    assert changed.get("snapshot_id"), "desktop change did not create its required snapshot"
assert d.ALIAS.resolve() == (d.UNIT_DIR / result["manager"]).resolve()
assert run("systemctl", "--root=/", "get-default") == "graphical.target"
assert run("systemctl", "--root=/", "is-enabled", "sshd.service") == "enabled"
d.apply("cli")
assert run("systemctl", "--root=/", "get-default") == "multi-user.target"
assert not d.ALIAS.is_symlink()
assert d.installed(result["packages"])
assert d.installed(d.read(d.MANIFEST)["required"] + d.read(d.MANIFEST)["local"])
print(f"PASS: {profile} native installation, packaged session, offline display-manager activation and CLI fallback", flush=True)
