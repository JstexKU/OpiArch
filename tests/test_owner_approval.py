# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from management import physical_approval as gate, snapshots, spi_owner
from management.core import Error


class Approval(unittest.TestCase):
    def test_scope_and_expiry(self):
        scope = {"purpose": "opiarch-live-storage", "boot_id": "boot-a", "plan_token": "a" * 64}
        claim = {"scope": scope, "issued_boottime": 100}
        with patch.object(gate, "read_signed", return_value=claim), patch.object(gate.time, "clock_gettime", return_value=399):
            self.assertTrue(gate.storage_approval(scope))
            self.assertFalse(gate.storage_approval(scope | {"boot_id": "boot-b"}))
            self.assertFalse(gate.storage_approval(scope | {"plan_token": "b" * 64}))
        with patch.object(gate, "read_signed", return_value=claim), patch.object(gate.time, "clock_gettime", return_value=400):
            self.assertFalse(gate.storage_approval(scope))
        with patch.object(gate, "read_signed", side_effect=Error("NOT_AUTHORIZED")):
            self.assertFalse(gate.storage_approval(scope))

    def test_plan_reuses_the_still_valid_signed_token_for_exact_device(self):
        scope = {"device": "/dev/disk/by-id/nvme-test", "plan_token": "a" * 64}
        self.assertEqual(gate.preferred_storage_token(scope, scope["device"]), "a" * 64)
        self.assertIsNone(gate.preferred_storage_token(scope, "/dev/disk/by-id/other"))

    def test_receipt_is_single_use(self):
        with tempfile.TemporaryDirectory() as work, patch.object(snapshots, "STATE", Path(work)), patch.object(snapshots, "trusted"):
            gate.consume("a" * 64)
            with self.assertRaises(Error):
                gate.consume("a" * 64)


    def test_spi_enrollment_can_be_renewed_after_exact_candidate_only(self):
        spi = Mock()
        spi.SPI_SHA256 = "a" * 64
        spi.spi_target.return_value = {"erasesize": 4096}
        spi.backup_snapshot.return_value = ({"sha256": "b" * 64}, b"original")
        spi.spi_layout_snapshot.return_value = ({}, b"loader")
        spi.plan_bytes.return_value = ({}, b"candidate")
        uid = "12345678-1234-4234-8234-123456789abc"
        with patch.object(spi_owner, "board", return_value="c" * 64):
            spi.current_bytes.return_value = b"candidate"
            self.assertEqual(spi_owner.registration(spi, "mtd0", uid)["original_sha256"], "b" * 64)
            spi.current_bytes.return_value = b"unknown"
            with self.assertRaises(ValueError):
                spi_owner.registration(spi, "mtd0", uid)


if __name__ == "__main__":
    unittest.main()
