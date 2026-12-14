# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("target", root / "installer/migration-target.py")
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)


class TargetTests(unittest.TestCase):
    def test_stock_fstab_semantics_preserve_guard(self):
        stock, _ = target.load_layout().configs("11111111-2222-4333-8444-555555555555", "abcd-1234")
        equivalent = "\n".join(
            "\t".join((src.upper(), dest, fs, ",".join(reversed(options.split(","))), dump, order))
            for src, dest, fs, options, dump, order in (line.split() for line in stock.splitlines()[1:][::-1]))
        target.validate_fstab("# Site comment\n" + equivalent.replace("subvol=@", "subvol=/@")
                              .replace("umask=0077", "umask=77") + " # boot note\n", stock)
        for unsupported in (stock.replace("subvol=@", "subvol=@other", 1), stock.replace("rw", "ro", 1),
                            stock.replace("noatime", "noatime,nofail", 1), stock.replace("abcd", "ffff"),
                            stock + stock.splitlines()[1], stock + "/dev/sda1 /mnt ext4 rw 0 0\n",
                            stock.replace("0 2", "0 0")):
            with self.assertRaisesRegex(ValueError, "custom source fstab"):
                target.validate_fstab(unsupported, stock)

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
