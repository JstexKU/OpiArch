# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

path = Path(__file__).resolve().parents[1] / "bootloader/opiarch-boot.py"
spec = importlib.util.spec_from_file_location("opiarch_boot", path)
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)


class BootTests(unittest.TestCase):
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            dt = Path(tmp)
            (dt / "model").write_bytes(b"Xunlong Orange Pi 3B v2.1\x00")
            (dt / "compatible").write_bytes(b"xunlong,orangepi-3b-v2.1\x00rockchip,rk3566\x00")
            self.assertTrue(boot.inventory(dt, dt)["v2_1_detected"])
            (dt / "model").write_text("Orange Pi 3B v1.1")
            self.assertFalse(boot.inventory(dt, dt)["v2_1_detected"])
            self.assertFalse(boot.inventory(dt, dt)["writes_enabled"])

    def test_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for medium, name in boot.IMAGES.items():
                (d / name).write_bytes(medium.encode())
            (d / "manifest.json").write_text(json.dumps(boot.manifest(d)))
            self.assertEqual(boot.check(d, "spi")["file"], boot.IMAGES["spi"])
            (d / boot.IMAGES["spi"]).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                boot.check(d, "spi")

    def test_writes_disabled(self):
        for command in ("update", "restore"):
            p = subprocess.run([sys.executable, str(path), command], capture_output=True)
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
