# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from management import spi_owner


class Approval(unittest.TestCase):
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
