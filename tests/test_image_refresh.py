#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import unittest
import subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "delta", Path(__file__).resolve().parents[1] / "installer/check-image-package-delta.py"
)
delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delta)


class ImageRefresh(unittest.TestCase):
    def setUp(self):
        self.before = delta.BOOT | {
                       "ncurses": "6.5-1", "kbd": "2.9-1", "python": "3.14-1"}
        self.selected = {"kitty-terminfo": "1-1", "fastfetch": "2.70-1", "pacman-contrib": "1.13-1", "fakeroot": "1.37.1-1", "restic": "0.20.0-1"}
        self.after = self.before | self.selected | delta.LOCAL

    def test_console_archive_formats(self):
        root = Path(__file__).resolve().parents[1]
        fetch = (root / "installer/resolve-image-inputs.sh").read_text()
        install = (root / "installer/install-console-inputs.sh").read_text()
        pattern = fetch.split('"$file" =~ ', 1)[1].split(' ]]', 1)[0]
        for suffix, valid in (("xz", True), ("zst", True), ("gz", False),
                              ("xz.sig", False), ("zst/other", False)):
            name = "kitty-terminfo-0.51.1-1-aarch64.pkg.tar." + suffix
            result = subprocess.run(["bash", "-c", '[[ "$1" =~ ' + pattern + ' ]]',
                                     "bash", name], check=False)
            self.assertEqual(result.returncode == 0, valid, name)
        self.assertIn("*.pkg.tar.xz", install)
        self.assertIn("*.pkg.tar.zst", install)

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

    def test_touch_dependency_resolution(self):
        selected = self.selected | dict.fromkeys(delta.TOUCH, "1-1") | {"yyjson": "1-1"}
        after = self.before | selected | delta.LOCAL | delta.FRONTEND
        self.assertEqual(delta.verify(self.before, after, selected, "touch", selected), after)
        without_editor = {key: value for key, value in selected.items() if key != "nm-connection-editor"}
        with self.assertRaisesRegex(ValueError, "missing required signed packages"):
            delta.verify(self.before, self.before | without_editor | delta.LOCAL | delta.FRONTEND, without_editor, "touch", without_editor)
        with self.assertRaises(ValueError):
            delta.verify(self.before, after, selected, "base", selected)
        with self.assertRaises(ValueError):
            delta.verify(self.before, after, selected, "touch", self.selected)

    def test_vulnerable_restic_blocks_image(self):
        with self.assertRaisesRegex(ValueError, "restore security fixes"):
            delta.verify(self.before, self.after | {"restic": "0.19.1-1"},
                         self.selected | {"restic": "0.19.1-1"})

    def test_wrong_local_version(self):
        with self.assertRaises(ValueError):
            delta.verify(self.before, self.after | {"uboot-opiarch": "2026.01-2"}, self.selected)

    def test_private_firmware_is_only_allowed_with_explicit_private_visibility(self):
        after = self.after | delta.PRIVATE_FIRMWARE
        with self.assertRaises(ValueError):
            delta.verify(self.before, after, self.selected)
        self.assertEqual(delta.verify(self.before, after, self.selected, visibility="private"), after)

    def test_duplicate_inventory(self):
        with self.assertRaises(ValueError):
            delta.parse_inventory("kbd 1\nkbd 2\n")


if __name__ == "__main__":
    unittest.main()
