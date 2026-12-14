# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch
import re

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

    def test_finalize_retained_kernels(self):
        old_root = "11111111-2222-4333-8444-555555555555"
        new_root = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        old_boot, new_boot = "ABCD-1234", "DCBA-4321"
        for stock in (False, True):
            for splash in (False, True):
                for verify in (False, True):
                    with self.subTest(stock=stock, splash=splash, verify=verify), tempfile.TemporaryDirectory() as work:
                        top, boot = Path(work) / "top", Path(work) / "boot"
                        root = top / "@"
                        for directory in ("etc", "var/lib/opiarch", "usr/share/opiarch"):
                            (root / directory).mkdir(parents=True)
                        (boot / "extlinux").mkdir(parents=True)
                        fstab, menu = target.load_layout().configs(old_root, old_boot, splash=splash, stock=stock)
                        (root / "etc/fstab").write_text(fstab)
                        (boot / "extlinux/extlinux.conf").write_text(menu)
                        for name in re.findall(r"(?m)^  (?:LINUX|INITRD|FDT) /(.+)$", menu):
                            path = boot / name
                            path.parent.mkdir(parents=True, exist_ok=True)
                            path.write_bytes(b"fixture")
                        releases = ["7.3.8-opiarch-pciefix"] + (["7.3.8-1-aarch64-ARCH"] if stock else [])
                        for release in releases:
                            modules = root / "usr/lib/modules" / release
                            modules.mkdir(parents=True)
                            (modules / "modules.dep").touch()
                        missing = root / "usr/lib/modules" / releases[-1] / "modules.dep"
                        missing.unlink()
                        with patch.object(target, "require_mount", side_effect=[new_root, new_boot]), patch.object(target, "boot_release"):
                            with self.assertRaisesRegex(ValueError, "missing matching module tree"):
                                target.finalize(top, boot, "nvme", old_root, old_boot, configured=False, verify_initramfs=verify)
                        missing.touch()
                        with patch.object(target, "require_mount", side_effect=[new_root, new_boot]), patch.object(target, "boot_release") as check:
                            record = target.finalize(top, boot, "nvme", old_root, old_boot, configured=False, verify_initramfs=verify)
                            self.assertEqual(check.call_count, (1 + int(stock) + int(splash)) if verify else 0)
                        result = (boot / "extlinux/extlinux.conf").read_text()
                        self.assertEqual("LABEL arch\n" in result, stock)
                        self.assertEqual("LABEL pciefix-text\n" in result, splash)
                        self.assertNotIn(old_root, result)
                        self.assertIn(new_root, result)
                        self.assertFalse(record["physical_boot_verified"])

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
