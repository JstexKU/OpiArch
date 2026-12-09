#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Document current audit findings using synthetic data and mocked boundaries."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


boot = load("boot", "bootloader/opiarch-boot.py")
tui = load("tui", "desktop/config-tui.py")


class NegativeProbes(unittest.TestCase):
    def test_future_approval_must_reject_noninteger_schema(self):
        target = {"device": "mtd0"}
        original = b"synthetic"
        approval = {
            "schema": True,
            "target": target,
            "original_sha256": boot.sha(original),
            "candidate_sha256": boot.SPI_SHA256,
            "recovery_version": boot.RECOVERY_VERSION,
            "layout_reviewed": True,
            "offboard_backup_verified": True,
            "operations": ["update", "restore"],
        }
        with self.assertRaises(ValueError):
            boot.validate_approval(approval, target, original, "update")

    def test_future_approval_must_reject_combined_operation_grant(self):
        target = {"device": "mtd0"}
        original = b"synthetic"
        approval = {
            "schema": 1,
            "target": target,
            "original_sha256": boot.sha(original),
            "candidate_sha256": boot.SPI_SHA256,
            "recovery_version": boot.RECOVERY_VERSION,
            "layout_reviewed": True,
            "offboard_backup_verified": True,
            "operations": ["update", "restore"],
        }
        with self.assertRaises(ValueError):
            boot.validate_approval(approval, target, original, "restore")

    def test_ssh_must_stop_before_requesting_write_plan(self):
        center = object.__new__(tui.Center)
        center.ui = Mock()
        center.ui.choose.return_value = "update"
        # Empty inputs prevent any command even on the reviewed implementation.
        center.ui.dialog.return_value = ""
        with patch.object(tui, "remote", return_value=True), patch.object(tui.subprocess, "run") as run:
            center.spi_transaction({"write_policy_configured": True}, "mtd0")
        run.assert_not_called()
        center.ui.choose.assert_not_called()

    def test_exact_sector_boundary_and_preserved_suffix(self):
        before = b"O" * 0x1000000
        payload = b"N" * 0x1B1600
        plan, desired = boot.plan_bytes(before, payload, 4096)
        self.assertEqual(plan["erase_extent"], 0x1B2000)
        self.assertEqual(desired[0x1B1600:0x1B2000], b"O" * 2560)
        self.assertEqual(desired[0x1B2000:], before[0x1B2000:])
        self.assertEqual(len(desired), 0x1000000)

    def test_mocked_kernel_rejects_readonly_and_wrong_geometry(self):
        target = {"device": "mtd0", "dev": "90:0", "size": 0x1000000, "erasesize": 4096}
        fake_stat = Mock(st_mode=0o020600, st_rdev=boot.os.makedev(90, 0))

        for flags, size in ((0, 0x1000000), (0x400, 0x800000)):
            def get_info(fd, request, buf, mutate):
                self.assertEqual((fd, request, len(buf), mutate), (42, 0x80204D01, 32, True))
                buf[:] = boot.struct.pack("=B3xIIIIIQ", 3, flags, size, 4096, 1, 0, 0)

            with (
                self.subTest(flags=flags, size=size),
                patch.object(boot, "qualified_target"),
                patch.object(boot, "spi_target", return_value=target),
                patch.object(boot.os, "open", return_value=42),
                patch.object(boot.os, "fstat", return_value=fake_stat),
                patch.object(boot.os, "close") as close,
                patch.object(boot.fcntl, "ioctl", side_effect=get_info) as ioctl,
            ):
                with self.assertRaisesRegex(ValueError, "kernel MTD geometry"):
                    with boot.MtdWriter(target):
                        self.fail("mock writer accepted wrong MTD info")
                close.assert_called_once_with(42)
                ioctl.assert_called_once()


if __name__ == "__main__":
    unittest.main()
