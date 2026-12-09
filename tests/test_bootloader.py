# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import io
from unittest.mock import patch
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

    def test_backup(self):
        target = {"board": boot.BOARD, "device": "mtd0", "name": "spi",
                  "type": "nor", "size": 8, "erasesize": 4, "dev": "90:0",
                  "offset": None, "sysfs": "/fixture/mtd0"}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "backup"
            with patch.object(boot, "spi_target", return_value=target), \
                 patch.object(boot, "open_spi_read", side_effect=lambda _: io.BytesIO(b"abcdefgh")):
                info = boot.backup("mtd0", d)
                self.assertEqual(boot.verify_backup(d, target), info)
                with self.assertRaises(FileExistsError):
                    boot.backup("mtd0", d)
            (d / "spi-backup.bin").write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                boot.verify_backup(d, target)
            with self.assertRaises(ValueError):
                boot.read_exact(io.BytesIO(b"a"), 8)

    def test_backup_rejects_changed_device(self):
        target = {"size": 4}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "backup"
            with patch.object(boot, "spi_target", return_value=target), \
                 patch.object(boot, "open_spi_read", side_effect=[io.BytesIO(b"abcd"), io.BytesIO(b"abce")]):
                with self.assertRaises(ValueError):
                    boot.backup("mtd0", d)
            self.assertFalse((d / "backup.json").exists())

    def test_spi_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            dt = d / "dt"
            dt.mkdir()
            (dt / "model").write_text("Orange Pi 3B v2.1")
            (dt / "compatible").write_text("rockchip,rk3566")
            mtd = d / "mtd"
            p = mtd / "mtd0"
            p.mkdir(parents=True)
            for k, v in {"name": "spi", "type": "nor", "size": "4096",
                         "erasesize": "256", "dev": "90:0"}.items():
                (p / k).write_text(v)
            self.assertEqual(boot.spi_target("mtd0", dt, mtd)["size"], 4096)
            for bad in ("/dev/mtd0", "mtd0ro", "nvme0n1"):
                with self.assertRaises(ValueError):
                    boot.spi_target(bad, dt, mtd)
            (p / "type").write_text("nand")
            with self.assertRaises(ValueError):
                boot.spi_target("mtd0", dt, mtd)

    def test_update_simulation(self):
        class Fake:
            def __init__(self, value):
                self.value = value
                self.writes = 0
            def read(self):
                return self.value
            def erase(self, extent):
                self.value = b"\xff" * extent + self.value[extent:]
            def write(self, payload):
                self.writes += 1
                self.value = payload + self.value[len(payload):]
        before = b"abcdefgh"
        f = Fake(before)
        opts = dict(confirmed=True, authenticated=True, layout_approved=True,
                    recovery_verified=True, backend=f)
        for flag in ("confirmed", "authenticated", "layout_approved", "recovery_verified"):
            with self.assertRaises(ValueError):
                boot.simulate_update(before, b"XYZ", 8, 4, **(opts | {flag: False}))
        self.assertEqual(f.writes, 0)
        self.assertEqual(boot.simulate_update(before, b"XYZ", 8, 4, **opts)["readback"], "pass")
        self.assertEqual(f.value, b"XYZdefgh")
        with self.assertRaises(ValueError):
            boot.simulate_update(before, b"XYZ", 8, 4, **opts)
        f = Fake(before)
        with patch.object(f, "write", return_value=None):
            with self.assertRaisesRegex(ValueError, "readback mismatch"):
                boot.simulate_update(before, b"XYZ", 8, 4, **(opts | {"backend": f}))

    def test_plan_and_restore(self):
        before = b"abcdefgh"
        plan, desired = boot.plan_bytes(before, b"XYZ", 4)
        self.assertEqual(plan["erase_extent"], 4)
        self.assertEqual(plan["preserved_bytes"], 5)
        self.assertEqual(desired, b"XYZdefgh")
        with self.assertRaises(ValueError):
            boot.plan_bytes(before, b"XYZ", 4, restore=True)
        class NOR:
            def __init__(self, value):
                self.value = value
            def read(self):
                return self.value
            def erase(self, extent):
                self.value = b"\xff" * extent + self.value[extent:]
            def write(self, payload):
                self.value = payload + self.value[len(payload):]
        device = NOR(desired)
        opts = dict(confirmed=True, authenticated=True, layout_approved=True,
                    recovery_verified=True, backend=device)
        with self.assertRaises(ValueError):
            boot.simulate_restore(desired, before, 4, **(opts | {"recovery_verified": False}))
        self.assertEqual(device.value, desired)
        self.assertEqual(boot.simulate_restore(desired, before, 4, **opts)["readback"], "pass")
        self.assertEqual(device.value, before)

    def test_layout_wrong_image_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for medium, name in boot.IMAGES.items():
                (d / name).write_bytes(medium.encode())
            (d / "manifest.json").write_text(json.dumps(boot.manifest(d)))
            with self.assertRaisesRegex(ValueError, "pinned"):
                boot.spi_layout(d)

    def test_writes_disabled(self):
        for command in ("update", "restore"):
            p = subprocess.run([sys.executable, str(path), command], capture_output=True)
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
