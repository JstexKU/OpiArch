# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import io
from unittest.mock import patch
import json
import os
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

    def test_backup_rejects_identity_change_after_second_read(self):
        target = {"size": 4, "dev": "90:0"}
        replacement = {"size": 4, "dev": "90:2"}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "backup"
            with (
                patch.object(boot, "spi_target", side_effect=[target, target, replacement]),
                patch.object(boot, "open_spi_read", side_effect=lambda _: io.BytesIO(b"abcd")),
            ):
                with self.assertRaisesRegex(ValueError, "identity changed"):
                    boot.backup("mtd0", directory)
            self.assertTrue((directory / "spi-backup.bin").is_file())
            self.assertFalse((directory / "backup.json").exists())

    def test_restore_plan_uses_verified_backup_snapshot(self):
        target = {"size": 8, "erasesize": 4}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            image = directory / "spi-backup.bin"
            image.write_bytes(b"abcdefgh")
            (directory / "backup.json").write_text(json.dumps({
                "schema": 1, "target": target, "file": image.name, "bytes": 8,
                "sha256": boot.sha(b"abcdefgh"),
            }))

            def current(_):
                image.write_bytes(b"tampered")
                return b"ABCDEFGH"

            with patch.object(boot, "spi_target", return_value=target), patch.object(
                    boot, "current_bytes", side_effect=current):
                result = boot.restore_plan("mtd0", directory)
            self.assertEqual(result["plan"]["desired_sha256"], boot.sha(b"abcdefgh"))
            self.assertEqual(image.read_bytes(), b"tampered")
            with patch.object(boot, "spi_target", return_value=target):
                with self.assertRaisesRegex(ValueError, "backup integrity"):
                    boot.restore_plan("mtd0", directory)

    def test_audit_hashes_and_parses_one_candidate_snapshot(self):
        payload = bytearray(boot.SPI_BYTES)
        boot.struct.pack_into(">II", payload, 0x60000, 0xd00dfeed, 0x1200)
        config = b"""CONFIG_ENV_IS_NOWHERE=y
# CONFIG_ENV_IS_IN_SPI_FLASH is not set
# CONFIG_ENV_REDUNDANT is not set
CONFIG_TARGET_ORANGEPI_3B_RK3566=y
CONFIG_ROCKCHIP_SPI_IMAGE=y
CONFIG_NVME_PCI=y
CONFIG_PCIE_DW_ROCKCHIP=y
CONFIG_DEFAULT_DEVICE_TREE="rk3566-orangepi-3b-v2.1"
"""
        layout = b"""00000000 00000000 001b1600 root
00008000 00008000 00031000 mkimage
00060000 00060000 00151600 fit
"""
        original = bytes(0x200000)
        target = {"size": len(original), "erasesize": 4096}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            image = directory / boot.IMAGES["spi"]
            image.write_bytes(payload)
            (directory / boot.IMAGES["sd-emmc"]).write_bytes(b"sd")
            (directory / "manifest.json").write_text(json.dumps(boot.manifest(directory)))
            (directory / "uboot.config").write_bytes(config)
            (directory / (image.name + ".layout.txt")).write_bytes(layout)
            check = boot.check

            def check_then_replace(*args, **kwargs):
                info = check(*args, **kwargs)
                image.write_bytes(bytes(len(payload)))
                return info

            with (
                patch.object(boot, "SPI_SHA256", boot.sha(payload)),
                patch.object(boot, "SPI_CONFIG_SHA256", boot.sha(config)),
                patch.object(boot, "SPI_MAP_SHA256", boot.sha(layout)),
                patch.object(boot, "check", side_effect=check_then_replace),
                patch.object(boot, "spi_target", return_value=target),
                patch.object(boot, "current_bytes", return_value=original),
            ):
                report = boot.spi_audit(directory, "mtd0")
                self.assertEqual(report["layout"]["candidate"]["sha256"], boot.sha(payload))
                self.assertEqual(report["plan"]["desired_sha256"], boot.sha(payload + original[len(payload):]))
                with self.assertRaisesRegex(ValueError, "pinned"):
                    boot.spi_layout(directory)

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

    def test_approval_binds_only_one_operation_and_exact_state(self):
        target = {"device": "mtd0", "size": 8}
        original = b"abcdefgh"
        plan, _ = boot.plan_bytes(original, b"XYZ", 4)
        board_id = "1" * 64
        boot_id = "12345678-1234-1234-1234-123456789abc"
        approval = {"schema": 3, "purpose": "production", "target": target, "board_id": board_id,
                    "clock": {"boot_id": boot_id, "boottime_ns": 10**9, "utc": 100},
                    "original_sha256": boot.sha(original),
                    "candidate_sha256": boot.SPI_SHA256, "recovery_version": boot.RECOVERY_VERSION,
                    "layout_reviewed": True, "offboard_backup_verified": True,
                    "operation": "update", "id": "a" * 32, "expires_at": 200,
                    **{k: plan[k] for k in ("before_sha256", "desired_sha256", "erase_start", "erase_extent")}}
        with (patch.object(boot.time, "time", return_value=100),
              patch.object(boot, "clock_sample", return_value={"boot_id": boot_id, "boottime_ns": 10**9}),
              patch.object(boot, "SPI_KEYRING_REVIEWED_AT", 99),
              patch.object(boot, "SPI_KEYRING_VALID_UNTIL", 500)):
            self.assertEqual(boot.validate_approval(approval, target, original, "update", plan, board_id), "a" * 32)
            for key, value in (("schema", True), ("schema", 2), ("schema", 3.0),
                               ("purpose", "first-write"), ("clock", None), ("target", target | {"size": 8.0}),
                               ("layout_reviewed", 1), ("offboard_backup_verified", False),
                               ("operation", ["update", "restore"]), ("board_id", "other"),
                               ("before_sha256", "0"), ("desired_sha256", "0"), ("erase_extent", 8),
                               ("expires_at", 100), ("expires_at", 200.0), ("expires_at", 1001)):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    boot.validate_approval(approval | {key: value}, target, original, "update", plan, board_id)
            with self.assertRaises(ValueError):
                boot.validate_approval(approval, target, original, "restore", plan, board_id)
            with self.assertRaises(ValueError):
                boot.validate_approval(approval, target, original, "update", plan, board_id, qualification=True)
            self.assertEqual(boot.validate_approval(approval | {"purpose": "first-write"}, target, original,
                                                   "update", plan, board_id, qualification=True), "a" * 32)
            restore_plan, _ = boot.plan_bytes(b"XYZdefgh", original, 4, restore=True)
            restore = approval | {
                "operation": "restore",
                **{k: restore_plan[k] for k in ("before_sha256", "desired_sha256", "erase_extent")},
            }
            boot.validate_approval(restore, target, original, "restore", restore_plan, board_id)
            changed_plan, _ = boot.plan_bytes(b"abcXYZgh", original, 4, restore=True)
            with self.assertRaises(ValueError):
                boot.validate_approval(restore, target, original, "restore", changed_plan, board_id)
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            boot.unique_json('{"target":{"device":"mtd1","device":"mtd0"}}')

    def test_approval_receipt_blocks_replay(self):
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            receipts = directory / "receipts"
            receipts.mkdir()
            parent_fd, fd = os.open(directory, os.O_DIRECTORY), os.open(receipts, os.O_DIRECTORY)
            try:
                with patch.object(boot, "approval_ledger", return_value=nullcontext((parent_fd, fd))):
                    approval_id = "a" * 32
                    boot.approval_receipt(approval_id)
                    boot.approval_receipt(approval_id, consume=True)
                    with self.assertRaisesRegex(ValueError, "already consumed"):
                        boot.approval_receipt(approval_id)
                    with self.assertRaises(FileExistsError):
                        boot.approval_receipt(approval_id, consume=True)
            finally:
                os.close(fd)
                os.close(parent_fd)

    def test_receipt_without_external_enrollment_does_not_use_legacy_directory(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(boot, "SPI_USED_APPROVALS", Path(tmp)), \
                patch.object(boot, "trusted_path", side_effect=lambda path, **kwargs: path):
            with self.assertRaisesRegex(ValueError, "external SPI approval ledger is not enrolled"):
                boot.approval_receipt("a" * 32, consume=True)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_failure_retains_the_original_exception_if_journal_fails(self):
        from contextlib import nullcontext
        target = {"device": "mtd0", "erasesize": 4}
        before = b"abcdefgh"
        report = {"ready": True, "confirmation": "token", "approval_id": "a" * 32,
                  "target": target, "plan": {"erase_extent": 4}}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(boot, "TRUSTED_SPI_SIGNERS", ("synthetic",)),
            patch.object(boot, "SPI_PHYSICAL_WRITE_QUALIFIED", True),
            patch.object(boot, "qualified_board_id"),
            patch.object(boot, "local_console"),
            patch.object(boot, "spi_lock", return_value=nullcontext()),
            patch.object(boot, "transaction_plan", return_value=(report, before, b"XYZdefgh")),
            patch.object(boot, "trusted_path"),
            patch.object(boot, "backup", return_value={"target": target, "sha256": boot.sha(before)}),
            patch.object(boot, "recovery_runtime"),
            patch.object(boot, "runtime_isolation"),
            patch.object(boot, "runtime_storage", return_value=(1, 2, "3")),
            patch.object(boot, "authorize_transaction", return_value="a" * 32),
            patch.object(boot, "approval_receipt"),
            patch.object(boot, "MtdWriter", return_value=nullcontext()),
            patch.object(boot, "apply_sectors", side_effect=ValueError("mock erase failed")),
            patch.object(boot, "journal", side_effect=[None, None, OSError("mock disk full")]) as journal,
            patch.object(boot.sys, "stderr"),
        ):
            with self.assertRaisesRegex(ValueError, "mock erase failed"):
                boot.execute_transaction("update", "mtd0", None, None, Path(tmp) / "snapshot", "token")
            self.assertIn("mock erase failed", journal.call_args.args[-1])

    def test_first_write_gate_separate_and_case_bound(self):
        self.assertFalse(boot.SPI_FIRST_WRITE_ENABLED)
        self.assertFalse(boot.SPI_FIRST_WRITE_CASES)
        self.assertFalse(boot.SPI_FIRST_WRITE_SIGNERS)
        original = b"synthetic"
        board = "b" * 64
        case = (board, boot.sha(original), boot.SPI_SHA256)
        with (patch.object(boot, "SPI_FIRST_WRITE_CASES", (case,)),
              patch.object(boot, "SPI_FIRST_WRITE_SIGNERS", ("synthetic",)),
              patch.object(boot, "MtdWriter") as writer, patch.object(boot, "spi_lock") as lock):
            with self.assertRaisesRegex(ValueError, "first-write engineering"):
                boot.execute_transaction("update", "mtd0", None, None, None, "token", qualification=True)
            writer.assert_not_called()
            lock.assert_not_called()
            boot.first_write_case(board, original)
            with self.assertRaises(ValueError):
                boot.first_write_case(board, original + b"x")
            with patch.object(boot, "SPI_FIRST_WRITE_ENABLED", True):
                self.assertIsNone(boot.gate_blocker(True))
                self.assertIsNotNone(boot.gate_blocker(False))
            with patch.object(boot, "TRUSTED_SPI_SIGNERS", ("synthetic",)):
                with self.assertRaises(ValueError):
                    boot.approval_signers(True)

    def test_signed_clock_boot_expiry_and_revocation_window(self):
        boot_id = "12345678-1234-1234-1234-123456789abc"
        anchor = {"boot_id": boot_id, "boottime_ns": 10**9, "utc": 1000}
        with (patch.object(boot, "clock_sample", return_value={"boot_id": boot_id, "boottime_ns": 11*10**9}) as sample,
              patch.object(boot.time, "time", return_value=1010) as wall,
              patch.object(boot, "SPI_KEYRING_REVIEWED_AT", 999),
              patch.object(boot, "SPI_KEYRING_VALID_UNTIL", 1020)):
            self.assertEqual(boot.trusted_approval_time(anchor, 1100), 1010)
            for other, expiry in ((anchor | {"boot_id": "wrong"}, 1100),
                                  (anchor | {"boottime_ns": 12*10**9}, 1100),
                                  (anchor, 1010), (anchor, 1901), (anchor, True)):
                with self.assertRaises(ValueError):
                    boot.trusted_approval_time(other, expiry)
            wall.return_value = 990
            with self.assertRaisesRegex(ValueError, "untrusted recovery time"):
                boot.trusted_approval_time(anchor, 1100)
            wall.return_value = 1021
            sample.return_value = {"boot_id": boot_id, "boottime_ns": 22*10**9}
            with self.assertRaisesRegex(ValueError, "keyring review"):
                boot.trusted_approval_time(anchor, 1100)

    def test_first_write_restore_bounded_envelope(self):
        original = b"O" * (16 * 1024 * 1024)
        before = b"N" + original[1:]
        target = {"device": "mtd0", "name": "spi4.0", "size": len(original), "erasesize": 4096, "offset": None}
        with (patch.object(boot, "spi_target", return_value=target),
              patch.object(boot, "qualified_target"),
              patch.object(boot, "backup_snapshot", return_value=({"sha256": boot.sha(original)}, original)),
              patch.object(boot, "current_bytes", return_value=before) as current,
              patch.object(boot, "local_console"), patch.object(boot, "recovery_runtime"),
              patch.object(boot, "qualified_board_id", side_effect=ValueError("not enrolled"))):
            report, _, desired = boot.transaction_plan("restore", "mtd0", None, None, qualification=True)
            self.assertEqual(desired, original)
            self.assertEqual(report["plan"]["erase_extent"], boot.SPI_UPDATE_EXTENT)
            self.assertFalse(report["ready"])
            current.return_value = original
            with self.assertRaisesRegex(ValueError, "no-op"):
                boot.transaction_plan("restore", "mtd0", None, None, qualification=True)
            current.return_value = original[:-1] + b"X"
            with self.assertRaisesRegex(ValueError, "outside approved envelope"):
                boot.transaction_plan("restore", "mtd0", None, None, qualification=True)

    def test_preliminary_isolation_and_storage_fail_before_receipt_or_writer(self):
        from contextlib import nullcontext
        target = {"device": "mtd0", "erasesize": 4}
        before = b"abcdefgh"
        report = {"ready": True, "confirmation": "token", "approval_id": "a" * 32,
                  "target": target, "plan": {"erase_extent": 4}}
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(boot, "TRUSTED_SPI_SIGNERS", ("synthetic",)),
              patch.object(boot, "SPI_PHYSICAL_WRITE_QUALIFIED", True),
              patch.object(boot, "qualified_board_id"), patch.object(boot, "local_console"),
              patch.object(boot, "spi_lock", return_value=nullcontext()),
              patch.object(boot, "transaction_plan", return_value=(report, before, b"XYZdefgh")),
              patch.object(boot, "backup", return_value={"target": target, "sha256": boot.sha(before)}),
              patch.object(boot, "recovery_runtime"), patch.object(boot, "journal"),
              patch.object(boot, "runtime_storage", return_value=(1, 2, "3")) as storage,
              patch.object(boot, "runtime_isolation", side_effect=ValueError("synthetic B failure")) as isolation,
              patch.object(boot, "approval_receipt") as receipt, patch.object(boot, "MtdWriter") as writer):
            with self.assertRaisesRegex(ValueError, "synthetic B"):
                boot.execute_transaction("update", "mtd0", None, None, Path(tmp) / "snapshot", "token")
            receipt.assert_not_called()
            writer.assert_not_called()
            isolation.side_effect = [None, ValueError("synthetic final B failure")]
            with self.assertRaisesRegex(ValueError, "synthetic final B"):
                boot.execute_transaction("update", "mtd0", None, None, Path(tmp) / "snapshot", "token")
            receipt.assert_called_once_with("a" * 32, consume=True)
            writer.assert_not_called()
            receipt.reset_mock()
            isolation.side_effect = None
            storage.side_effect = ValueError("synthetic SD failure")
            with self.assertRaisesRegex(ValueError, "synthetic SD"):
                boot.execute_transaction("update", "mtd0", None, None, Path(tmp) / "snapshot", "token")
            receipt.assert_not_called()
            writer.assert_not_called()

    def test_runtime_storage_refuses_other_parent(self):
        with patch.object(boot, "trusted_path") as trusted:
            with self.assertRaisesRegex(ValueError, "direct child"):
                boot.runtime_storage(Path("/tmp/arbitrary"))
            trusted.assert_not_called()

    def test_update_range_preserves_final_sector_tail_and_remainder(self):
        original = b"O" * 0x1000000
        payload = b"N" * 0x1B1600
        plan, desired = boot.plan_bytes(original, payload, 4096)
        self.assertEqual((plan["erase_start"], plan["erase_extent"]), (0, 0x1B2000))
        self.assertEqual(desired[:0x1B1600], payload)
        self.assertEqual(desired[0x1B1600:0x1B2000], b"O" * 2560)
        self.assertEqual(desired[0x1B2000:], original[0x1B2000:])

    def test_console_guard_refuses_remote_and_background_sessions(self):
        with (patch.object(boot.os, "ttyname", return_value="/dev/tty1") as tty,
              patch.object(boot.os, "tcgetpgrp", return_value=42) as foreground,
              patch.object(boot.os, "getpgrp", return_value=42),
              patch.object(boot, "read_text", return_value="tty1") as active,
              patch.dict(boot.os.environ, {}, clear=True)):
            boot.local_console()
            active.return_value = "tty2"
            with self.assertRaises(ValueError):
                boot.local_console()
            active.return_value = "tty1"
            with patch.dict(boot.os.environ, {"SSH_TTY": "/dev/pts/1"}):
                with self.assertRaises(ValueError):
                    boot.local_console()
            foreground.return_value = 41
            with self.assertRaises(ValueError):
                boot.local_console()
            foreground.return_value = 42
            tty.return_value = "/dev/pts/1"
            with self.assertRaises(ValueError):
                boot.local_console()

    def test_runtime_isolation_requires_every_subcheck(self):
        rows = [f"{stage} | PASS | observed" for stage in sorted(boot.ISOLATION_STAGES)]
        with (patch.object(boot, "trusted_path", side_effect=lambda path: path),
              patch.object(boot.subprocess, "run") as run):
            run.return_value = subprocess.CompletedProcess([], 0, "\n".join(rows), "")
            boot.runtime_isolation()
            for rc, output in (
                    (1, rows), (0, rows[:-1]), (0, rows + rows[:1]),
                    (0, [rows[0].replace("PASS", "STOP")] + rows[1:])):
                run.return_value = subprocess.CompletedProcess([], rc, "\n".join(output), "")
                with self.assertRaises(ValueError):
                    boot.runtime_isolation()

    def test_runtime_identity_requires_otp_and_stable_serial(self):
        serial = "0123456789abcdef"
        identity = boot.sha(serial.encode())
        success = b"D.otp | PASS | Two cell reads agree and reproduce the expected U-Boot DT derivation.\n"
        with (patch.object(boot, "QUALIFIED_SPI_BOARD_IDS", (identity,)),
              patch.object(boot, "read_text", return_value=serial) as read,
              patch.object(boot, "read_privileged_file", return_value=b"synthetic"),
              patch.object(boot.subprocess, "run") as run):
            run.return_value = subprocess.CompletedProcess([], 0, success, b"")
            self.assertEqual(boot.qualified_board_id(), identity)
            run.return_value = subprocess.CompletedProcess([], 0, b"D.otp | NOT PROVEN | mismatch\n", b"")
            with self.assertRaises(ValueError):
                boot.qualified_board_id()
            run.return_value = subprocess.CompletedProcess([], 0, success, b"")
            read.side_effect = [serial, "fedcba9876543210"]
            with self.assertRaises(ValueError):
                boot.qualified_board_id()

    def test_transaction_plan_requires_approved_layout_even_for_restore(self):
        target = {"device": "mtd0", "name": "spi4.0", "size": 8, "erasesize": 4, "offset": None}
        before = b"abcdefgh"
        with (patch.object(boot, "spi_target", return_value=target),
              patch.object(boot, "qualified_target"),
              patch.object(boot, "backup_snapshot", return_value=({"sha256": boot.sha(before)}, before)),
              patch.object(boot, "current_bytes", return_value=before),
              patch.object(boot, "local_console"),
              patch.object(boot, "recovery_runtime"),
              patch.object(boot, "qualified_board_id", side_effect=ValueError("not enrolled"))):
            report, _, _ = boot.transaction_plan("restore", "mtd0", None, None)
            self.assertIn("no approved SPI layout for this target", report["blockers"])
            with patch.object(boot, "APPROVED_SPI_LAYOUTS", (("spi4.0", 8, 4, None),)):
                report, _, _ = boot.transaction_plan("restore", "mtd0", None, None)
                self.assertNotIn("no approved SPI layout for this target", report["blockers"])

    def test_physical_gate_independent_of_enrollment(self):
        self.assertFalse(boot.SPI_PHYSICAL_WRITE_QUALIFIED)
        with patch.object(boot, "TRUSTED_SPI_SIGNERS", ("synthetic",)), patch.object(
                boot, "QUALIFIED_SPI_BOARD_IDS", ("synthetic",)), patch.object(
                boot, "MtdWriter") as writer, patch.object(boot, "spi_lock") as lock:
            with self.assertRaisesRegex(ValueError, "physical write safety"):
                boot.execute_transaction("update", "mtd0", None, None, None, "token")
            writer.assert_not_called()
            lock.assert_not_called()
            self.assertFalse(boot.inventory()["write_policy_configured"])

    def test_sidecar_integrity_and_volatile_environment(self):
        config = b"CONFIG_ENV_IS_NOWHERE=y\n# CONFIG_ENV_IS_IN_SPI_FLASH is not set\n# CONFIG_ENV_REDUNDANT is not set\n"
        layout = b"synthetic pinned map"
        with patch.object(boot, "SPI_CONFIG_SHA256", boot.sha(config)), patch.object(
                boot, "SPI_MAP_SHA256", boot.sha(layout)):
            boot.validate_spi_sidecars(config, layout)
            with self.assertRaisesRegex(ValueError, "pinned"):
                boot.validate_spi_sidecars(config + b"x", layout)
            with self.assertRaisesRegex(ValueError, "pinned"):
                boot.validate_spi_sidecars(config, layout + b"x")
        unsafe = config + b"CONFIG_ENV_IS_IN_MMC=y\n"
        with patch.object(boot, "SPI_CONFIG_SHA256", boot.sha(unsafe)), patch.object(
                boot, "SPI_MAP_SHA256", boot.sha(layout)):
            with self.assertRaisesRegex(ValueError, "not volatile"):
                boot.validate_spi_sidecars(unsafe, layout)

    def test_privileged_reader_rejects_untrusted_ancestor(self):
        # /tmp is intentionally not an allowed root-controlled path.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "key"
            p.write_bytes(b"synthetic")
            with self.assertRaises((ValueError, OSError)):
                boot.read_privileged_file(p, 32)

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
