# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
from pathlib import Path
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import devices, installer
from management.core import Error

spec = importlib.util.spec_from_file_location("target", ROOT / "installer/migration-target.py")
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)
storage_spec = importlib.util.spec_from_file_location("storage", ROOT / "installer/opiarch-storage.py")
storage = importlib.util.module_from_spec(storage_spec)
storage_spec.loader.exec_module(storage)
ROOT_UUID = "11111111-2222-4333-8444-555555555555"
NEW_UUID = "66666666-7777-4888-8999-aaaaaaaaaaaa"


class StorageInstaller(unittest.TestCase):
    def test_nvme_target_rejects_partitions_in_use(self):
        item = {"path": "/dev/nvme0n1", "type": "disk", "ro": False, "serial": "FIXTURE",
                "maj:min": "259:0", "size": 16 * installer.GIB, "children": [
                    {"path": "/dev/nvme0n1p1", "type": "part", "partuuid": "fixture"}]}
        with tempfile.TemporaryDirectory() as work, patch.object(storage, "BLOCK_SYSFS", Path(work)):
            for name in ("nvme0n1", "nvme0n1p1"):
                (Path(work) / name / "holders").mkdir(parents=True)
            (Path(work) / "nvme0n1/diskseq").write_text("42")
            aliases = ["/dev/disk/by-id/nvme-fixture"]
            plan = storage.migration_target(item, "nvme", aliases, set(), set())
            self.assertEqual(plan["disk_sequence"], 42)
            self.assertEqual(plan["partitions"][0]["partuuid"], "fixture")
            self.assertFalse(plan["write_available"])
            self.assertIsNone(storage.migration_target(item, "nvme", aliases, {"/dev/nvme0n1p1"}, set()))
            self.assertIsNone(storage.migration_target(item, "nvme", aliases, set(), {"nvme0n1p1"}))
            (Path(work) / "nvme0n1p1/holders/dm-0").touch()
            self.assertIsNone(storage.migration_target(item, "nvme", aliases, set(), set()))

    def test_physical_plan_token_changes_when_the_reviewed_device_changes(self):
        item = {"path": "/dev/nvme0n1", "type": "disk", "ro": False}
        with tempfile.TemporaryDirectory() as work, patch.object(storage, "STATE", Path(work)), \
                patch.object(storage, "BY_ID", Path(work)), \
                patch.object(storage, "sd_source", return_value=("/dev/mmcblk0", "/dev/mmcblk0p1", "/dev/mmcblk0p2")), \
                patch.object(storage, "block", side_effect=lambda value: str(value.resolve())), \
                patch.object(storage, "run", return_value='{"blockdevices": [{"path": "/dev/nvme0n1", "type": "disk", "ro": false}]}'), \
                patch.object(storage, "migration_target") as candidate:
            (Path(work) / "setup-complete").touch()
            alias = Path(work) / "nvme-fixture"
            alias.symlink_to(item["path"])
            chosen = {"device": item["path"], "by_id": [str(alias)], "disk_sequence": 42, "write_available": False}
            candidate.return_value = chosen
            token = storage.migration_plan(str(alias))["plan_token"]
            self.assertEqual(storage.migration_plan(str(alias), token)["plan_token"], token)
            chosen["disk_sequence"] += 1
            with self.assertRaisesRegex(ValueError, "changed"):
                storage.migration_plan(str(alias), token)
            with self.assertRaisesRegex(ValueError, "stable"):
                storage.migration_plan(item["path"])
            self.assertNotIn("plan_token", storage.migration_plan())

    def test_device_roles_and_dependencies(self):
        tree = {"name": "ambient-test", "type": "disk", "tran": "usb", "children": [
            {"name": "ambient-test-p1", "type": "part", "mountpoints": ["/", "/.snapshots"]},
            {"name": "ambient-test-dm", "type": "crypt", "mountpoints": [None]},
        ]}
        result = devices.describe_disk(tree)
        self.assertEqual(result["medium"], "usb")
        self.assertEqual(result["roles"], ["system", "recovery"])
        self.assertTrue(result["busy"])

    def test_plan_rejects_aliases_preexisting_output_space_and_stale_identity(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "source.img"
            source.touch()
            with source.open("r+b") as stream:
                stream.truncate(2 * installer.GIB)
            source.chmod(0o400)
            params = ("source.img", "out.img", "nvme", "configured", 4, 512, "1" * 64)
            with patch.object(installer, "store", return_value=folder), patch.object(installer.shutil, "which", return_value="ok"), \
                 patch.object(installer.snapshots, "lock", side_effect=nullcontext), \
                 patch.object(installer.os, "geteuid", return_value=os.geteuid()), \
                 patch.object(installer.shutil, "disk_usage", return_value=type("Usage", (), {"free": 6*installer.GIB})()), \
                 patch.object(installer.stat, "S_ISREG", wraps=installer.stat.S_ISREG):
                # Root ownership is validated separately on hosted loop runs.
                identity = source.stat()
                fake = os.stat_result((identity.st_mode, identity.st_ino, identity.st_dev, 1, 0,
                                       identity.st_gid, identity.st_size, identity.st_atime,
                                       identity.st_mtime, identity.st_ctime))
                real = Path.lstat
                with patch.object(Path, "lstat", lambda p: fake if p == source else real(p)):
                    reviewed = installer.plan(*params)
                    self.assertFalse(reviewed["physical_write_available"])
                    self.assertEqual(reviewed["root_start_sector"], 32768 + 512 * 2048)
                    with self.assertRaises(Error) as stale:
                        installer.run(*params, "2" * 64)
                    self.assertEqual(stale.exception.code, "STALE_PLAN")
                    (folder / "out.img").symlink_to("/dev/null")
                    with self.assertRaises(Error) as collision:
                        installer.plan(*params)
                    self.assertEqual(collision.exception.reason, "INSTALL_OUTPUT")
                    (folder / "out.img").unlink()
                    with self.assertRaises(Error):
                        installer.plan("source.img", "/dev/nvme0n1", *params[2:])
                    with patch.object(installer.shutil, "disk_usage", return_value=type("Usage", (), {"free": 0})()):
                        with self.assertRaises(Error) as small:
                            installer.plan(*params)
                        self.assertEqual(small.exception.reason, "INSTALL_SPACE")

    def test_recovery_entries_excluded_and_existing_edid_rebound(self):
        layout = target.load_layout()
        fstab, menu = layout.configs(ROOT_UUID, "AABB-CCDD", splash=True)
        suffix = "a" * 64
        edid = next(row for row in menu.split("\nLABEL ") if row.startswith("pciefix\n"))
        edid = edid.replace("pciefix\n", "opiarch-edid\n", 1)
        edid = edid.replace("/initramfs-opiarch-splash.img", f"/opiarch-edid/{suffix}.img")
        edid = edid.strip() + f" drm.edid_firmware=HDMI-A-1:edid/opiarch-{suffix}.bin\n"
        menu = menu.replace("DEFAULT pciefix", "DEFAULT opiarch-edid")
        menu += "\nLABEL " + edid + "\nLABEL recovery-" + "0" * 24 + "\n"
        before, new_fstab, result = target.menu_for(menu, ROOT_UUID, "AABB-CCDD", NEW_UUID, "1234-ABCD")
        self.assertEqual(before, fstab)
        self.assertIn("DEFAULT opiarch-edid", result)
        self.assertIn("LABEL pciefix-text", result)
        self.assertNotIn("recovery-", result)
        self.assertNotIn(ROOT_UUID, result)
        self.assertIn(NEW_UUID, result)
        self.assertIn("UUID=1234-ABCD /boot", new_fstab)


if __name__ == "__main__":
    unittest.main()
