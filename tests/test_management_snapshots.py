# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack, contextmanager, nullcontext
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import backup, packages, recovery, registry, snapshots as s
from management.core import Error

SPEC = importlib.util.spec_from_file_location("layout", ROOT / "installer/image-layout.py")
layout = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(layout)
ID = "9" * 24
FS_UUID = "11111111-2222-4333-8444-555555555555"
BOOT_UUID = "1234-ABCD"
IDENTITY = {"root_uuid": FS_UUID, "boot_uuid": BOOT_UUID.lower(), "root_volume": "@"}


class Contracts(unittest.TestCase):
    def test_strict_boot_paths_and_subvolumes(self):
        fstab, config = layout.configs(FS_UUID, BOOT_UUID)
        result = s.boot_entry(config, IDENTITY)
        self.assertIn("rootflags=subvol=@", result["APPEND"])
        for invalid in (config.replace("/Image-opiarch", "/../Image-opiarch"),
                        config.replace("rootflags=subvol=@", "rootflags=subvol=@home"),
                        config.replace("  FDT ", "  FDT /duplicate.dtb\n  FDT ", 1)):
            with self.assertRaises(Error):
                s.boot_entry(invalid, IDENTITY)
        target = "@opiarch-restore-" + ID
        backup = recovery.append_entry(config, IDENTITY | {"id": ID, "boot_entry": result}, target)
        self.assertEqual(s.boot_entry(backup, IDENTITY), result)
        self.assertIn("rootflags=subvol=" + target,
                      s.boot_entry(backup, IDENTITY | {"root_volume": target})["APPEND"])
        converted = recovery.fstab_for(fstab, IDENTITY, "@", target)
        for name in s.SEGMENTS.values():
            self.assertIn("subvol=" + name[1:], converted)
        with self.assertRaises(Error):
            recovery.fstab_for(fstab.replace("subvol=@home", "subvol=@"), IDENTITY, "@", target)

    def test_constrained_extlinux_default_and_lifecycle_choices(self):
        fstab, config = layout.configs(FS_UUID, BOOT_UUID)
        point = IDENTITY | {"id": ID, "boot_entry": s.boot_entry(config, IDENTITY)}
        target = "@opiarch-restore-" + ID
        label = "recovery-" + ID
        queued = {"id": ID, "staged": True, "root_volume": target, "boot_label": label}
        combined = recovery.append_entry(config, point, target)
        recovery_config = recovery.set_default(combined, "pciefix", label)
        self.assertEqual(recovery.set_default(recovery_config, label, "pciefix"), combined)
        self.assertEqual(s.boot_entry(recovery_config, IDENTITY | {"root_volume": target})["LINUX"],
                         "/opiarch-recovery/" + ID + "/linux")
        self.assertEqual(recovery.choices(queued | {"state": "awaiting_boot"}, target, label, "pciefix")[0], "booted")
        self.assertIn("finish-recovery", recovery.choices(queued | {"state": "returning"}, "@", "pciefix", "pciefix")[1])
        self.assertNotIn("finish-recovery", recovery.choices(queued, target, label, "pciefix")[1])
        with self.assertRaises(Error):
            recovery.set_default(combined, label, "pciefix")
        with self.assertRaises(Error):
            s.extlinux("DEFAULT pciefix\n" + combined)

    def test_token_stales_on_protection_change_and_prevents_path_injection(self):
        point = {"id": ID, "protected": False, "created_at": "2026-01-01"}
        report = {"available": True, "snapshots": [point], "pending": None}
        token = s.plan("delete", ID, report=report)["plan_token"]
        new = report | {"pending": {"id": "8" * 24}}
        self.assertNotEqual(token, s.plan("delete", ID, report=new)["plan_token"])
        for name in ("../../@", "/@", "x" * 100):
            with self.assertRaises(Error):
                s.plan("delete", name, report=report)
        with self.assertRaises(Error):
            s.plan("delete", ID, report=report | {"snapshots": [point | {"protected": True}]})

    def test_registry_routes_action_to_plan_and_polkit_helper(self):
        report = {"available": True, "snapshots": [{"id": ID, "protected": False}], "pending": None}
        with patch.object(s, "status", return_value=report), patch.object(packages, "authorize") as helper:
            for action, value in (("protect", "on"), ("delete", None), ("restore", None), ("cancel", None)):
                report["pending"] = {"id": ID} if action == "cancel" else None
                args = {"action": action, "snapshot": ID, "value": value}
                plan = registry.dispatch("snapshots", "plan", args)
                token = plan["plan_token"]
                registry.dispatch("snapshots", "apply", args | {"token": token, "polkit": True})
                helper.assert_called_with(["/usr/bin/pkexec", "/usr/lib/opiarch/manage-snapshots",
                                           "apply", action, ID, token, value or "-"])

    def test_retention_preserves_manual_protected_and_pending(self):
        rows = [{"id": str(i) * 24, "type": t, "protected": p} for i, t, p in (
            (1, "manual", False), (2, "periodic", True), (3, "periodic", False),
            (4, "before_update", False), (5, "periodic", False))]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "pending.json").touch()
            with patch.object(s, "entries", return_value=rows), patch.object(s, "json_read", return_value={"id": "5" * 24}), \
                 patch.object(s, "remove") as remove, patch.object(s, "index"):
                s.retention(base, {"keep_automatic": 2}, True)
                remove.assert_called_once_with(base, "4" * 24)

    def test_failed_mandatory_snapshot_blocks_pacman(self):
        @contextmanager
        def failed(_, *, already_locked):
            self.assertTrue(already_locked)
            s.fail("SNAPSHOT_SPACE")
            yield
        with patch.object(packages.os, "geteuid", return_value=0), patch.object(packages, "preflight"), \
             patch.object(packages, "checked_plan", return_value={"plan_token": "2" * 64, "count": 1, "download_bytes": 4}), \
             patch.object(packages, "verify_keyring"), patch.object(s, "lock", side_effect=nullcontext), \
             patch.object(s, "checkpoint", failed), patch.object(packages, "transaction") as update, \
             patch.object(backup, "before_change", return_value=None):
            with self.assertRaises(Error) as error:
                packages.apply_privileged("2" * 64)
            self.assertEqual(error.exception.reason, "SNAPSHOT_SPACE")
            update.assert_not_called()


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()


@unittest.skipUnless(os.environ.get("OPIARCH_TEST_BTRFS") == "1", "needs isolated loop mounts")
class Filesystems(unittest.TestCase):
    def test_snapshot_and_offline_restore(self):
        self.exercise_restore(embedded=False)

    def test_snapshot_and_embedded_restore(self):
        self.exercise_restore(embedded=True)

    def exercise_restore(self, *, embedded):
        with tempfile.TemporaryDirectory() as work, ExitStack() as cleanup:
            work = Path(work)
            top, boot, root, points = [work / name for name in ("top", "boot", "root", "points")]
            for path in (top, boot, root, points):
                path.mkdir()
            for name, size, cmd in (
                ("btrfs", "1G", ["mkfs.btrfs", "-f", "-U", FS_UUID]),
                ("fat", "128M", ["mkfs.vfat", "-F", "32", "-i", BOOT_UUID.replace("-", "")]),
            ):
                backing = work / (name + ".img")
                run("truncate", "-s", size, str(backing))
                dev = run("losetup", "-f", "--show", str(backing))
                self.assertRegex(dev, "^/dev/loop[0-9]+$")
                self.assertEqual(run("losetup", "-n", "-O", "BACK-FILE", dev), str(backing))
                cleanup.callback(run, "losetup", "-d", dev)
                run(*cmd, dev)
                if name == "btrfs":
                    btrfs_dev = dev
                else:
                    boot_dev = dev
            run("mount", "-o", "subvolid=5", btrfs_dev, str(top))
            cleanup.callback(run, "umount", str(top))
            run("mount", "-o", "umask=0077", boot_dev, str(boot))
            cleanup.callback(run, "umount", str(boot))
            for volume in ("@", "@home", "@log", "@cache", "@snapshots"):
                run("btrfs", "subvolume", "create", str(top / volume))
            with ExitStack() as online:
                for volume, target in (("@", root), ("@snapshots", points)):
                    run("mount", "-o", "subvol=" + volume, btrfs_dev, str(target))
                    online.callback(run, "umount", str(target))
                for dirname in ("etc", "usr/lib/modules/test-kernel", "var/lib/pacman/local"):
                    (root / dirname).mkdir(parents=True, exist_ok=True)
                (root / "usr/lib/modules/test-kernel/modules.dep").touch()
                (top / "@home/document").write_text("current user data")
                (root / "etc/os-note").write_text("before")
                (root / "var/lib/pacman/db.lck").write_text("opiarch-snapshot-lock 123\n")
                fstab, conf = layout.configs(FS_UUID, BOOT_UUID)
                (root / "etc/fstab").write_text(fstab)
                entry = s.boot_entry(conf, IDENTITY)
                for key in ("LINUX", "INITRD", "FDT"):
                    dest = boot / entry[key].lstrip("/")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(b"Linux version test-kernel " if key == "LINUX" else key.encode())
                (boot / "extlinux").mkdir()
                (boot / "extlinux/extlinux.conf").write_text(conf)
                with patch.object(s, "MOUNT", points), patch.object(s, "ROOT", root), patch.object(s, "BOOT", boot), \
                     patch.object(s, "policy", return_value=s.DEFAULTS | {"minimum_free_mib": 0, "keep_automatic": 1}), \
                     patch.object(packages, "capture", side_effect=lambda *a, **k: (
                         "usr/lib/modules/test-kernel/kernel/file.ko" if a[0].endswith("lsinitcpio") else "opiarch-management 0.1.0-6")):
                    base = s.store(create=True)
                    s.create(base, IDENTITY, "periodic")
                    s.create(base, IDENTITY, "periodic")
                    self.assertEqual(len(s.entries(base)), 1)
                    point = s.create(base, IDENTITY, "manual", "Current")
                    place = s.entry_dir(base, point["id"])
                    s.save(place / "point.json", point | {"protected": True})
                    with self.assertRaises(Error):
                        s.remove(base, point["id"])
                    s.save(base / "pending.json", {"id": point["id"], "scheduled_at": s.now()})
                    (root / "etc/os-note").write_text("changed")
                    self.assertFalse((place / "root/home/document").exists())
                    if embedded:
                        state = work / "state"
                        state.mkdir(mode=0o700)
                        with patch.object(s, "STATE", state), patch.object(s, "layout", return_value=IDENTITY), \
                             patch.object(s, "pacman_idle", return_value=nullcontext()):
                            s.index(base)
                            review = s.plan("prepare-recovery", point["id"])
                            with self.assertRaises(Error):
                                s.change("prepare-recovery", point["id"], "a" * 64)
                            with patch.object(recovery, "copy_verified", side_effect=OSError("interrupted")):
                                with self.assertRaises(OSError):
                                    s.change("prepare-recovery", point["id"], review["plan_token"])
                            replay = s.plan("prepare-recovery", point["id"])
                            self.assertNotEqual(review["plan_token"], replay["plan_token"])
                            result = s.change("prepare-recovery", point["id"], replay["plan_token"])
                            self.assertFalse(list(state.glob("opiarch-recovery-*")))
                            self.assertEqual(s.status()["boot_review"]["state"], "prepared")
            if not embedded:
                with patch.object(packages, "capture", side_effect=lambda *a, **k: (
                        "usr/lib/modules/test-kernel/kernel/file.ko" if a[0].endswith("lsinitcpio") else "opiarch-management 0.1.0-6")):
                    review = recovery.stage(top, boot, point["id"], "0" * 64)
                    with patch.object(recovery, "copy_verified", side_effect=OSError("interrupted")):
                        with self.assertRaises(OSError):
                            recovery.stage(top, boot, point["id"], review["plan_token"])
                    review = recovery.stage(top, boot, point["id"], "0" * 64)
                    result = recovery.stage(top, boot, point["id"], review["plan_token"])
                    repeated = recovery.stage(top, boot, point["id"], "0" * 64)
                    self.assertTrue(repeated["already_prepared"])
            restored = top / result["target"]
            self.assertEqual((restored / "etc/os-note").read_text(), "before")
            self.assertFalse((restored / "var/lib/pacman/db.lck").exists())
            self.assertEqual((top / "@/etc/os-note").read_text(), "changed")
            self.assertEqual((top / "@home/document").read_text(), "current user data")
            self.assertIn("DEFAULT pciefix", (boot / "extlinux/extlinux.conf").read_text())
            self.assertEqual((boot / "opiarch-recovery" / point["id"] / "linux").read_bytes(),
                             (boot / entry["LINUX"].lstrip("/")).read_bytes())


if __name__ == "__main__":
    unittest.main()
