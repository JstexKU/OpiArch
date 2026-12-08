# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inventory", root / "desktop/opiarch-inventory.py")
inv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inv)


class InventoryTests(unittest.TestCase):
    def test_missing_data(self):
        with patch.object(inv, "text", return_value=None), \
             patch.object(inv, "directories", return_value=[]), \
             patch.object(inv, "query", return_value=None):
            data = inv.inventory()
        self.assertIsNone(data["board"])
        self.assertEqual(data["memory_bytes"], {})
        self.assertEqual(data["zram"], [])
        self.assertEqual(data["network"], [])
        self.assertGreater(data["root"]["total_bytes"], 0)

    def test_timeout_and_error(self):
        with patch.object(inv.subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 3)):
            self.assertIsNone(inv.query("test"))
        with patch.object(inv.subprocess, "run", side_effect=FileNotFoundError()):
            self.assertIsNone(inv.query("missing"))


if __name__ == "__main__":
    unittest.main()
