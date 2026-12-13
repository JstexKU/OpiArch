# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class PolicyTests(unittest.TestCase):
    def test_distinct_admin_actions(self):
        root = ET.parse(ROOT / "desktop/org.opiarch.desktop.policy").getroot()
        actions = {a.attrib["id"]: a for a in root.findall("action")}
        expected = {"desktop.apply": "apply-desktop", "desktop.install": "install-desktop",
                    "updates.apply": "apply-updates", "updates.repository": "apply-repository", "snapshots.manage": "manage-snapshots", "backup.manage": "manage-backup",
                    "performance.apply": "apply-performance", "regional.sync-rtc": "sync-rtc",
                    "appearance.boot-edid": "manage-boot-edid",
                    "storage.prepare-image": "manage-install"}
        self.assertEqual(set(actions), {"org.opiarch." + action for action in expected})
        for suffix, executable in expected.items():
            action = actions["org.opiarch." + suffix]
            self.assertEqual(action.findtext("defaults/allow_any"), "no")
            self.assertEqual(action.findtext("defaults/allow_inactive"), "no")
            self.assertEqual(action.findtext("defaults/allow_active"), "auth_admin")
            self.assertEqual(action.findtext("annotate"), "/usr/lib/opiarch/" + executable)
            self.assertTrue(any(x.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") == "ru"
                                for x in action.findall("message")))

    def test_helpers_reject_arbitrary_arguments_before_exec(self):
        for name in ("apply-desktop", "install-desktop"):
            for args in ([], ["--install"], ["--profile", "cli", "--install"],
                         ["--profile", "cli", "--profile", "phosh"],
                         ["--profile", "cli", "--group", "a;id"],
                         ["--profile", "/bin/sh"], ["--profile", "invalid"],
                         ["--group", "sound"], ["--profile", "cli", "--group", "--noconfirm"]):
                result = subprocess.run(["bash", str(ROOT / "desktop" / name), *args],
                                        capture_output=True)
                self.assertEqual(result.returncode, 2, (name, args, result.stderr))
        self.assertNotIn("--install --noninteractive", (ROOT / "desktop/apply-desktop").read_text())
        self.assertIn("--install --noninteractive", (ROOT / "desktop/install-desktop").read_text())


if __name__ == "__main__":
    unittest.main()
