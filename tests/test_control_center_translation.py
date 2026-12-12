# SPDX-License-Identifier: GPL-3.0-only
"""Static catalog coverage plus technical-field preservation, independent of GTK."""
import ast
from pathlib import Path
import string
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUI = ast.parse((ROOT / "desktop/opiarch-control-center.py").read_text())
CATALOG = next(ast.literal_eval(node.value) for node in GUI.body
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id == "RU")


class Translation(unittest.TestCase):
    def test_visible_action_labels_are_bilingual(self):
        labels = set()
        for node in ast.walk(GUI):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            indices = {"tr": (0,), "module_button": (1,), "prompt": (0, 1),
                       "operation_result": (1,)}.get(name, ())
            for index in indices:
                if index < len(node.args) and isinstance(node.args[index], ast.Constant):
                    label = node.args[index].value
                    if label:
                        labels.add(label)
        self.assertEqual(labels - CATALOG.keys() - {"CPU"}, set())

    def test_placeholders_match_and_reported_fields_are_translated(self):
        fmt = string.Formatter()
        for en, ru in CATALOG.items():
            self.assertEqual({field for _, field, _, _ in fmt.parse(en) if field},
                             {field for _, field, _, _ in fmt.parse(ru) if field}, en)
        for label in ("Interface", "Speed mbps", "Wireless", "unknown", "Session", "Wallpaper",
                      "Theme preference", "Fastfetch installed", "Local greeting enabled",
                      "Console current", "Console fonts", "Greeting", "Back", "Project",
                      "Control center version", "working mark", "Transaction pending"):
            self.assertNotEqual(CATALOG[label], label)
        for name in ("wlan0", "/etc/pacman.conf", "linux-opiarch", "4d1afe0"):
            self.assertNotIn(name, CATALOG)


if __name__ == "__main__":
    unittest.main()
