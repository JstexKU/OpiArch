# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("image_layout", root / "installer/image-layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)


class LayoutTests(unittest.TestCase):
    def test_partition_geometry(self):
        for size in (5, 8, 12):
            data = layout.layout(size, 4 * 1024**2)
            self.assertEqual(data["uboot_offset"], 32768)
            self.assertEqual(data["boot_start"], 32768)
            self.assertEqual(data["boot_end"], 2129919)
            self.assertEqual(data["root_start"], 2129920)
            self.assertLess(data["uboot_offset"] + data["uboot_bytes"],
                            data["boot_start"] * data["sector_bytes"])
        for size, length in ((1, 100), (8, 0), (12, 16 * 1024**2)):
            with self.assertRaises(ValueError):
                layout.layout(size, length)

    def test_offline_image_uses_requested_capacity_and_boot_partition(self):
        for size, boot_mib in ((3, 512), (16, 1024), (32, 2048)):
            data = layout.layout(size, 4 * 1024**2, boot_mib=boot_mib)
            self.assertEqual(data["bytes"], size * 1024**3)
            self.assertEqual(data["root_start"], 32768 + boot_mib * 2048)
            self.assertEqual(data["boot_end"], data["root_start"] - 1)
        for size, boot_mib in ((3, 256), (2, 1024), (4, 4096), (1000, 512)):
            with self.assertRaises(ValueError):
                layout.layout(size, 4 * 1024**2, boot_mib=boot_mib)
        with self.assertRaises(ValueError):
            layout.layout(16, 4 * 1024**2)

    def test_boot_configs(self):
        uid = "12345678-1234-1234-1234-123456789abc"
        fstab, extlinux = layout.configs(uid, "AB12-CD34")
        self.assertEqual(fstab.count("UUID=" + uid), 5)
        self.assertIn("UUID=AB12-CD34 /boot vfat", fstab)
        self.assertIn("DEFAULT pciefix", extlinux)
        self.assertIn("LABEL arch", extlinux)
        self.assertEqual(extlinux.count("root=UUID=" + uid), 2)
        self.assertIn(layout.PATCH_DTB, extlinux)
        self.assertIn(layout.STOCK_DTB, extlinux)
        _, public_menu = layout.configs(uid, "AB12-CD34", splash=True, stock=False)
        self.assertIn("DEFAULT pciefix", public_menu)
        self.assertIn("LABEL pciefix-text", public_menu)
        self.assertNotIn("LABEL arch", public_menu)
        self.assertNotIn(layout.STOCK_DTB, public_menu)
        for args in (("bad", "AB12-CD34"), (uid, "bad\nstuff")):
            with self.assertRaises(ValueError):
                layout.configs(*args)


if __name__ == "__main__":
    unittest.main()
