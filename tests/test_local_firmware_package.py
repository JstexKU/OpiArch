# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("localfw", root / "firmware/prepare-local-package.py")
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)


class LocalPackageTests(unittest.TestCase):
    def test_prepare_exact_files_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            src.mkdir()
            dst = Path(tmp) / "build"
            for n in fw.NAMES:
                (src / n).write_bytes(n.encode())
            (src / "unrelated.bin").write_bytes(b"not included")
            result = fw.prepare(src, dst)
            for n in fw.NAMES:
                self.assertEqual((dst / n).read_bytes(), (src / n).read_bytes())
                self.assertIn(hashlib.sha256(n.encode()).hexdigest(), result)
            self.assertFalse((dst / "unrelated.bin").exists())
            recipe = (dst / "PKGBUILD").read_text()
            self.assertIn("license=('unknown')", recipe)
            self.assertIn("depends=('wireless-regdb')", recipe)
            self.assertIn("conflicts=('ap6256-firmware' 'opiarch-firmware')", recipe)
            subprocess.run(["bash", "-n", str(dst / "PKGBUILD")], check=True)
            with self.assertRaises(ValueError):
                fw.prepare(src, dst)

    def test_reject_symlink_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            src.mkdir()
            dst = Path(tmp) / "build"
            for n in fw.NAMES:
                (src / n).write_bytes(b"test")
            p = src / fw.NAMES[0]
            p.unlink()
            with self.assertRaises(ValueError):
                fw.prepare(src, dst)
            p.symlink_to(fw.NAMES[1])
            with self.assertRaises(ValueError):
                fw.prepare(src, dst)
            self.assertFalse(dst.exists())


if __name__ == "__main__":
    unittest.main()
