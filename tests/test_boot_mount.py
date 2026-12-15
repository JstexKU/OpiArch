# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop"))
from management import boot_manager as b, diagnostics, installer, packages, snapshots as s
from management.core import Error

OPTIONS = "ro,nodev,nosuid,noexec,subvol=@,rescue=nologreplay"


class Mounts(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.work = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(s, "STATE", self.work))
        self.row = dict(name="nvme0n1p2", fstype="btrfs", mountpoints=[None], uuid="test")

    def test_exact_options_and_cleanup(self):
        with patch.object(b, "run", return_value="/dev/nvme0n1p2[/@]") as run, patch.object(
                s, "mounted", return_value={"uuid": "test", "fsroot": "/@"}):
            with self.assertRaisesRegex(ValueError, "after mount"):
                with b.volume(self.row) as path:
                    raise ValueError("after mount")
            self.assertEqual(run.call_args_list[0].args, ("mount", "-i", "-t", "btrfs", "-o",
                                                          OPTIONS, "/dev/nvme0n1p2", str(path)))
            run.assert_called_with("umount", str(path))
            self.assertFalse(path.exists())

    def test_no_retry_or_ordinary_ro(self):
        cause = subprocess.CalledProcessError(32, "mount", stderr="fsconfig failed")
        with patch.object(b, "run", side_effect=cause) as run:
            with self.assertRaises(Error) as caught, b.volume(self.row):
                self.fail()
            self.assertEqual(caught.exception.reason, "BOOT_MOUNT")
            self.assertIn("fsconfig", caught.exception.data["diagnostic"])
            run.assert_called_once()
            self.assertEqual(list(self.work.iterdir()), [])
            with self.assertRaises(Error) as busy, b.volume(self.row | {"mountpoints": ["/mnt"]}):
                self.fail()
            self.assertEqual(busy.exception.reason, "BOOT_BUSY")
            run.assert_called_once()

    def test_error_report_and_polkit(self):
        cause = b.failure("BOOT_MOUNT", "/private " + OPTIONS, subprocess.CalledProcessError(32, "mount"))
        with patch.object(b, "LAST_ERROR", self.work / "last"), patch.object(s, "lock", nullcontext), patch.object(
                b, "inventory", side_effect=cause):
            with self.assertRaises(Error):
                b.request("switch-plan", "nvme")
            report = diagnostics.boot_failure()
            self.assertEqual((report["stage"], report["status"], report["filesystem"]), ("BOOT_MOUNT", 32, "btrfs"))
            self.assertNotIn("/private", json.dumps(report))
        for reason in ("BOOT_BUSY", "BOOT_MOUNT", "BOOT_UUID", "BOOT_CONFIG", "BOOT_FILE", "BOOT_KERNEL", "BOOT_STALE"):
            with patch.object(packages.subprocess, "Popen") as process:
                proc = process.return_value.__enter__.return_value
                proc.stdout = ['OPIARCH_RESULT {"diagnostic":"test"}', "OPIARCH_ERROR " + reason]
                proc.wait.return_value = 1
                with self.assertRaises(Error) as caught:
                    packages.authorize(["/usr/bin/pkexec", installer.HELPER, "switch-plan", "nvme"])
                error = caught.exception
                self.assertEqual(error.reason, reason)
                self.assertNotEqual(error.detail["ru"], error.detail["en"])
                self.assertEqual(error.data["diagnostic"], "test")

    @unittest.skipUnless(os.environ.get("OPIARCH_TEST_BTRFS") == "1", "isolated loop fixtures only")
    def test_real_btrfs_and_fat(self):
        def run(*cmd):
            return subprocess.check_output(cmd, text=True).strip()

        for kind in ("btrfs", "vfat"):
            backing = self.work / (kind + ".img")
            run("truncate", "-s", "512M", str(backing))
            device = run("losetup", "--find", "--show", str(backing))
            self.assertRegex(device, r"^/dev/loop[0-9]+$")
            self.stack.callback(run, "losetup", "-d", device)
            self.assertEqual(run("losetup", "-n", "-O", "BACK-FILE", device), str(backing))
            run("mkfs." + kind, device)
            uid = run("blkid", "-p", "-s", "UUID", "-o", "value", device)
            if kind == "btrfs":
                top = self.work / "top"
                top.mkdir()
                run("mount", device, str(top))
                try:
                    run("btrfs", "subvolume", "create", str(top / "@"))
                    (top / "@/marker").write_text("FIX3")
                finally:
                    run("umount", str(top))
            run("udevadm", "settle")
            row = dict(name=Path(device).name, mountpoints=[], fstype=kind, uuid=uid)
            with self.assertRaisesRegex(ValueError, "fixture interruption"):
                with b.volume(row) as path:
                    opts = run("findmnt", "-n", "-M", str(path), "-o", "OPTIONS").split(",")
                    self.assertTrue({"ro", "nodev", "nosuid", "noexec"} <= set(opts))
                    if kind == "btrfs":
                        self.assertEqual((path / "marker").read_text(), "FIX3")
                    raise ValueError("fixture interruption")
            self.assertFalse(path.exists())
            self.assertNotIn(str(path), Path("/proc/self/mountinfo").read_text())


if __name__ == "__main__":
    unittest.main()
