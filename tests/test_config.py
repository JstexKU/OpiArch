# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import pathlib
import unittest

root = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("opiarch_config", root / "config/opiarch-config.py")
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.data = core.load(root / "profiles/base/packages.json")

    def test_base_and_every_profile_keep_networking(self):
        for profile in self.data["profiles"]:
            plan = core.plan(self.data, profile)
            self.assertTrue(set(self.data["required"]) <= set(plan["repository_packages"]))
            self.assertTrue({"networkmanager", "openssh", "rsync", "bind", "bluez"} <=
                            set(plan["repository_packages"]))
            self.assertEqual(len(plan["repository_packages"]), len(set(plan["repository_packages"])))
            self.assertFalse(plan["apply_available"])

    def test_optional_groups(self):
        plan = core.plan(self.data, "cli", ["console", "sound", "console"])
        self.assertIn("fish", plan["repository_packages"])
        self.assertNotIn("firefox", plan["repository_packages"])
        self.assertEqual(plan["groups"], ["console", "sound"])
        self.assertEqual(plan["local_packages"], ["opiarch-kernel-hooks", "linux-opiarch", "uboot-opiarch"])

    def test_invalid_selection(self):
        for profile, groups in [("invalid", []), ("cli", ["unknown"]), ("cli", ["--noconfirm"])]:
            with self.assertRaises(ValueError):
                core.plan(self.data, profile, groups)


if __name__ == "__main__":
    unittest.main()
