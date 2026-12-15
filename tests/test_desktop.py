# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import json
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("desktop", root / "desktop/opiarch-desktop.py")
desktop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(desktop)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.profiles = json.loads((root / "desktop/profiles.json").read_text())
        self.manifest = json.loads((root / "profiles/base/packages.json").read_text())

    def test_current_and_legacy_manifests_do_not_require_the_stock_kernel(self):
        self.assertNotIn("linux-aarch64", self.manifest["required"])
        self.assertIn("linux-opiarch", desktop.mandatory_packages(self.manifest))
        legacy = self.manifest | {"required": self.manifest["required"] + ["linux-aarch64"]}
        self.assertEqual(desktop.mandatory_packages(legacy), desktop.mandatory_packages(self.manifest))

    def test_profiles(self):
        for name in self.profiles:
            result = desktop.profile_plan(self.profiles, self.manifest, name, ["console"])
            self.assertIn("fish", result["packages"])
            self.assertEqual(len(result["packages"]), len(set(result["packages"])))
            self.assertEqual(result["activation"], "next boot")
            self.assertFalse(set(result["packages"]) & set(self.manifest["local"]))
        self.assertIsNone(self.profiles["cli"]["manager"])
        self.assertEqual(self.profiles["phosh"]["manager"], "gdm.service")

    def test_presets_and_optional_desktops(self):
        self.assertEqual(desktop.PRESETS["server"][0], "cli")
        self.assertEqual(desktop.PRESETS["tablet"][0], "phosh")
        self.assertEqual(desktop.PRESETS["desktop"][0], "xfce")
        self.assertEqual(desktop.PRESETS["desktop"][1], ["sound", "console", "browser"])
        for profile in ("plasma", "gnome"):
            self.assertIn(profile, self.profiles)
            self.assertNotIn(profile, [p[0] for p in desktop.PRESETS.values()])
            self.assertEqual(desktop.profile_plan(self.profiles, self.manifest, profile, [])["profile"], profile)

    def test_invalid_inputs(self):
        for name, groups in [("bad", []), ("cli", ["--noconfirm"])]:
            with self.assertRaises(ValueError):
                desktop.profile_plan(self.profiles, self.manifest, name, groups)
        self.profiles["phosh"]["manager"] = "sshd.service"
        with self.assertRaises(ValueError):
            desktop.profile_plan(self.profiles, self.manifest, "phosh", [])

    def test_foreign_manager_no_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp) / "display-manager.service"
            alias.symlink_to(Path(tmp) / "unknown.service")
            with patch.object(desktop, "ALIAS", alias), \
                 patch.object(desktop, "verify_session"), \
                 patch.object(desktop, "run") as run:
                with self.assertRaisesRegex(ValueError, "unknown existing"):
                    desktop.set_login({"manager": None})
                run.assert_not_called()

    def test_gdm_session_seed_and_manual_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            admin = directory / "admin-ready"
            admin.write_text("tester\n")
            selected = directory / "desktop.json"
            session = directory / "phosh.desktop"
            session.touch()
            accounts = directory / "accounts"
            result = {"manager": "gdm.service", "profile": "phosh", "sessions": [str(session)]}
            with patch.multiple(desktop, ADMIN=admin, SELECTED=selected, ACCOUNTS=accounts):
                desktop.seed_gdm_session(result)
                path = accounts / "tester"
                self.assertIn("Session=phosh", path.read_text())
                self.assertIn("SessionType=wayland", path.read_text())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                selected.write_text('{"profile":"phosh"}')
                path.write_text("[User]\nSession=gnome\n")
                desktop.seed_gdm_session(result)
                self.assertIn("Session=gnome", path.read_text())
                selected.write_text('{"profile":"cli"}')
                desktop.seed_gdm_session(result)
                self.assertIn("Session=phosh", path.read_text())

    def test_required_packages(self):
        self.assertIn("wireless-regdb", self.manifest["required"])
        self.assertIn("gnome-console", self.profiles["phosh"]["packages"])
        self.assertIn("gnome-console", (root / "profiles/touch/packages.txt").read_text().splitlines())

    def test_install_requires_explicit_permission(self):
        result = {"packages": ["fish"]}
        with patch.object(desktop.os, "geteuid", return_value=0), \
             patch.object(desktop, "ADMIN", unittest.mock.Mock()), \
             patch.object(desktop, "installed", return_value=False), \
             patch.object(desktop, "run") as run:
            with self.assertRaisesRegex(ValueError, "explicit network installation"):
                desktop.apply_locked(result)
            run.assert_not_called()

    def test_install_noninteractive_transaction(self):
        result = {"packages": ["fish"]}
        for noninteractive in (False, True):
            with patch.object(desktop.os, "geteuid", return_value=0), \
                 patch.object(desktop, "ADMIN", unittest.mock.Mock()), \
                 patch.object(desktop, "installed", side_effect=[False, True, True]), \
                 patch.object(desktop.shutil, "disk_usage", return_value=unittest.mock.Mock(free=4*1024**3)), \
                 patch.object(desktop, "run") as run, \
                 patch.object(desktop, "read", return_value={"required": [], "local": []}), \
                 patch.object(desktop, "verify_session"), patch.object(desktop, "set_login"), \
                 patch.object(desktop, "atomic"):
                run.return_value.returncode = 1
                desktop.apply_locked(result | {"profile": "cli", "groups": []}, allow_install=True,
                                     noninteractive=noninteractive)
                commands = [c.args for c in run.call_args_list if c.args and c.args[0] == "pacman"]
                expected = ("pacman", "-Syu", "--needed", *(["--noconfirm"] if noninteractive else []), "fish")
                self.assertEqual(commands, [expected])

    def test_unauthorized(self):
        with patch.object(desktop.os, "geteuid", return_value=1000):
            with self.assertRaisesRegex(ValueError, "root authorization"):
                desktop.apply("cli")
        with patch.object(desktop.os, "geteuid", return_value=0), \
             patch.object(desktop, "ADMIN", Path("/nonexistent/opiarch-admin")):
            with self.assertRaisesRegex(ValueError, "first-boot"):
                desktop.apply("cli")


if __name__ == "__main__":
    unittest.main()
