#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "delta", Path(__file__).resolve().parents[1] / "installer/check-image-package-delta.py"
)
delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delta)


class ImageRefresh(unittest.TestCase):
    def setUp(self):
        self.before = {"linux-opiarch": "7.3.8-1", "uboot-opiarch": "2026.01-1",
                       "ncurses": "6.5-1", "kbd": "2.9-1", "python": "3.14-1"}
        self.selected = {"kitty-terminfo": "1-1"}
        self.after = self.before | self.selected | delta.LOCAL

    def test_exact_delta(self):
        self.assertEqual(delta.verify(self.before, self.after, self.selected), self.after)

    def test_all_console_already_present(self):
        self.assertEqual(delta.verify(self.after, self.after, {}), self.after)

    def test_multiple_missing(self):
        before = {k: v for k, v in self.before.items() if k != "kbd"}
        self.assertEqual(delta.verify(before, self.after,
                                     self.selected | {"kbd": "2.9-1"}), self.after)

    def test_unrelated_upgrade_or_removal(self):
        for changed in (self.after | {"python": "new"},
                        {k: v for k, v in self.after.items() if k != "python"},
                        self.after | {"unknown": "1"}):
            with self.assertRaises(ValueError):
                delta.verify(self.before, changed, self.selected)

    def test_no_console_upgrade_or_unsigned_extra_selection(self):
        for selected in (self.selected | {"ncurses": "new"}, {},
                         self.selected | {"unknown": "1"}):
            with self.assertRaises(ValueError):
                delta.verify(self.before, self.after, selected)

    def test_wrong_local_version(self):
        with self.assertRaises(ValueError):
            delta.verify(self.before, self.after | {"uboot-opiarch": "2026.01-2"}, self.selected)

    def test_duplicate_inventory(self):
        with self.assertRaises(ValueError):
            delta.parse_inventory("kbd 1\nkbd 2\n")


if __name__ == "__main__":
    unittest.main()
