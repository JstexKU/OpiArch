# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("space", root / "installer/check-image-space.py")
space = importlib.util.module_from_spec(spec)
spec.loader.exec_module(space)


class SpaceTests(unittest.TestCase):
    def test_capacity(self):
        g = 1024**3
        self.assertEqual(space.check(4*g, g)["available_percent"], 25)
        for total, available in ((4*g, 512*space.MIB), (8*g, g),
                                 (0, 0), (g, 2*g), (g, -1)):
            with self.assertRaises(ValueError):
                space.check(total, available)

    def test_exact_threshold(self):
        self.assertEqual(space.check(5120*space.MIB, 768*space.MIB)["available_percent"], 15)


if __name__ == "__main__":
    unittest.main()
