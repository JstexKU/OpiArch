# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("target", root / "installer/migration-target.py")
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)


class TargetTests(unittest.TestCase):
    def test_medium_policy(self):
        for medium, loader in (("nvme", False), ("emmc", True)):
            result = target.plan(medium, 5*target.GIB, 6*target.GIB)
            self.assertEqual(result["embed_loader"], loader)
            self.assertFalse(result["physical_write_available"])
            self.assertEqual(result["root_start_sector"], 2129920)

    def test_reject(self):
        for medium, src, dest in (("usb", 5, 6), ("nvme", 5, 4), ("emmc", 5, 5), ("nvme", 0, 6)):
            with self.assertRaises(ValueError):
                target.plan(medium, src*target.GIB, dest*target.GIB)


if __name__ == "__main__":
    unittest.main()
