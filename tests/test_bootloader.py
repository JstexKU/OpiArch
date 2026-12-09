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


    def test_real_engine_preserves_extent_and_restores(self):
        class Fake:
            def __init__(self, value):
                self.value = bytearray(value)
                self.ops = []
            def read_at(self, offset, size):
                return bytes(self.value[offset:offset+size])
            def erase_sector(self, offset):
                self.ops.append(("erase", offset))
                self.value[offset:offset+4] = b"\xff" * 4
            def write_sector(self, offset, data):
                self.ops.append(("write", offset))
                self.value[offset:offset+4] = data
        original = b"abcdefghijkl"
        plan, desired = boot.plan_bytes(original, b"XYZ12", 4)
        f = Fake(original)
        self.assertEqual(boot.apply_sectors(f, original, desired, plan["erase_extent"], 4), 2)
        self.assertEqual(bytes(f.value), desired)
        self.assertEqual(f.ops, [("erase", 0), ("write", 0), ("erase", 4), ("write", 4)])
        self.assertEqual(boot.apply_sectors(f, desired, original, 12, 4), 2)
        self.assertEqual(bytes(f.value), original)
        f = Fake(original)
        self.assertEqual(boot.apply_sectors(f, original, original, 12, 4), 0)
        self.assertEqual(f.ops, [])
        for b, d, extent in ((original, desired, 4), (b"!" + original[1:], desired, 8),
                             (original, desired, 7)):
            f = Fake(original)
            with self.assertRaises(ValueError):
                boot.apply_sectors(f, b, d, extent, 4)
            self.assertEqual(f.ops, [])
        f = Fake(original)
        with patch.object(f, "erase_sector", return_value=None):
            with self.assertRaisesRegex(ValueError, "erase verification"):
                boot.apply_sectors(f, original, desired, 8, 4)
        self.assertEqual(bytes(f.value), original)
        f = Fake(original)
        with patch.object(f, "write_sector", return_value=None):
            with self.assertRaisesRegex(ValueError, "sector readback"):
                boot.apply_sectors(f, original, desired, 8, 4)
        self.assertEqual(bytes(f.value[4:]), original[4:])
        f = Fake(original)
        original_write = f.write_sector
        def corrupt_tail(offset, data):
            original_write(offset, data)
            f.value[-1] ^= 1
        with patch.object(f, "write_sector", side_effect=lambda pos, data: (corrupt_tail(pos, data) if pos == 0 else original_write(pos, data))):
            with self.assertRaisesRegex(ValueError, "full readback"):
                boot.apply_sectors(f, original, desired, 8, 4)

    def test_live_gate_refuses_before_writable_open(self):
        with patch.object(boot, "MtdWriter") as writer, patch.object(boot, "spi_lock") as lock:
            with self.assertRaisesRegex(ValueError, "no pinned SPI"):
                boot.execute_transaction("update", "mtd0", Path("/fake"), Path("/fake"), Path("/fake"), "wrong")
            writer.assert_not_called()
            lock.assert_not_called()
        self.assertFalse(boot.TRUSTED_SPI_SIGNERS)

    def test_approval_is_bound(self):
        target = {"device": "mtd0"}
        original = b"abcdef"
        approval = {"schema": 1, "target": target, "original_sha256": boot.sha(original),
                    "candidate_sha256": boot.SPI_SHA256, "recovery_version": boot.RECOVERY_VERSION,
                    "layout_reviewed": True, "offboard_backup_verified": True,
                    "operations": ["update", "restore"]}
        for action in ("update", "restore"):
            boot.validate_approval(approval, target, original, action)
        for key, value in (("original_sha256", "0"), ("target", {"device": "mtd1"}),
                           ("candidate_sha256", "0"), ("recovery_version", "other"),
                           ("layout_reviewed", False), ("offboard_backup_verified", 1),
                           ("operations", ["update"])):
            with self.assertRaises(ValueError):
                boot.validate_approval(approval | {key: value}, target, original, "update")

    def test_mtd_io_bounds(self):
        t = {"size": 8, "erasesize": 4}
        m = boot.MtdWriter(t)
        m.fd = 123
        with patch.object(boot.fcntl, "ioctl") as ioctl, patch.object(boot.os, "pwrite") as write:
            for offset in (-4, 1, 8):
                with self.assertRaises(ValueError):
                    m.erase_sector(offset)
                with self.assertRaises(ValueError):
                    m.write_sector(offset, b"abcd")
            ioctl.assert_not_called()
            write.assert_not_called()
            m.erase_sector(4)
            ioctl.assert_called_once_with(123, boot.MtdWriter.MEMERASE, boot.struct.pack("=II", 4, 4))
            write.return_value = 3
            with self.assertRaisesRegex(ValueError, "short MTD write"):
                m.write_sector(0, b"abcd")


    def test_writes_disabled(self):
        for command in ("update", "restore"):
            p = subprocess.run([sys.executable, str(path), command], capture_output=True)
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
