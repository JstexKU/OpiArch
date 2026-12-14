#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Integration checks against the installed target, executed inside the image chroot."""
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, "/usr/lib/opiarch")
from management import backup, packages as transactions, performance, recovery, snapshots
from management.registry import MODULES

variant = sys.argv[1]
assert variant in ("base", "touch")
packages = ["opiarch-management", "opiarch-branding"] + (["opiarch-control-center"] if variant == "touch" else [])
inventory = {line.split()[0]: line.split()[1] for line in subprocess.check_output(
    ["/usr/bin/pacman", "-Q", *packages], text=True).splitlines()}
for path, owner in {
    "/usr/bin/opiarchctl": "opiarch-management",
    "/usr/bin/opiarch-config": "opiarch-management",
    "/usr/bin/opiarch-snapshot-recovery": "opiarch-management",
    "/usr/lib/opiarch/manage-backup": "opiarch-management",
    "/usr/lib/opiarch/installer/backup-recovery.py": "opiarch-management",
    "/usr/lib/opiarch/apply-repository": "opiarch-management",
    "/usr/lib/opiarch/manage-boot-edid": "opiarch-management",
    "/usr/lib/opiarch/sync-rtc": "opiarch-management",
    "/usr/lib/opiarch/manage-snapshots": "opiarch-management",
    "/usr/lib/opiarch/apply-performance": "opiarch-management",
    "/usr/lib/opiarch/apply-updates": "opiarch-management",
    **({
        "/usr/bin/opiarch-phosh-session": "opiarch-control-center",
        "/usr/lib/opiarch/phosh-login": "opiarch-control-center",
        "/usr/share/wayland-sessions/opiarch-phosh.desktop": "opiarch-control-center",
        "/usr/lib/systemd/user/mobi.phosh.Shell.service.d/30-opiarch-login.conf": "opiarch-control-center",
        "/usr/share/opiarch/branding/greeter-logo.png": "opiarch-branding",
    } if variant == "touch" else {}),
}.items():
    assert subprocess.check_output(["/usr/bin/pacman", "-Qqo", path], text=True).strip() == owner, path

for unit in ("opiarch-snapshot.service", "opiarch-snapshot.timer", "opiarch-performance.service"):
    assert Path("/usr/lib/systemd/system", unit).is_file()
assert not Path("/etc/systemd/system/timers.target.wants/opiarch-snapshot.timer").exists()
assert not Path("/etc/opiarch/performance.json").exists()
assert not Path("/etc/opiarch/backup.json").exists()
assert Path("/etc/systemd/system/timers.target.wants/opiarch-rtc-sync.timer").is_symlink()
assert not Path("/etc/systemd/system/timers.target.wants/opiarch-backup.timer").exists()
backup.require_restic()
assert performance.config()["profile"] == "balanced"
operations = {key: MODULES[key].metadata()["operations"] for key in ("updates", "snapshots", "performance", "appearance", "backup", "storage")}
assert {"check", "apply", "history", "repository-plan"} <= operations["updates"].keys()
assert {"create", "plan", "apply"} <= operations["snapshots"].keys()
assert {"plan", "apply", "diagnostics"} <= operations["performance"].keys()
assert {"apply-touch", "apply-boot-edid"} <= operations["appearance"].keys()
assert {"create", "restore-plan", "verify"} <= operations["backup"].keys()
assert "install-apply" in operations["storage"]

# At this stage the input retains its original Extlinux and fstab. Verify the
# exact bundle Snapshot Manager would capture before assigning new UUIDs.
fstab = Path("/etc/fstab").read_text()
rows = {line.split()[1]: line.split()[0] for line in fstab.splitlines() if line and not line.startswith("#")}
identity = {"root_uuid": rows["/"].removeprefix("UUID=").lower(),
            "boot_uuid": rows["/boot"].removeprefix("UUID=").lower(), "root_volume": "@"}
recovery.fstab_for(fstab, identity, "@", "@opiarch-restore-" + "0" * 24)
_, version, hashes = snapshots.boot_bundle(Path("/boot"), Path("/"), identity)
assert version == "7.3.8-opiarch-pciefix"
transactions.policy()

# Verify the running-kernel ABI for the radio stack, independently of firmware.
radio_modules = {}
for module in ("brcmfmac", "brcmutil", "cfg80211", "hci_uart", "btbcm"):
    vermagic = subprocess.check_output(
        ["/usr/bin/modinfo", "-k", version, "-F", "vermagic", module], text=True).split()
    if not vermagic or vermagic[0] != version:
        raise SystemExit(f"{module} missing or incompatible with kernel {version}")
    radio_modules[module] = vermagic[0]

if variant == "touch":
    native = Path("/usr/share/wayland-sessions")
    masks = Path("/usr/local/share/wayland-sessions")
    for session in ("gnome.desktop", "phosh.desktop"):
        assert (native / session).is_file()
        assert "Hidden=true" in (masks / session).read_text()
    greeter = Path("/etc/dconf/db/gdm.d/90-opiarch").read_text()
    assert "screen-keyboard-enabled=true" in greeter and "greeter-logo.png" in greeter
    assert b"gdm-password" in Path("/usr/lib/opiarch/phosh-login").read_bytes()
else:
    assert not Path("/usr/bin/opiarch-control-center").exists()

print(json.dumps({"packages": inventory, "operations": operations, "snapshot_kernel": version,
                  "snapshot_boot_files": hashes, "radio_modules": radio_modules, "variant": variant}, indent=2))
